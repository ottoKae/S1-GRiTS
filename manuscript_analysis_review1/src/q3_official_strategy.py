"""Adapt aligned S1-GRiTS candidates to an unmodified OPERA mosaic module."""
from contextlib import contextmanager
import importlib.util
from pathlib import Path
from threading import Lock
from time import perf_counter
from types import SimpleNamespace
from uuid import uuid4

from q3_rtc_benchmark import sha


def load_official(path, expected_sha):
    if sha(Path(path)) != expected_sha:
        raise ValueError('Official mosaic source identity changed')
    spec = importlib.util.spec_from_file_location('q3_frozen_opera_mosaic', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextmanager
def strategy(config, metrics):
    import numpy as np
    from rasterio.transform import Affine
    from s1grits.scenes import scene_writer
    from s1grits.scenes.mosaic import _prealign_scenes_to_master_grid, _scene_dst_bounds
    from q3_mosaic_strategy import _load_weights

    modes = {'MEAN': 'average', 'LOOKS': 'average', 'CENTER': 'bursts_center', 'FIRST': 'first'}
    mode = modes[config['mosaic_strategy']]
    official = load_official(config['official_path'], config['official_sha256'])
    original = scene_writer._mosaic_align_scene_window
    order, grid = config['source_order'], config['grid']
    transform = Affine(*grid['transform'])
    expected = list(range(len(order)))
    cache, lock = {}, Lock()
    metrics.update(weights_load_s=0., weights_align_s=0., adapter_s=0., official_mosaic_s=0.,
                   official_calls=0, prepared_input_bytes=0, source_counts=[])
    weights = weight_profiles = None
    if config['mosaic_strategy'] == 'LOOKS':
        metrics['weights_read_bytes'] = 0
        started = perf_counter()
        weights, weight_profiles = _load_weights(order, config['looks_by_source'], metrics)
        metrics['weights_load_s'] = perf_counter()-started
        started = perf_counter()
        weights, weight_profiles = _prealign_scenes_to_master_grid(weights, weight_profiles,
            transform, grid['crs'], grid['height'], grid['width'])
        metrics['weights_align_s'] = perf_counter()-started

    def mosaic(indices, arrays, profiles, height, width, transform, crs, ys, xs,
               scene_bounds=None, resampling=None):
        key = id(arrays)
        with lock:
            if key not in cache:
                unique = list(dict.fromkeys(indices))
                if unique != expected or len(arrays) != len(order):
                    raise ValueError('Candidate order differs from the frozen event')

                def candidates():
                    for i in unique:
                        bounds = _scene_dst_bounds(arrays[i], profiles[i], transform, crs,
                                                   height, width, margin=0)
                        if bounds is None:
                            raise ValueError('Missing candidate footprint')
                        r0, r1, c0, c1 = bounds
                        if r1 <= r0 or c1 <= c0:
                            continue
                        args = (height, width, transform, crs, slice(r0, r1), slice(c0, c1))
                        power = original([i], arrays, profiles, *args)
                        if power is None or not np.isfinite(power).any():
                            continue
                        weight = None if weights is None else original([i], weights, weight_profiles, *args)
                        if weights is not None and weight is None:
                            weight = np.full(power.shape, np.nan, dtype='f4')
                        yield power, weight, transform * Affine.translation(c0, r0)

                cache[key] = official_from_aligned(official, candidates(), grid, mode, metrics)
            result = cache[key][ys, xs]
        return result

    scene_writer._mosaic_align_scene_window = mosaic
    try:
        yield
    finally:
        scene_writer._mosaic_align_scene_window = original


def official_from_aligned(official, candidates, grid, mode, metrics):
    """Keep each aligned burst's clipped footprint; do not pad it to the whole tile."""
    import numpy as np
    from osgeo import gdal, osr

    gdal.UseExceptions()
    a, _, x, _, e, y = grid['transform']
    geogrid = SimpleNamespace(start_x=x, start_y=y, spacing_x=a, spacing_y=e,
        width=grid['width'], length=grid['height'], epsg=int(grid['crs'].split(':')[1]))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(geogrid.epsg)
    paths, looks, temporary = [], [], []
    token = uuid4().hex
    started = perf_counter()
    compute_s = 0.
    try:
        for i, (power, weight, transform) in enumerate(candidates):
            if weight is not None:
                # STATIC coverage can exceed dynamic coverage; only dynamic candidates may contribute weight.
                outside = ~np.isfinite(power)
                metrics['weights_masked_outside_dynamic'] = metrics.get('weights_masked_outside_dynamic', 0) + int(
                    (outside & np.isfinite(weight)).sum())
                weight = np.where(outside, np.nan, weight)
            for name, values, target in [('power', power, paths), ('looks', weight, looks)]:
                if values is None:
                    continue
                path = f'/vsimem/q3_{token}_{i}_{name}.tif'
                temporary.append(path)
                ds = gdal.GetDriverByName('GTiff').Create(path, values.shape[1], values.shape[0], 1, gdal.GDT_Float32)
                ds.SetGeoTransform(transform.to_gdal())
                ds.SetProjection(srs.ExportToWkt())
                ds.GetRasterBand(1).SetNoDataValue(float('nan'))
                ds.GetRasterBand(1).WriteArray(values)
                ds = None
                metrics['prepared_input_bytes'] += values.nbytes
                target.append(path)
            assert not official.requires_reprojection(geogrid, paths[-1], looks[-1] if looks else None)
        assert paths and (not looks or len(paths) == len(looks))
        begin_compute = perf_counter()
        result = official.compute_mosaic_array(paths, looks, mode, geogrid_in=geogrid, verbose=False)
        compute_s = perf_counter()-begin_compute
        values = result['mosaic_array'][0]
        assert values.shape == (grid['height'], grid['width']) and not np.isinf(values).any()
        metrics['official_calls'] += 1
        metrics['source_counts'].append(len(paths))
        return values
    finally:
        for path in temporary:
            gdal.Unlink(path)
        metrics['official_mosaic_s'] += compute_s
        metrics['adapter_s'] += perf_counter()-started-compute_s
