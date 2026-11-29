"""Private Q3 mosaic intervention using the unchanged scene alignment functions."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
from threading import Lock
from time import perf_counter


@contextmanager
def strategy(config, metrics):
    """Patch only this worker's scene mosaic; yield it for separate window audits.

    ``source_order`` follows the single-event input rows. ``looks_by_source``
    maps each product ID to its frozen weight asset (path, bytes, sha256).
    Diagnostic counts describe calls, so audit each polarization/window once
    outside the scene writer, which also reads VV for its preliminary QC.
    """
    import numpy as np
    from rasterio.enums import Resampling
    from rasterio.transform import Affine
    from s1grits.scenes import scene_writer
    from s1grits.scenes.mosaic import _prealign_scenes_to_master_grid

    mode = config['mosaic_strategy']
    if mode not in {'B', 'F'}:
        raise ValueError(f'Unknown mosaic strategy: {mode}')
    order = config['source_order']
    if not order or len(set(order)) != len(order):
        raise ValueError('Require unique frozen source_order')
    expected_indices = list(range(len(order)))
    diagnostic = config.get('diagnostics', False)
    original = scene_writer._mosaic_align_scene_window
    lock = Lock()
    metrics.update({name: 0.0 for name in (
        'weights_load_s', 'weights_align_s', 'backscatter_align_s',
        'fusion_s', 'baseline_align_select_s')})
    metrics['weights_read_bytes'] = 0
    metrics['native_index_duplicates_removed'] = 0
    if diagnostic:
        metrics['diagnostics'] = {name: 0 for name in (
            'window_calls', 'union_pixels', 'overlap_pixels', 'max_candidates',
            'nonpositive_candidates', 'weight_gaps', 'single_source_pixels',
            'weight_gap_pixels', 'single_source_weight_gaps', 'fallback_pixels',
            'weighted_overlap_pixels', 'range_violations', 'single_source_violations',
            'fallback_violations')}
        metrics['weight_gap_locations'] = []
    canonical_indices = {}
    if mode == 'F':
        if set(config['looks_by_source']) != set(order):
            raise ValueError('Require unique source_order and exactly one weight asset per source')
        started = perf_counter()
        try:
            weights, weight_profiles = _load_weights(order, config['looks_by_source'], metrics)
        finally:
            metrics['weights_load_s'] = perf_counter() - started
        grid = config['grid']
        started = perf_counter()
        weights, weight_profiles = _prealign_scenes_to_master_grid(
            weights, weight_profiles, Affine(*grid['transform']), grid['crs'],
            grid['height'], grid['width'], resampling=Resampling.nearest)
        metrics['weights_align_s'] += perf_counter() - started

    def mosaic(indices, arr_list, prof_list, height, width, transform, target_crs,
               y_slice, x_slice, scene_bounds=None, resampling=Resampling.nearest):
        args = (height, width, transform, target_crs, y_slice, x_slice)
        key = tuple(indices)
        with lock:
            if key not in canonical_indices:
                # The scene writer repeats same-second source indices; both arms use each source once.
                unique = list(dict.fromkeys(key))
                if (unique != expected_indices or len(arr_list) != len(order)
                        or len(prof_list) != len(order)):
                    raise ValueError('Source indices do not match the frozen unique source order')
                canonical_indices[key] = unique
                metrics['native_index_duplicates_removed'] += len(key) - len(unique)
            indices = canonical_indices[key]
        if mode == 'B':
            started = perf_counter()
            result = original(indices, arr_list, prof_list, *args, scene_bounds,
                              resampling=resampling)
            with lock:
                metrics['baseline_align_select_s'] += perf_counter() - started
            return result
        shape = ((y_slice.stop or 0) - (y_slice.start or 0),
                 (x_slice.stop or 0) - (x_slice.start or 0))
        if min(shape) <= 0:
            return None
        numerator = np.zeros(shape, dtype=np.float64)
        denominator = np.zeros(shape, dtype=np.float64)
        counts = np.zeros(shape, dtype=np.uint32)
        first = np.full(shape, np.nan, dtype=np.float32)
        missing_weight = np.zeros(shape, dtype=bool)
        gap_candidates = 0
        align_s = weight_s = fusion_s = 0.0
        if diagnostic:
            minimum = np.full(shape, np.inf, dtype=np.float64)
            maximum = np.full(shape, -np.inf, dtype=np.float64)
            nonpositive = 0
        for i in indices:
            started = perf_counter()
            power = original([i], arr_list, prof_list, *args, scene_bounds,
                             resampling=resampling)
            align_s += perf_counter() - started
            if power is None:
                continue
            started = perf_counter()
            weight = original([i], weights, weight_profiles, *args,
                              resampling=resampling)
            weight_s += perf_counter() - started
            started = perf_counter()
            valid = np.isfinite(power)
            gaps = valid if weight is None else valid & (~np.isfinite(weight) | (weight <= 0))
            first_valid = valid & (counts == 0)
            first[first_valid] = power[first_valid]
            counts += valid
            missing_weight |= gaps
            if diagnostic:
                gap_candidates += int(gaps.sum())
            if weight is not None:
                weighted = valid & ~gaps
                values = power[weighted].astype(np.float64)
                looks = weight[weighted].astype(np.float64)
                numerator[weighted] += values * looks
                denominator[weighted] += looks
            fusion_s += perf_counter() - started
            if diagnostic:
                minimum[valid] = np.minimum(minimum[valid], power[valid])
                maximum[valid] = np.maximum(maximum[valid], power[valid])
                nonpositive += int((power[valid] <= 0).sum())
        started = perf_counter()
        supported, single, overlap = counts > 0, counts == 1, counts >= 2
        fused, fallback = overlap & ~missing_weight, overlap & missing_weight
        # A missing weight matters only after all candidates establish overlap.
        result = first
        result[fused] = (numerator[fused] / denominator[fused]).astype(np.float32)
        fusion_s += perf_counter() - started
        with lock:
            metrics['backscatter_align_s'] += align_s
            metrics['weights_align_s'] += weight_s
            metrics['fusion_s'] += fusion_s
        if diagnostic:
            baseline = original(indices, arr_list, prof_list, *args, scene_bounds,
                                resampling=resampling)
            low = (result < minimum) & ~np.isclose(result, minimum, rtol=1e-6, atol=1e-8)
            high = (result > maximum) & ~np.isclose(result, maximum, rtol=1e-6, atol=1e-8)
            range_failures = int((supported & (low | high)).sum())
            single_failures = int((result[single] != baseline[single]).sum()) if single.any() else 0
            fallback_failures = int((result[fallback] != baseline[fallback]).sum()) if fallback.any() else 0
            values = dict(window_calls=1, union_pixels=int(supported.sum()),
                          overlap_pixels=int(overlap.sum()), weight_gaps=gap_candidates,
                          nonpositive_candidates=nonpositive, single_source_pixels=int(single.sum()),
                          weight_gap_pixels=int(missing_weight.sum()),
                          single_source_weight_gaps=int((single & missing_weight).sum()),
                          fallback_pixels=int(fallback.sum()), weighted_overlap_pixels=int(fused.sum()),
                          range_violations=range_failures, single_source_violations=single_failures,
                          fallback_violations=fallback_failures)
            with lock:
                for name, value in values.items():
                    metrics['diagnostics'][name] += value
                metrics['diagnostics']['max_candidates'] = max(
                    metrics['diagnostics']['max_candidates'], int(counts.max()))
                metrics['weight_gap_locations'].extend(
                    {'row': int(row + (y_slice.start or 0)), 'col': int(col + (x_slice.start or 0)),
                     'candidates': int(counts[row, col]),
                     'action': 'single-source-copy' if single[row, col] else 'first-valid-fallback'}
                    for row, col in np.argwhere(missing_weight))
            if range_failures or single_failures or fallback_failures:
                raise AssertionError('Weighted mosaic violated its range, single-source or fallback invariant')
        return result if supported.any() else None

    scene_writer._mosaic_align_scene_window = mosaic
    try:
        yield mosaic
    finally:
        scene_writer._mosaic_align_scene_window = original


def _load_weights(order, assets, metrics):
    import numpy as np
    from rasterio.io import MemoryFile

    arrays, profiles = [], []
    for source in order:
        asset = assets[source]
        payload = Path(asset['path']).read_bytes()
        metrics['weights_read_bytes'] += len(payload)
        if len(payload) != asset['bytes'] or hashlib.sha256(payload).hexdigest() != asset['sha256']:
            raise ValueError(f'Frozen weight identity changed for {source}')
        with MemoryFile(payload) as memory, memory.open() as dataset:
            if dataset.count != 1 or dataset.crs is None:
                raise ValueError(f'Weight must be a georeferenced single-band raster: {source}')
            arrays.append(dataset.read(1).astype(np.float32, copy=False))
            profiles.append(dict(dataset.profile))
    return arrays, profiles
