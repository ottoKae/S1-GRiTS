"""Q4 local RTC arms and thin adapters to the real S1-GRiTS writers."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sys
import time
import warnings


def run(config: dict, output_dir: Path) -> dict:
    """Write monthly products; an append explicitly names its existing product root."""
    arm = config['arm']
    if arm not in {'S1_monthly', 'S1_monthly_append', 'S1_monthly_rebuild', 'ODC_STAC', 'Rasterio'}:
        raise ValueError(f'Unsupported RTC arm: {arm}')
    return _produce(config, Path(output_dir), scenes=False)


def build_scenes(config: dict, output_dir: Path) -> dict:
    """Build actual per-acquisition S1 products for the P point adapters."""
    return _produce({**config, 'arm': 'S1_scenes'}, Path(output_dir), scenes=True)


def _produce(config, output_dir, scenes):
    import numpy as np
    import pandas as pd
    import zarr

    output_dir.mkdir(parents=True, exist_ok=True)
    prepared = time.perf_counter()
    frame, assets = _inputs(config)
    input_validation_s = time.perf_counter() - prepared
    append = config['arm'] == 'S1_monthly_append'
    product = Path(config['existing_output_root']) if append else output_dir / 'product'
    if not append and product.exists():
        raise FileExistsError(f'New product destination already exists: {product}')
    if append and not list(product.rglob('*.zarr')):
        raise ValueError('Append requires an existing, accepted product root')
    product.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    if config['arm'].startswith('S1_'):
        records, imports = _s1(config, frame, assets, product, output_dir, scenes)
    else:
        records = _baseline_monthly(config, frame, assets, product)
        imports = {'implementation': str(Path(__file__).resolve())}
    stores = sorted(str(p.resolve()) for p in product.rglob('*.zarr'))
    if len(stores) != 1:
        raise RuntimeError(f'Expected one track store, got {len(stores)}')
    store = stores[0]
    index_path = product / ('scene_source_index.parquet' if scenes else 'monthly_source_index.parquet')
    rows = []
    for record in records:
        stamp = pd.Timestamp(record['datetime'])
        stamp = stamp.tz_localize('UTC') if stamp.tzinfo is None else stamp.tz_convert('UTC')
        products = sorted(record['opera_ids'])
        row = {'time_utc': stamp.isoformat(), 'tile': config['tile'],
               'direction': config['direction'], 'track': int(frame.track_number.iloc[0]),
               'source_products': products, 'store': store}
        if scenes:
            matched = frame.set_index('opera_id').loc[products]
            if matched.acquisition_id.nunique() != 1 or matched.pass_id.nunique() != 1:
                raise AssertionError('A written scene maps to conflicting frozen acquisition identities')
            row.update(acquisition_id=str(matched.acquisition_id.iloc[0]), pass_id=int(matched.pass_id.iloc[0]))
        rows.append(row)
    index = pd.DataFrame(rows)
    if append and index_path.exists():
        index = pd.concat([pd.read_parquet(index_path), index], ignore_index=True)
    index = index.drop_duplicates('time_utc', keep='first').sort_values('time_utc')
    index.to_parquet(index_path, index=False)
    processing_wall_s = time.perf_counter() - started
    cube = zarr.open_group(store, mode='r')
    times = pd.to_datetime(np.asarray(cube['time'][:]))
    if len(index) != len(times) or not np.array_equal(
            pd.to_datetime(index.time_utc, utc=True).dt.tz_localize(None).values,
            times.values):
        raise AssertionError('Source index does not match the product time axis')
    grid = config['grid']; affine = grid['transform']
    expected_x = affine[2] + (np.arange(grid['width'])+.5)*affine[0]
    expected_y = affine[5] + (np.arange(grid['height'])+.5)*affine[4]
    if not np.allclose(cube['x'][:], expected_x, atol=1e-7, rtol=0) or not np.allclose(cube['y'][:], expected_y, atol=1e-7, rtol=0):
        raise AssertionError('Product coordinates differ from the frozen grid')
    finite = {}
    for band in ('VV_dB', 'VH_dB'):
        array = cube[band]
        if array.shape != (len(times), grid['height'], grid['width']):
            raise AssertionError('Product dimensions differ from the frozen grid')
        finite[band] = sum(int(np.isfinite(array[t, y:y+256, :]).sum())
                           for t in range(len(times)) for y in range(0, grid['height'], 256))
    calendar = pd.period_range(pd.Timestamp(config['start']).strftime('%Y-%m'),
                               (pd.Timestamp(config['end']) - pd.Timedelta(nanoseconds=1)).strftime('%Y-%m'), freq='M')
    present = set(times.strftime('%Y-%m'))
    support = [{'month': str(month), 'written': str(month) in present} for month in calendar]
    cube.store.close()
    (output_dir / 'month_support.json').write_text(json.dumps(support, indent=2) + '\n', encoding='utf-8')
    return {'passed': True, 'stores': stores, 'source_index': str(index_path.resolve()), 'output_root': str(product.resolve()),
            'catalog_records': records,
            'processing_wall_s': processing_wall_s, 'input_validation_s': input_validation_s,
            'source_count': len(assets), 'source_bytes_unique': sum(a['bytes'] for a in assets.values()),
            'source_products': len(frame), 'events': int(frame.acquisition_id.nunique()),
            'month_support': support, 'imports': imports,
            'actual_input_semantics': 'physical_acquisition_first_valid' if scenes else 'aligned_source_stack_entry',
            'count_unit': None if scenes else 'finite_VV_aligned_source_stack_entry',
            'native_count_unit': None if scenes else 'finite_VV_aligned_source_stack_entry',
            'finite_values': finite, 'validation_scope': 'source hashes, product dimensions/coordinates/time/index and complete band reads; cross-arm numerical equivalence is separate',
            'source_scope': 'event_candidate_products' if scenes else 'month_candidate_products',
            'workflow_scope': 'real_loader_and_writer_with_frozen_catalogue; not full CLI/catalogue workflow'}


def _inputs(config):
    import pandas as pd
    from rasterio.transform import Affine

    frame = pd.read_csv(config['rows_path'])
    required = {'opera_id', 'jpl_burst_id', 'acquisition_id', 'acq_dt', 'track_number',
                'pass_id', 'acq_group_id_within_mgrs_tile', 'url_copol', 'url_crosspol'}
    if not required <= set(frame):
        raise ValueError(f'Missing source columns: {sorted(required - set(frame))}')
    frame['acq_dt'] = pd.to_datetime(frame.acq_dt, utc=True)
    start, end = pd.Timestamp(config['start']), pd.Timestamp(config['end'])
    start = start.tz_localize('UTC') if start.tzinfo is None else start.tz_convert('UTC')
    end = end.tz_localize('UTC') if end.tzinfo is None else end.tz_convert('UTC')
    frame = frame[(frame.acq_dt >= start) & (frame.acq_dt < end)].copy().reset_index(drop=True)
    if frame.empty or frame.opera_id.duplicated().any() or frame.track_number.nunique() != 1:
        raise ValueError('Require nonempty, unique product rows for one relative orbit')
    if config.get('track') is not None and not frame.track_number.eq(int(config['track'])).all():
        raise ValueError('Frozen source track does not match config.track')
    if 'orbit_pass' in frame and not frame.orbit_pass.astype(str).str.upper().eq(str(config['direction']).upper()).all():
        raise ValueError('Frozen source orbit_pass does not match config.direction')
    frame['acq_datetime'] = frame.acq_dt
    frame['track_token'] = frame.track_number.astype(int).astype(str)
    frame['_source_row'] = range(len(frame))
    grid = config['grid']
    transform = Affine(*grid['transform'])
    if grid['width'] <= 0 or grid['height'] <= 0 or transform.a <= 0 or transform.e >= 0 or transform.b or transform.d:
        raise ValueError('Require a positive-size north-up target grid')
    if config['input_state'] not in {'source_ready', 'fresh_client', 'cube_ready'}:
        raise ValueError('Unknown RTC input_state')
    urls = set(frame.url_copol) | set(frame.url_crosspol)
    assets = {a['url']: dict(a) for a in json.loads(Path(config['assets_path']).read_text(encoding='utf-8-sig')) if a['url'] in urls}
    if set(assets) != urls:
        raise ValueError('Frozen assets do not cover every VV/VH source URL')
    for asset in assets.values():
        if config['input_state'] != 'fresh_client':
            path = Path(asset.get('native_path') or asset.get('cache_path') or asset.get('path', ''))
            if path.stat().st_size != asset['bytes'] or _sha(path) != asset['sha256']:
                raise ValueError(f'Frozen source differs: {path}')
            asset['local_path'] = str(path)
    if not config['arm'].startswith('S1_') and config['input_state'] != 'source_ready':
        raise ValueError('ODC/Rasterio common-input arms require source_ready')
    if frame.groupby(frame.acq_dt.dt.strftime('%Y-%m')).size().max() > 255:
        raise ValueError('Monthly source stack can overflow the production uint8 count')
    return frame, assets


@contextmanager
def _transport(config, assets, output_dir):
    from s1grits import asf_io, burst_cache

    original = asf_io._download_to_bytes
    old_cache = burst_cache._CACHE
    if config['input_state'] == 'fresh_client':
        cache = output_dir / 'source_cache'
        if cache.exists():
            raise FileExistsError('fresh_client source cache must not already exist')
        burst_cache.configure(cache)
    else:
        burst_cache.configure(None)
        asf_io._download_to_bytes = lambda url, **kwargs: Path(assets[url]['local_path']).read_bytes()
    try:
        yield
        if config['input_state'] == 'fresh_client':
            for url, asset in assets.items():
                path = burst_cache.path_for(url)
                if path is None or path.stat().st_size != asset['bytes'] or _sha(path) != asset['sha256']:
                    raise ValueError('Downloaded bytes differ from the frozen asset identity')
    finally:
        asf_io._download_to_bytes = original
        burst_cache._CACHE = old_cache


def _s1(config, frame, assets, product, output_dir, scenes):
    import numpy as np
    from rasterio.transform import Affine

    sys.path.insert(0, str(Path(config['core_src']).resolve()))
    from s1grits import asf_io, lazy_burst, batch_spill
    from s1grits.scenes.support import _sanitize_prof_arrays
    from s1grits.scenes.scene_writer import _write_scenes_output
    from s1grits.scenes.smonthly_writer import _write_monthly_output_scenes
    from s1grits.scenes.pipeline import _prepare_valid_clean_indices_for_monthly
    from s1grits.stac_builder import set_stac_output_enabled

    if not Path(asf_io.__file__).resolve().is_relative_to(Path(config['core_src']).resolve()):
        raise RuntimeError('Another S1-GRiTS version is already imported; use a fresh worker')
    set_stac_output_enabled(False)
    lazy_burst.configure(False)
    batch_spill.configure(None)
    grid = config['grid']; transform = Affine(*grid['transform'])
    width, height = grid['width'], grid['height']
    common = dict(mgrs_tile_id=config['tile'], direction_label=config['direction'], tile_dir=product / config['tile'],
                  target_crs=grid['crs'], target_res=transform.a, generate_cog=False, generate_preview=False,
                  chunk_y=256, chunk_x=256, cog_block=256, processing_level='ARDC', transform=transform,
                  width=width, height=height, x_coords=transform.c + (np.arange(width)+.5)*transform.a,
                  y_coords=transform.f + (np.arange(height)+.5)*transform.e, tile_clip=False,
                  features_ratio=False, features_rvi=False, features_glcm=False, resampling_method='nearest')
    token = str(frame.track_number.iloc[0]); bursts = set(frame.jpl_burst_id)
    all_records = []
    with _transport(config, assets, output_dir):
        for _, batch in frame.groupby(frame.acq_dt.dt.strftime('%Y-%m'), sort=True):
            batch = batch.copy().reset_index(drop=True); batch['_source_row'] = range(len(batch))
            vv, pv, vh, ph, dates, positions = asf_io.load_and_despeckle_rtc_strict(
                batch, max_workers=config.get('workers', 1), do_despeckle=False,
                scene_max_retries=0, max_failed_ratio=0, return_source_indices=True)
            if positions != list(range(len(batch))):
                raise RuntimeError('The production loader rejected frozen source rows')
            vv, pv, vh, ph, dates, clean = _sanitize_prof_arrays(vv, pv, vh, ph, dates, batch)
            if len(clean) != len(batch):
                raise RuntimeError('Source profile sanitization removed a frozen product')
            values = dict(final_vv=vv, prof_vv=pv, final_vh=vh, prof_vh=ph, clean_dates=dates)
            if scenes:
                records = _write_scenes_output(**common, **values, df_rtc_ts=clean, do_despeckle=False,
                    blockwise_threads=config.get('compute_workers', 1), track_footprint={token: len(bursts)},
                    track_footprint_ids={token: bursts}, incomplete_policy='warn')
            else:
                valid = _prepare_valid_clean_indices_for_monthly(config['tile'], config['direction'],
                    vv, pv, vh, ph, dates, clean, grid['crs'], transform, width, height, tile_clip=False,
                    track_footprint={token: len(bursts)}, track_footprint_ids={token: bursts},
                    incomplete_policy='warn', clean_source_rows=positions, resampling_method='nearest')
                if valid != set(range(len(batch))):
                    raise RuntimeError('Production QC changed the frozen common-input support')
                records = _write_monthly_output_scenes(**common, **values, df_batch=clean,
                    on_time_conflict='skip', monthly_cfg={'composite_method': 'median',
                    'blockwise_threads': config.get('compute_workers', 1)},
                    valid_clean_indices=valid, clean_source_rows=positions)
            all_records.extend(records)
    return all_records, {'asf_io': asf_io.__file__, 'writer': _write_scenes_output.__module__ if scenes else _write_monthly_output_scenes.__module__}


def _baseline_monthly(config, frame, assets, product):
    import numpy as np
    import pandas as pd
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import Affine
    from rasterio.vrt import WarpedVRT
    from rasterio.windows import Window
    import zarr
    from zarr.codecs import ZstdCodec

    grid = config['grid']; transform = Affine(*grid['transform'])
    height, width = grid['height'], grid['width']
    months = list(frame.groupby(frame.acq_dt.dt.strftime('%Y-%m'), sort=True))
    times = np.asarray([part.acq_dt.sort_values().iloc[len(part)//2].tz_localize(None).to_datetime64()
                        for _, part in months], dtype='datetime64[ns]')
    store = product / 'monthly.zarr'
    group = zarr.open_group(str(store), mode='w-', zarr_format=3)
    group.attrs.update({'crs': grid['crs'], 'transform': list(transform)[:6],
                        'count_unit': 'finite_VV_aligned_source_stack_entry'})
    codec = [ZstdCodec(level=7, checksum=False)]
    shape = (len(months), height, width)
    for name in ('VV_dB', 'VH_dB', 'n_obs'):
        group.create_array(name, shape=shape, dtype='u1' if name == 'n_obs' else 'f4', chunks=(1,256,256),
                           fill_value=0 if name == 'n_obs' else np.nan, compressors=codec,
                           dimension_names=('time','y','x'))
    for name, data in {'x': transform.c+(np.arange(width)+.5)*transform.a,
                       'y': transform.f+(np.arange(height)+.5)*transform.e}.items():
        group.create_array(name, data=data, compressors=codec, dimension_names=(name,))
    records, written_times = [], []
    for mi, (_, part) in enumerate(months):
        # Load each frozen month once; rebuilding readers/STAC per output chunk biases the baseline.
        if config['arm'] == 'ODC_STAC':
            aligned = _odc_block(part, assets, grid['crs'], transform, (height, width))
        else:
            aligned = np.empty((len(part), 2, height, width), dtype='f4')
            for si, source in enumerate(part.itertuples()):
                for bi, url in enumerate((source.url_copol, source.url_crosspol)):
                    with rasterio.open(assets[url]['local_path']) as ds:
                        with WarpedVRT(ds, crs=grid['crs'], transform=transform, width=width, height=height,
                                       resampling=Resampling.nearest, dtype='float32', nodata=np.nan) as vrt:
                            aligned[si, bi] = vrt.read(1, masked=True).filled(np.nan)
        finite_vv = 0
        for row in range(0, height, 256):
            for col in range(0, width, 256):
                window = Window(col, row, min(256, width-col), min(256, height-row))
                block_shape = (int(window.height), int(window.width))
                arrays = aligned[:, :, row:row+block_shape[0], col:col+block_shape[1]]
                arrays[~np.isfinite(arrays) | (arrays <= 0)] = np.nan
                count = np.isfinite(arrays[:, 0]).sum(axis=0).astype('u1')
                finite_vv += int((count > 0).sum())
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', RuntimeWarning)
                    median = np.nanmedian(arrays, axis=0)
                with np.errstate(invalid='ignore', divide='ignore'):
                    db = (10*np.log10(median)).astype('f4')
                selection = (len(records), slice(row,row+block_shape[0]), slice(col,col+block_shape[1]))
                group['VV_dB'][selection] = db[0]
                group['VH_dB'][selection] = db[1]
                group['n_obs'][selection] = count
        del aligned, arrays
        if finite_vv:
            records.append({'datetime': pd.Timestamp(times[mi]), 'opera_ids': part.opera_id.tolist()})
            written_times.append(times[mi])
    for name in ('VV_dB', 'VH_dB', 'n_obs'):
        group[name].resize((len(records), height, width))
    group.create_array('time', data=np.asarray(written_times, dtype='datetime64[ns]'), compressors=codec, dimension_names=('time',))
    group.store.close()
    return records


def _odc_block(frame, assets, crs, transform, shape):
    import numpy as np
    import rasterio
    import pystac
    import odc.stac
    from odc.geo.geobox import GeoBox
    from rasterio.warp import transform_bounds
    from shapely.geometry import box, mapping

    items = []
    for row in frame.itertuples():
        with rasterio.open(assets[row.url_copol]['local_path']) as ds:
            bounds = transform_bounds(ds.crs, 'EPSG:4326', *ds.bounds)
            properties = {'proj:epsg': ds.crs.to_epsg(), 'proj:shape': [ds.height, ds.width],
                          'proj:transform': list(ds.transform)[:6]}
        item = pystac.Item(row.opera_id, mapping(box(*bounds)), list(bounds), row.acq_dt.to_pydatetime(), properties)
        item.collection_id = 'q4-frozen-rtc'
        for name, url in [('VV', row.url_copol), ('VH', row.url_crosspol)]:
            with rasterio.open(assets[url]['local_path']) as ds:
                item.add_asset(name, pystac.Asset(assets[url]['local_path'], media_type=pystac.MediaType.COG,
                    roles=['data'], extra_fields={'raster:bands': [{'data_type': 'float32', 'nodata': ds.nodata}]}))
        items.append(item)
    # The real monthly writer counts aligned source entries, so do not fuse equal-time bursts here.
    ds = odc.stac.load(items, bands=['VV','VH'], groupby='id', preserve_original_order=True,
                       geobox=GeoBox(shape, transform, crs), resampling='nearest', dtype='float32',
                       chunks=None, pool=None, fail_on_error=True)
    return np.stack([ds.VV.values, ds.VH.values], axis=1)


def query_cube(store, selection):
    """Read and materialize both bands for a caller-declared cube query."""
    import numpy as np
    import zarr

    started = time.perf_counter()
    cube = zarr.open_group(str(store), mode='r')
    values = np.stack([np.asarray(cube[name][selection]) for name in ('VV_dB','VH_dB')])
    cube.store.close()
    return values, {'wall_s': time.perf_counter()-started, 'finite_values': int(np.isfinite(values).sum()),
                    'returned_bytes': int(values.nbytes), 'input_state': 'cube_ready'}


def _sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()
