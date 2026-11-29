"""Additional real cube readers with the existing Q3 event/output contract."""
from pathlib import Path
import json
import os
import subprocess
import sys


def build(config, events, assets, store):
    import numpy as np
    from rasterio.transform import Affine

    sys.path.insert(0, str(Path(config['core_src']).resolve()))
    from s1grits.scenes.store import _init_zarr_2band
    grid = config['grid']
    transform = Affine(*grid['transform'])
    height, width = grid['height'], grid['width']
    group = _init_zarr_2band(store, transform.c+(np.arange(width)+.5)*transform.a,
                            transform.f+(np.arange(height)+.5)*transform.e,
                            grid['crs'], transform, 256, 256, 'scenes_ARDC')
    try:
        readers = {'STACKSTAC_scenes': stackstac_event, 'XCUBE_scenes': xcube_event,
                   'ODCCORE_scenes': odccore_event, 'GDALCUBES_scenes': gdalcubes_event}
        for _, part in events:
            values = readers[config['arm']](config, part, assets)
            t = group['time'].shape[0]
            for bi, band in enumerate(('VV_dB', 'VH_dB')):
                group[band].resize((t+1, height, width))
                group[band][t] = values[bi]
            group['time'].resize((t+1,))
            group['time'][t] = part.acq_dt.min().tz_localize(None).to_datetime64()
    finally:
        group.store.close()
    return {'reader': readers[config['arm']].__name__, 'adapter': str(Path(__file__).resolve()),
            'storage_helper': _init_zarr_2band.__module__}


def stac_items(part, assets):
    import pystac
    import rasterio
    from rasterio.warp import transform_bounds
    from shapely.geometry import box, mapping

    items = []
    for row in part.itertuples():
        with rasterio.open(assets[row.url_copol]['local_path']) as source:
            bounds = transform_bounds(source.crs, 'EPSG:4326', *source.bounds)
            properties = {'proj:epsg': source.crs.to_epsg(), 'proj:shape': [source.height, source.width],
                          'proj:transform': list(source.transform)[:6]}
        item = pystac.Item(row.opera_id, mapping(box(*bounds)), list(bounds), row.acq_dt.to_pydatetime(), properties)
        for band, url in [('VV', row.url_copol), ('VH', row.url_crosspol)]:
            with rasterio.open(assets[url]['local_path']) as source:
                item.add_asset(band, pystac.Asset(assets[url]['local_path'], media_type=pystac.MediaType.COG,
                    roles=['data'], extra_fields={'raster:bands': [{'data_type': 'float32', 'nodata': source.nodata}]}))
        items.append(item)
    return items


def stackstac_event(config, part, assets):
    import numpy as np
    import stackstac
    from rasterio.enums import Resampling
    from rasterio.transform import Affine, array_bounds

    grid = config['grid']
    transform = Affine(*grid['transform'])
    stack = stackstac.stack(stac_items(part, assets), assets=['VV', 'VH'],
        epsg=int(grid['crs'].split(':')[1]), resolution=(transform.a, -transform.e),
        bounds=array_bounds(grid['height'], grid['width'], transform), snap_bounds=False,
        resampling=Resampling.nearest, dtype=np.dtype('float32'), fill_value=np.float32(np.nan),
        rescale=False, sortby_date=False, xy_coords='center', chunksize=256,
        errors_as_nodata=())
    stack = stack.where(np.isfinite(stack) & (stack != -9999))
    selected = stackstac.mosaic(stack, dim='time', reverse=True)
    power = selected.compute(scheduler='threads', num_workers=config.get('compute_workers', 8)).values
    result = np.full(power.shape, np.nan, dtype='float32')
    good = np.isfinite(power) & (power > 0)
    result[good] = 10*np.log10(power[good])
    return result


def xcube_event(config, part, assets):
    from contextlib import ExitStack
    import dask.array as da
    import numpy as np
    import rioxarray
    from rasterio.transform import Affine, array_bounds
    from xcube.core.gridmapping import GridMapping
    from xcube.core.resampling import resample_in_space, reproject_dataset
    from q3_rtc_cube import _first_valid_db

    grid = config['grid']
    transform = Affine(*grid['transform'])
    left, bottom, _, _ = array_bounds(grid['height'], grid['width'], transform)
    target = GridMapping.regular(size=(grid['width'], grid['height']), xy_min=(left, bottom),
                                 xy_res=(transform.a, -transform.e), crs=grid['crs'], tile_size=256)
    with ExitStack() as sources:
        arrays = []
        for row in part.itertuples():
            bands = []
            for url in (row.url_copol, row.url_crosspol):
                source = sources.enter_context(rioxarray.open_rasterio(assets[url]['local_path'],
                    masked=True, chunks={'x': 256, 'y': 256}))
                source_ds = source.squeeze('band', drop=True).to_dataset(name='power')
                source_gm = GridMapping.regular(size=(source.rio.width, source.rio.height),
                    xy_min=source.rio.bounds()[:2], xy_res=tuple(abs(v) for v in source.rio.resolution()),
                    crs=source.rio.crs.to_string(), tile_size=256)
                if source_gm.crs == target.crs:
                    aligned = resample_in_space(source_ds, source_gm=source_gm, target_gm=target,
                        var_configs={'power': {'spline_order': 0, 'aggregator': None, 'recover_nan': False}})
                else:
                    aligned = reproject_dataset(source_ds, source_gm=source_gm, target_gm=target,
                        interpolation='nearest', downscale_var_configs={'power': {'aggregator': None}})
                bands.append(aligned.power.data if aligned is not None else
                    da.full((grid['height'], grid['width']), np.nan, chunks=256, dtype='float32'))
            arrays.append(da.stack(bands))
        stack = da.stack(arrays).astype('float32')
        fused = da.map_blocks(_first_valid_db, stack, drop_axis=0, dtype='float32')
        return fused.compute(scheduler='threads', num_workers=config.get('compute_workers', 8))


