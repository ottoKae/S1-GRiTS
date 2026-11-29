"""Compare native Q3 scene cubes and their ordered source identities."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import zarr


def compare(left: dict, right: dict, prefix=False) -> dict:
    """Check complete cubes, or exact preservation of a seed in an updated cube."""
    if len(left['stores']) != 1 or len(right['stores']) != 1:
        raise ValueError('Compare one satellite/orbit group at a time')
    cubes = [zarr.open_group(result['stores'][0], mode='r') for result in (left, right)]
    a, b = cubes
    checks = []
    tolerance = 0.0 if prefix else 1e-5
    try:
        checks.append({'check': 'input_semantics', 'passed':
                       left['actual_input_semantics'] == right['actual_input_semantics']})
        for field in ('crs', 'transform', 'width', 'height'):
            checks.append({'check': 'grid_' + field,
                           'passed': a.attrs[field] == b.attrs[field]})
        count = a['time'].shape[0]
        for name in ('VV_dB', 'VH_dB', 'time', 'x', 'y', 'spatial_ref'):
            av, bv = a[name], b[name]
            temporal = name in ('VV_dB', 'VH_dB', 'time')
            shape_ok = (av.shape[1:] == bv.shape[1:] and av.shape[0] <= bv.shape[0]
                        if prefix and temporal else av.shape == bv.shape)
            checks.append({'check': name + '_shape', 'passed': shape_ok})
            metadata = [array.metadata.to_dict() for array in (av, bv)]
            for item in metadata:
                item.pop('shape')
            checks.append({'check': name + '_encoding', 'passed':
                           json.dumps(metadata[0], sort_keys=True) ==
                           json.dumps(metadata[1], sort_keys=True)})
            if not shape_ok:
                continue
            if name not in ('VV_dB', 'VH_dB'):
                values = [np.asarray(array[:count] if temporal else array[...])
                          for array in (av, bv)]
                checks.append({'check': name, 'passed': bool(np.array_equal(*values, equal_nan=True))})
                continue
            mask_equal, value_equal, maximum, blocks, finite_count = True, True, 0.0, 0, 0
            for ti in range(count):
                for row in range(0, av.shape[1], av.chunks[1]):
                    for col in range(0, av.shape[2], av.chunks[2]):
                        selection = (ti, slice(row, row + av.chunks[1]),
                                     slice(col, col + av.chunks[2]))
                        result = _values(av[selection], bv[selection], tolerance)
                        mask_equal &= result['mask_equal']
                        value_equal &= result['values_equal']
                        maximum = max(maximum, result['max_abs_difference_db'])
                        finite_count += result['finite_values_left']
                        blocks += 1
            checks.append({'check': name, 'passed': mask_equal and value_equal,
                           'mask_equal': mask_equal, 'values_equal': value_equal,
                           'max_abs_difference_db': maximum, 'blocks': blocks,
                           'finite_values_left': finite_count})

        identities = []
        fields = ['time_utc', 'tile', 'platform', 'direction', 'track',
                  'acquisition_id', 'pass_id', 'source_products']
        for label, cube, result in zip(('left', 'right'), cubes, (left, right)):
            index = pd.read_parquet(result['source_index'])
            checks.append({'check': label + '_index_time', 'passed': bool(np.array_equal(
                pd.to_datetime(index.time_utc, utc=True).dt.tz_localize(None).to_numpy(), cube['time'][:]))})
            records = index[fields].sort_values('time_utc', kind='stable').to_dict('records')
            for record in records:
                # Source order decides first-valid mosaicking and must not be sorted here.
                record['source_products'] = list(record['source_products'])
            identities.append(records)
        checks.append({'check': 'source_identity', 'passed':
                       identities[0] == (identities[1][:len(identities[0])] if prefix else identities[1])})

        if not prefix and all(check['passed'] for check in checks):
            _, height, width = a['VV_dB'].shape
            row, col = height // 2, width // 2
            ys, xs = max(0, row - 128), max(0, col - 128)
            selections = {
                'point': (slice(None), row, col),
                'window': (slice(None), slice(ys, min(ys + 256, height)),
                           slice(xs, min(xs + 256, width))),
                'single_period_full_tile': (count // 2, slice(None), slice(None)),
            }
            for query, selection in selections.items():
                for band in ('VV_dB', 'VH_dB'):
                    checks.append({'check': query + '_' + band,
                                   **_values(a[band][selection], b[band][selection], tolerance)})
    finally:
        for cube in cubes:
            cube.store.close()
    return {'passed': all(check['passed'] for check in checks), 'prefix': bool(prefix),
            'db_tolerance': tolerance, 'checks': checks,
            'query_scope': 'Materialized centre point, centred 256 window, middle full layer; no timing.'
                           if not prefix else 'Existing layers and ordered source identities only.'}


def _values(left, right, tolerance):
    left, right = np.asarray(left), np.asarray(right)
    lm, rm = np.isfinite(left), np.isfinite(right)
    mask_equal = bool(np.array_equal(lm, rm))
    common = lm & rm
    maximum = float(np.max(np.abs(left[common].astype('float64') - right[common]))) if common.any() else 0.0
    values_equal = (bool(np.array_equal(left, right, equal_nan=True)) if tolerance == 0
                    else maximum <= tolerance)
    return {'passed': mask_equal and values_equal, 'mask_equal': mask_equal,
            'values_equal': values_equal, 'max_abs_difference_db': maximum,
            'finite_values_left': int(lm.sum())}
