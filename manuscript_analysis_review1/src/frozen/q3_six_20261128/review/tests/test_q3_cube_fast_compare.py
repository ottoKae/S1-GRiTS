"""Compare strip-based acceptance with the original checker on real scene cubes."""
import importlib.util
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import zarr

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('q3_cube_existing_tests', Path(__file__).with_name('test_q3_rtc_cube.py'))
existing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(existing)
inputs = existing.inputs


@pytest.mark.parametrize('case', ['equal', 'value', 'mask_last_chunk', 'source_order',
                                  'coordinate', 'prefix_equal', 'prefix_value'])
def test_fast_compare_preserves_all_checks(inputs, tmp_path, case):
    original_path = Path(os.environ.get('Q3_COMPARE_ORIGINAL',
        ROOT/'tooling/diagnostics/q3-rtc-cube-20261121/compare_native.py'))
    fast_path = Path(os.environ.get('Q3_COMPARE_FAST',
        ROOT/'tooling/diagnostics/q3-cube-comparison-20261128/compare_native_fast.py'))
    comparators = []
    for name, path in [('q3_original_compare', original_path), ('q3_fast_compare', fast_path)]:
        definition = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(definition)
        definition.loader.exec_module(module)
        comparators.append(module.compare)
    config = {**inputs, 'arm': 'S1_scenes'}
    prefix = case.startswith('prefix_')
    left = existing.run({**config, **({'end': '2026-06-01'} if prefix else {})}, tmp_path/'left')
    right = existing.run(config, tmp_path/'right')
    cube = zarr.open_group(right['stores'][0], mode='a')
    try:
        if case in ('value', 'prefix_value'):
            cube['VV_dB'][0, 0, 0] += np.float32(0.125)
        elif case == 'mask_last_chunk':
            cube['VH_dB'][0, -1, -1] = np.float32(0)
        elif case == 'coordinate':
            cube['x'][-1] += 30
    finally:
        cube.store.close()
    if case == 'source_order':
        index = pd.read_parquet(right['source_index'])
        index.at[0, 'source_products'] = list(index.iloc[0].source_products)[::-1]
        index.to_parquet(right['source_index'], index=False)
    original, fast = [compare(left, right, prefix=prefix) for compare in comparators]
    assert original == fast
    assert fast['passed'] == (case in ('equal', 'prefix_equal'))
    if case in ('value', 'prefix_value'):
        values = next(c for c in fast['checks'] if c['check'] == 'VV_dB')
        assert values['max_abs_difference_db'] == 0.125
    if case == 'mask_last_chunk':
        assert not next(c for c in fast['checks'] if c['check'] == 'VH_dB')['mask_equal']
