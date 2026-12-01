"""Real tiny-RTC end-to-end checks of formal scheduling and timing boundaries."""
import json
from pathlib import Path
import sys

import pandas as pd
import pytest
import zarr
import numpy as np

from test_q3_rtc_cube import inputs, ROOT

sys.path.insert(0, str(ROOT / 'src'))
from q3_rtc_benchmark import run
from q3_rtc_cube import run as build, validate_output


def test_full(inputs, tmp_path):
    batch = tmp_path / 'formal'
    folder = batch / 'inputs'
    folder.mkdir(parents=True)
    frame = pd.read_csv(inputs['rows_path'])
    groups = []
    for platform in ('S1A', 'S1D'):
        rows = frame.copy() if platform == 'S1A' else frame.tail(1).copy()
        rows['platform'] = platform
        path = folder / f'{platform}.csv'
        rows.to_csv(path, index=False)
        groups.append({'group_id': platform, 'platform': platform, 'direction': 'ASCENDING', 'track': 18,
                       'rows_path': path.name, 'assets_path': 'assets.json', 'events': 3 if platform == 'S1A' else 1,
                       'seed_events': 2 if platform == 'S1A' else 0, 'june_events': 1,
                       'query_event_index': 1 if platform == 'S1A' else 0})
    (folder / 'assets.json').write_text(Path(inputs['assets_path']).read_text())
    contract = {'tile': '17MPU', 'grid': inputs['grid'], 'interval_utc': ['2026-01-01', '2026-07-01'],
                'groups': groups, 'query': {'row': 1, 'col': 1, 'window': [0, 4, 0, 4]}}
    (folder / 'contract.json').write_text(json.dumps(contract))
    runtime = {'core_src': inputs['core_src'], 'odc_deps': str(ROOT / 'experiments/s5b/deps'),
               'helper_path': str(ROOT / 'tooling/diagnostics/q3-rtc-cube-20261121'),
               'cpu_limit': 2, 'workers': 1, 'compute_workers': 2, 'formal_timing_eligible': False}
    (batch / 'runtime.json').write_text(json.dumps(runtime))
    accepted = run(batch)
    assert accepted['passed'] and accepted['query_records'] == 72
    assert (accepted['build_runs'], accepted['seed_runs'], accepted['update_runs']) == (6, 2, 6)
    receipts = list((batch / 'output').glob('*/receipt.json'))
    assert len(receipts) == 14 + 36
    original_times = {path: path.stat().st_mtime_ns for path in receipts}
    for path in receipts:
        receipt = json.loads(path.read_text())
        assert receipt['passed']
        if receipt['phase'] != 'query':
            assert 0 < receipt['build_wall_s'] < receipt['process_wall_s']
            assert receipt['result']['output_validation_s'] > 0
            assert receipt['storage']['array_bytes'] > 0
            assert receipt['storage']['zarr_metadata_bytes'] > 0
            assert receipt['storage']['source_index_bytes'] > 0
            if receipt['phase'] == 'update':
                assert receipt['seed_copy_s'] > 0
                assert receipt['result']['groups']['S1D']['events_before'] == 0
                assert receipt['result']['groups']['S1A']['events_before'] == 2
    assert run(batch)['passed']
    assert original_times == {path: path.stat().st_mtime_ns for path in receipts}
    assert len(pd.read_csv(batch / 'output/construction_update_summary.csv')) == 4
    assert len(pd.read_csv(batch / 'output/query_totals.csv')) == 36
    runtime['workers'] = 2
    (batch / 'runtime.json').write_text(json.dumps(runtime))
    with pytest.raises(FileExistsError, match='Partial or changed'):
        run(batch)
    runtime['workers'] = 1
    (batch / 'runtime.json').write_text(json.dumps(runtime))
    first = json.loads((batch / 'output/build_r1_S1_scenes/receipt.json').read_text())
    metadata = Path(first['result']['groups']['S1A']['stores'][0]) / 'zarr.json'
    metadata.unlink()
    with pytest.raises(FileNotFoundError, match='Accepted output was removed'):
        run(batch)


def test_deferred_reads(inputs, tmp_path):
    result = build({**inputs, 'arm': 'S1_scenes'}, tmp_path / 'deferred', defer_output_reads=True)
    assert 'output_validation_s' not in result
    end = result['build_finished_monotonic_s']
    validate_output(inputs, result)
    assert result['build_finished_monotonic_s'] == end
    cube = zarr.open_group(result['stores'][0], mode='r+')
    cube['VV_dB'][0, 0, 0] = np.inf
    cube.store.close()
    with pytest.raises(ValueError, match='Infinite values'):
        validate_output(inputs, result)
