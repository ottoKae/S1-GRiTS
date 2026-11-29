"""Serial real-RTC pilot, with persistent per-arm receipts and full-array checks."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--worker', type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    sys.path.insert(0, str(root / 'review/src'))
    if args.worker:
        import psutil
        process = psutil.Process()
        process.cpu_affinity(process.cpu_affinity()[:8])
        from q3_rtc_cube import run
        config = json.loads(args.worker.read_text())
        result = run(config, args.worker.parent)
        write(args.worker.parent / 'result.json', result)
        return
    import pandas as pd
    import psutil
    import xml.etree.ElementTree as ET
    test = ET.parse(root / 'four03.xml')
    suites = list(test.iter('testsuite'))
    assert sum(int(s.attrib.get('tests', 0)) for s in suites) == 4
    assert all(int(s.attrib.get(key, 0)) == 0 for s in suites for key in ('failures', 'errors', 'skipped'))
    helper = Path('/srv/s1grits/analysis_runs/q3_17mpu_2026h1_20261120/rtc_cube/formal_20261121a/review/tooling/diagnostics/q3-rtc-cube-20261121')
    sys.path.insert(0, str(helper))
    from compare_native import compare
    contract = json.loads((root / 'inputs/contract.json').read_text())
    group = contract['groups'][0]
    rows = pd.read_csv(root / 'inputs' / group['rows_path'])
    rows['acq_dt'] = pd.to_datetime(rows.acq_dt, utc=True)
    first = rows.acq_dt.min()
    events = rows[rows.acq_dt < first+pd.Timedelta(hours=12)].acquisition_id.unique()
    assert len(events) == 1
    arms = ['S1_scenes', 'ODC_scenes', 'STACKSTAC_scenes', 'XCUBE_scenes', 'ODCCORE_scenes', 'GDALCUBES_scenes']
    status = {'started_utc': utc(), 'formal_timing': False, 'receipts': [], 'passed': False,
              'source_event': str(events[0]), 'note': 'Real input pilot; concurrent production may affect resource timings.'}
    write(root / 'pilot_status.json', status)
    code = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (root / 'review/src').glob('q3*') if p.is_file()}
    write(root / 'pilot_code_hashes.json', code)
    for scale in ('window', 'tile'):
        grid = dict(contract['grid'])
        if scale == 'window':
            grid.update(width=256, height=256,
                transform=[30, 0, grid['transform'][2]+1702*30, 0, -30, grid['transform'][5]-1702*30])
        reference = None
        for arm in arms:
            folder = root / 'pilot' / scale / arm
            folder.mkdir(parents=True, exist_ok=False)
            config = {'arm': arm, 'operation': 'build', 'input_state': 'source_ready',
                'tile': contract['tile'], 'grid': grid, 'platform': group['platform'],
                'direction': group['direction'], 'track': group['track'],
                'rows_path': str(root / 'inputs' / group['rows_path']),
                'assets_path': str(root / 'inputs' / group['assets_path']),
                'core_src': str((root / 'src').resolve()), 'start': first.isoformat(),
                'end': (first+pd.Timedelta(hours=12)).isoformat(), 'workers': 8, 'compute_workers': 8,
                'rscript': str(root / 'r_env/bin/Rscript'), 'gdalcubes_work_root': str(folder / 'intermediate')}
            write(folder / 'config.json', config)
            status.update(stage=scale, arm=arm, updated_utc=utc())
            write(root / 'pilot_status.json', status)
            started = time.perf_counter()
            with (folder / 'worker.log').open('w') as log:
                proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--root', str(root),
                                         '--worker', str(folder / 'config.json')], stdout=log, stderr=subprocess.STDOUT)
                peak = 0
                while proc.poll() is None:
                    try:
                        parent = psutil.Process(proc.pid)
                        processes = [parent, *parent.children(recursive=True)]
                        peak = max(peak, sum(p.memory_info().rss for p in processes if p.is_running()))
                    except psutil.NoSuchProcess:
                        pass
                    time.sleep(.1)
            receipt = {'scale': scale, 'arm': arm, 'exit_code': proc.returncode,
                       'wall_s': time.perf_counter()-started, 'peak_process_tree_rss_bytes': peak,
                       'formal_timing': False, 'finished_utc': utc()}
            if proc.returncode == 0:
                result = json.loads((folder / 'result.json').read_text())
                assert result['events_total'] == 1
                if reference is None:
                    reference = result
                    receipt['passed'] = True
                else:
                    check = compare(reference, result)
                    write(folder / 'comparison.json', check)
                    exact = all(c.get('max_abs_difference_db', 0) == 0 for c in check['checks'])
                    receipt.update(passed=check['passed'] and exact, exact_values=exact)
            else:
                receipt['passed'] = False
            write(folder / 'receipt.json', receipt)
            status['receipts'].append(receipt)
            write(root / 'pilot_status.json', status)
            if not receipt['passed']:
                raise RuntimeError(f'Pilot gate failed: {scale}/{arm}; inspect saved log/comparison')
    status.update(passed=True, stage='complete', finished_utc=utc())
    write(root / 'pilot_status.json', status)


def write(path, value):
    path.write_text(json.dumps(value, indent=2, default=str))


def utc():
    return datetime.now(timezone.utc).isoformat()


if __name__ == '__main__':
    main()
