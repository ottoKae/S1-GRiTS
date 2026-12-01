"""Q3 common-input, acquisition-level RTC cubes; no download or GRD processing."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time

from q4_rtc import _s1, _sha


def run(config: dict, output_dir: Path, *, defer_output_reads=False) -> dict:
    """Build one satellite/orbit group, or append to its independent seed copy."""
    build_started = time.perf_counter()
    import numpy as np
    import pandas as pd
    import zarr

    prepared = time.perf_counter()
    frame, assets = _inputs(config)
    product = (Path(config['existing_output_root']) if config['operation'] == 'update'
               else Path(output_dir) / 'product')
    if config['operation'] == 'build' and product.exists():
        raise FileExistsError(f'Build destination already exists: {product}')
    store = (product / config['tile'] / f"scenes_{config['direction']}" / 'zarr' /
             f"s1grits_scenes_{config['tile']}_{config['direction']}_TK{config['track']}.zarr")
    index_path = product / 'scene_source_index.parquet'
    events = sorted(frame.groupby('acquisition_id', sort=False), key=lambda item: item[1].acq_dt.min())
    entries = [{'time_utc': part.acq_dt.min().isoformat(), 'tile': config['tile'],
                'platform': config['platform'], 'direction': config['direction'], 'track': int(config['track']),
                'acquisition_id': str(key), 'pass_id': int(part.pass_id.iloc[0]),
                'source_products': part.opera_id.tolist(), 'store': store.relative_to(product).as_posix()}
               for key, part in events]
    index = pd.DataFrame(entries)
    if store.exists() != index_path.exists():
        raise ValueError('Update seed must contain both its cube and source index')
    old_count = 0
    if store.exists():
        old = pd.read_parquet(index_path)
        cube = zarr.open_group(str(store), mode='r')
        _check_grid(cube, config['grid'])
        _check_index(cube, old)
        cube.store.close()
        for field in ('platform', 'direction', 'track', 'tile'):
            if not old[field].eq(config[field]).all():
                raise ValueError(f'Update seed differs in {field}')
        if set(old.acquisition_id) & set(index.acquisition_id) or index.time_utc.min() <= old.time_utc.max():
            raise ValueError('Update must contain strictly newer, previously absent acquisitions')
        old_count = len(old)
        index = pd.concat([old, index], ignore_index=True)
    validation_s = time.perf_counter() - prepared
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    product.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    if config['arm'] == 'S1_scenes':
        records, imports = _s1(config, frame, assets, product, Path(output_dir), scenes=True)
        actual = {str(pd.to_datetime(r['datetime'], utc=True)): set(r['opera_ids']) for r in records}
        expected = {str(part.acq_dt.min()): set(part.opera_id) for _, part in events}
        if actual != expected:
            raise AssertionError('Production QC or grouping changed the frozen event support')
    elif config['arm'] == 'ODC_scenes':
        imports = _odc(config, events, assets, store)
    else:
        from q3_cube_backends import build
        imports = build(config, events, assets, store)
    index.to_parquet(index_path, index=False)
    build_finished = time.perf_counter()
    processing_s = build_finished - started
    result = {'passed': True, 'arm': config['arm'], 'operation': config['operation'],
            'stores': [str(store.resolve())], 'output_root': str(product.resolve()),
            'source_index': str(index_path.resolve()), 'processing_wall_s': processing_s,
            'input_validation_s': validation_s, 'source_products': len(frame), 'source_count': len(assets),
            'build_started_monotonic_s': build_started, 'build_finished_monotonic_s': build_finished,
            'source_bytes_unique': sum(a['bytes'] for a in assets.values()),
            'events_added': len(events), 'events_total': len(index), 'events_before': old_count,
            'imports': imports,
            'actual_input_semantics': 'per_event_first_finite_source_then_positive_power_to_dB',
            'source_order': 'frozen CSV row order within acquisition',
            'workflow_scope': f"real {config['arm']} backend; common event/source contract and Zarr encoding",
            'validation_scope': 'source hashes and construction complete; output reads pending'}
    if not defer_output_reads:
        validate_output(config, result)
    return result


def validate_output(config, result):
    """Read every output value after all timed group construction has finished."""
    import numpy as np
    import pandas as pd
    import zarr

    started = time.perf_counter()
    cube = zarr.open_group(result['stores'][0], mode='r')
    finite = {}
    try:
        _check_grid(cube, config['grid'])
        _check_index(cube, pd.read_parquet(result['source_index']))
        for band in ('VV_dB', 'VH_dB'):
            finite[band] = 0
            for ti in range(cube['time'].shape[0]):
                for row in range(0, config['grid']['height'], 256):
                    values = cube[band][ti, row:row+256, :]
                    if np.isinf(values).any():
                        raise ValueError(f'Infinite values in {band}: {result["stores"][0]}')
                    finite[band] += int(np.isfinite(values).sum())
    finally:
        cube.store.close()
    result.update(finite_values=finite, output_validation_s=time.perf_counter()-started,
                  validation_scope='source hashes, grid/time/index, complete band reads and no Inf; cross-arm comparison is separate')


def _inputs(config):
    import pandas as pd
    from rasterio.transform import Affine

    if config['arm'] not in {'S1_scenes', 'ODC_scenes', 'STACKSTAC_scenes', 'XCUBE_scenes', 'ODCCORE_scenes', 'GDALCUBES_scenes'} or config['operation'] not in {'build', 'update'}:
        raise ValueError('Unknown scene-cube arm or operation')
    if config['input_state'] != 'source_ready':
        raise ValueError('This benchmark requires local source_ready inputs; downloading is disabled')
    frame = pd.read_csv(config['rows_path'])
    required = {'opera_id', 'jpl_burst_id', 'acquisition_id', 'acq_dt', 'track_number', 'platform',
                'orbit_pass', 'pass_id', 'acq_group_id_within_mgrs_tile', 'url_copol', 'url_crosspol'}
    if not required <= set(frame):
        raise ValueError(f'Missing source columns: {sorted(required - set(frame))}')
    frame['acq_dt'] = pd.to_datetime(frame.acq_dt, utc=True)
    frame = frame[(frame.acq_dt >= pd.to_datetime(config['start'], utc=True)) &
                  (frame.acq_dt < pd.to_datetime(config['end'], utc=True))].copy().reset_index(drop=True)
    if frame.empty or frame.opera_id.duplicated().any():
        raise ValueError('Require nonempty, unique frozen product rows')
    for column, field in [('platform', 'platform'), ('orbit_pass', 'direction'), ('track_number', 'track')]:
        if not frame[column].eq(config[field]).all():
            raise ValueError(f'Frozen source {column} differs from config.{field}')
    if (frame.groupby('acquisition_id')[['pass_id', 'acq_group_id_within_mgrs_tile']].nunique() != 1).any().any():
        raise ValueError('Each event must have one physical orbit and production group')
    if frame.groupby(['pass_id', 'acq_group_id_within_mgrs_tile']).acquisition_id.nunique().max() != 1:
        raise ValueError('Production group would merge different physical events')
    if frame.groupby('acquisition_id').acq_dt.min().dt.floor('s').duplicated().any():
        raise ValueError('Scene writer requires distinct event times at second precision')
    frame['acq_datetime'] = frame.acq_dt
    frame['track_token'] = frame.track_number.astype(int).astype(str)
    frame['_source_row'] = range(len(frame))
    grid = config['grid']; transform = Affine(*grid['transform'])
    if grid['width'] <= 0 or grid['height'] <= 0 or transform.a <= 0 or transform.e >= 0 or transform.b or transform.d:
        raise ValueError('Require a positive-size north-up grid')
    urls = set(frame.url_copol) | set(frame.url_crosspol)
    assets = {a['url']: dict(a) for a in json.loads(Path(config['assets_path']).read_text(encoding='utf-8-sig')) if a['url'] in urls}
    if set(assets) != urls:
        raise ValueError('Frozen assets must cover all input URLs')
    audit = (json.loads(Path(config['source_audit_path']).read_text())['assets']
             if config.get('source_audit_path') else None)
    for asset in assets.values():
        path = Path(asset.get('native_path') or asset.get('cache_path') or asset.get('path', ''))
        stat = path.stat()
        if audit is None:
            accepted = stat.st_size == asset['bytes'] and _sha(path) == asset['sha256']
        else:
            record = audit[str(path.resolve())]
            accepted = (record['bytes'] == stat.st_size == asset['bytes'] and
                        record['mtime_ns'] == stat.st_mtime_ns and record['sha256'] == asset['sha256'])
        if not accepted:
            raise ValueError(f'Frozen source differs: {path}')
        asset['local_path'] = str(path.resolve())
    return frame, assets


def _check_grid(cube, grid):
    import numpy as np

    transform = grid['transform']
    for name, expected in [('x', transform[2]+(np.arange(grid['width'])+.5)*transform[0]),
                           ('y', transform[5]+(np.arange(grid['height'])+.5)*transform[4])]:
        np.testing.assert_allclose(cube[name][:], expected, atol=1e-7, rtol=0)
    if cube.attrs['crs'] != grid['crs'] or list(cube.attrs['transform']) != list(transform):
        raise ValueError('Stored CRS/transform differs from the frozen grid')
    for band in ('VV_dB', 'VH_dB'):
        if cube[band].shape != (cube['time'].shape[0], grid['height'], grid['width']):
            raise ValueError('Stored dimensions differ from the frozen grid/time')


def _check_index(cube, index):
    import numpy as np
    import pandas as pd

    times = pd.to_datetime(index.time_utc, utc=True).dt.tz_localize(None).values
    np.testing.assert_array_equal(cube['time'][:], times)


def _odc(config, events, assets, store):
    import dask.array as da
    import numpy as np
    import odc.stac
    from odc.geo.geobox import GeoBox
    import pystac
    import rasterio
    from rasterio.transform import Affine
    from rasterio.warp import transform_bounds
    from shapely.geometry import box, mapping

    sys.path.insert(0, str(Path(config['core_src']).resolve()))
    from s1grits.scenes.store import _init_zarr_2band

    grid = config['grid']; transform = Affine(*grid['transform'])
    height, width = grid['height'], grid['width']
    group = _init_zarr_2band(store, transform.c+(np.arange(width)+.5)*transform.a,
                            transform.f+(np.arange(height)+.5)*transform.e, grid['crs'],
                            transform, 256, 256, 'scenes_ARDC')
    for _, part in events:
        items = []
        for row in part.itertuples():
            with rasterio.open(assets[row.url_copol]['local_path']) as source:
                bounds = transform_bounds(source.crs, 'EPSG:4326', *source.bounds)
                properties = {'proj:epsg': source.crs.to_epsg(), 'proj:shape': [source.height, source.width],
                              'proj:transform': list(source.transform)[:6]}
            item = pystac.Item(row.opera_id, mapping(box(*bounds)), list(bounds), row.acq_dt.to_pydatetime(), properties)
            item.collection_id = 'q3-frozen-rtc'
            for band, url in [('VV', row.url_copol), ('VH', row.url_crosspol)]:
                with rasterio.open(assets[url]['local_path']) as source:
                    item.add_asset(band, pystac.Asset(assets[url]['local_path'], media_type=pystac.MediaType.COG,
                        roles=['data'], extra_fields={'raster:bands': [{'data_type': 'float32', 'nodata': source.nodata}]}))
            items.append(item)
        dataset = odc.stac.load(items, bands=['VV', 'VH'], groupby='id', preserve_original_order=True,
                               geobox=GeoBox((height, width), transform, grid['crs']), resampling='nearest',
                               dtype='float32', chunks={'x': 256, 'y': 256}, fail_on_error=True)
        # Reduction is bounded by one spatial chunk of one event, not the whole source stack.
        stack = da.stack([dataset.VV.data, dataset.VH.data], axis=1)
        fused = da.map_blocks(_first_valid_db, stack, drop_axis=0, dtype='float32')
        values = fused.compute(scheduler='threads', num_workers=config.get('compute_workers', 1))
        t = group['time'].shape[0]
        for bi, band in enumerate(('VV_dB', 'VH_dB')):
            group[band].resize((t+1, height, width))
            group[band][t] = values[bi]
        group['time'].resize((t+1,))
        group['time'][t] = part.acq_dt.min().tz_localize(None).to_datetime64()
    group.store.close()
    return {'odc_stac': odc.stac.__file__, 'adapter': str(Path(__file__).resolve()),
            'storage_helper': _init_zarr_2band.__module__}


def _first_valid_db(stack):
    import numpy as np

    valid = np.isfinite(stack) & (stack != -9999)
    first = np.take_along_axis(stack, valid.argmax(axis=0)[None], axis=0)[0]
    result = np.full(first.shape, np.nan, dtype='float32')
    # Production scenes retain finite nonpositive values during fusion, then mask them in dB.
    usable = valid.any(axis=0) & (first > 0)
    result[usable] = 10*np.log10(first[usable])
    return result