def odccore_event(config, part, assets):
    import dask.array as da
    import datacube
    from datacube.api.query import GroupBy
    from datacube.index.eo3 import prep_eo3
    from datacube.model import Dataset
    from odc.geo.geobox import GeoBox
    import rasterio
    from rasterio.transform import Affine
    from shapely.geometry import box, mapping
    import uuid
    from q3_rtc_cube import _first_valid_db

    with datacube.Datacube(raw_config={'default': {'index_driver': 'memory'}}) as dc:
        product = dc.index.products.add(dc.index.products.from_doc({'name': 'q3_rtc', 'description': 'Frozen RTC acquisition inputs',
            'metadata_type': 'eo3', 'metadata': {'product': {'name': 'q3_rtc'}},
            'measurements': [{'name': name, 'dtype': 'float32', 'nodata': -9999., 'units': '1'}
                             for name in ('VV', 'VH')]}))
        datasets = []
        for priority, row in enumerate(part.itertuples()):
            paths = [assets[url]['local_path'] for url in (row.url_copol, row.url_crosspol)]
            with rasterio.open(paths[0]) as source:
                doc = {'$schema': 'https://schemas.opendatacube.org/dataset',
                    'id': str(uuid.uuid5(uuid.NAMESPACE_URL, row.opera_id)), 'product': {'name': 'q3_rtc'},
                    'crs': source.crs.to_string(), 'geometry': mapping(box(*source.bounds)),
                    'grids': {'default': {'shape': [source.height, source.width], 'transform': list(source.transform)}},
                    'properties': {'datetime': row.acq_dt.isoformat(), 'q3:priority': priority,
                                   'odc:file_format': 'GeoTIFF'},
                    'measurements': {name: {'path': path, 'band': 1} for name, path in zip(('VV', 'VH'), paths)},
                    'lineage': {}}
            dataset = Dataset(product, prep_eo3(doc), uris=[Path(paths[0]).as_uri()])
            dc.index.datasets.add(dataset)
            datasets.append(dataset)
        grid = config['grid']
        groupby = GroupBy(lambda ds: ds.metadata_doc['properties']['q3:priority'], 'source', '1')
        loaded = dc.load(datasets=datasets, measurements=['VV', 'VH'], group_by=groupby,
            like=GeoBox((grid['height'], grid['width']), Affine(*grid['transform']), grid['crs']),
            resampling='nearest', dask_chunks={'x': 256, 'y': 256})
        stack = da.stack([loaded.VV.data, loaded.VH.data], axis=1)
        fused = da.map_blocks(_first_valid_db, stack, drop_axis=0, dtype='float32')
        return fused.compute(scheduler='threads', num_workers=config.get('compute_workers', 8))


def gdalcubes_event(config, part, assets):
    import numpy as np
    import xarray as xr
    import tempfile

    root = Path(config['gdalcubes_work_root'])
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='event-', dir=root) as temporary:
        folder = Path(temporary)
        payload = {'grid': config['grid'], 'workers': config.get('compute_workers', 8),
            'time': part.acq_dt.min().strftime('%Y-%m-%dT%H:%M:%S'),
            'files': [[assets[url]['local_path'] for url in (row.url_copol, row.url_crosspol)]
                      for row in part.itertuples()], 'output': str(folder / 'event.nc')}
        request = folder / 'request.json'
        request.write_text(json.dumps(payload))
        command = [config['rscript'], str(Path(__file__).with_name('q3_gdalcubes.R')), str(request)]
        r_prefix = Path(config['rscript']).parent.parent
        environment = dict(os.environ, PROJ_DATA=str(r_prefix / 'share/proj'),
                           GDAL_DATA=str(r_prefix / 'share/gdal'))
        completed = subprocess.run(command, capture_output=True, text=True, env=environment)
        if completed.returncode:
            raise RuntimeError(f'gdalcubes event failed: {completed.stderr[-4000:]}')
        power = np.full((2, config['grid']['height'], config['grid']['width']), np.nan, dtype='float32')
        for i in range(1, len(payload['files'])+1):
            with xr.open_dataset(payload['output']+str(i)+'.nc', decode_times=False) as ds:
                candidate = np.stack([ds[name].values[0] for name in ('VV', 'VH')]).astype('float32')
            take = ~np.isfinite(power) & np.isfinite(candidate) & (candidate != -9999)
            power[take] = candidate[take]
        result = np.full(power.shape, np.nan, dtype='float32')
        good = np.isfinite(power) & (power > 0) & (power != -9999)
        result[good] = 10*np.log10(power[good])
        return result
