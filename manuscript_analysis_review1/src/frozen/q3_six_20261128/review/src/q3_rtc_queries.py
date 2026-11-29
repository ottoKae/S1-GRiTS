"""Measure materialized reads from either arm's accepted RTC Zarr cubes."""
import hashlib
import json
import time


def query(store_path, query_kind, selection: dict) -> dict:
    """Run one frozen query twice; the caller supplies a fresh worker process."""
    import numpy as np
    import zarr

    if query_kind not in {'point', 'window', 'full_tile'}:
        raise ValueError(f'Unknown query kind: {query_kind}')
    row, col, ti = selection['row'], selection['col'], selection['time_index']
    y0, y1, x0, x1 = selection['window']
    if any(not isinstance(v, int) for v in (row, col, ti, y0, y1, x0, x1)):
        raise ValueError('Frozen query indices must be integers')
    request = {'row': row, 'col': col, 'window': [y0, y1, x0, x1], 'time_index': ti}
    cube, reads = None, []
    try:
        for read in ('first', 'repeat'):
            started = time.perf_counter()
            if cube is None:
                cube = zarr.open_group(str(store_path), mode='r')
                shape = cube['VV_dB'].shape
                if len(shape) != 3 or shape != cube['VH_dB'].shape or not all(shape):
                    raise ValueError('VV/VH must share nonempty time,y,x dimensions')
                nt, height, width = shape
                if not (0 <= row < height and 0 <= col < width and 0 <= ti < nt and
                        0 <= y0 < y1 <= height and 0 <= x0 < x1 <= width):
                    raise ValueError('Frozen query lies outside the cube; do not relocate it')
                index = {'point': (slice(None), row, col),
                         'window': (slice(None), slice(y0, y1), slice(x0, x1)),
                         'full_tile': (ti, slice(None), slice(None))}[query_kind]
            values = np.stack([np.asarray(cube[band][index]) for band in ('VV_dB', 'VH_dB')])
            coordinates = {name: np.asarray(cube[name][part])
                           for name, part in zip(('time', 'y', 'x'), index)}
            grid = {key: cube.attrs[key] for key in ('crs', 'transform')}
            elapsed = time.perf_counter() - started

            if np.isinf(values).any():
                raise ValueError('Query returned infinite backscatter values')
            finite = np.isfinite(values)
            coordinates_hash = hashlib.sha256(json.dumps(
                {'grid': grid, 'coordinates': {name: _digest(array) for name, array in coordinates.items()}},
                sort_keys=True).encode()).hexdigest()
            reads.append({'read': read, 'wall_s': elapsed, 'includes_store_open': read == 'first',
                          'shape': list(values.shape), 'returned_bytes': int(values.nbytes),
                          'returned_values': int(values.size), 'finite_values': int(finite.sum()),
                          'finite_values_by_band': {band: int(finite[i].sum())
                                                    for i, band in enumerate(('VV_dB', 'VH_dB'))},
                          'values_sha256': _digest(values), 'mask_sha256': _digest(finite),
                          'coordinates_sha256': coordinates_hash})
            # Hashing and validation are outside timing; the next read materializes new arrays.
            del values, coordinates, finite
    finally:
        if cube is not None:
            cube.store.close()
    for key in ('shape', 'values_sha256', 'mask_sha256', 'coordinates_sha256'):
        if reads[0][key] != reads[1][key]:
            raise AssertionError(f'Same-session query changed: {key}')
    return {'passed': True, 'cube_path': str(store_path), 'query_kind': query_kind,
            'selection': request, 'reads': reads,
            'cache_policy': 'OS caches not cleared; same Zarr group for repeat; no retained result arrays, xarray or Dask cache',
            'timing_scope': 'Open store on first read, select and materialize VV/VH and coordinates; imports and checksums excluded'}


def _digest(array):
    import numpy as np

    array = np.asarray(array)
    canonical = np.array(array, dtype=array.dtype.newbyteorder('<'), order='C', copy=True)
    if np.issubdtype(canonical.dtype, np.floating):
        canonical[np.isnan(canonical)] = np.nan
        canonical[canonical == 0] = 0
    digest = hashlib.sha256(json.dumps({'dtype': canonical.dtype.str, 'shape': list(canonical.shape)},
                                       sort_keys=True).encode())
    digest.update(canonical.tobytes())
    return digest.hexdigest()
