"""Six-arm extension using the existing Q3 worker, query, and acceptance machinery."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--preflight-only', action='store_true')
    args = parser.parse_args()
    root = args.root.resolve()
    import xml.etree.ElementTree as ET
    suites = list(ET.parse(root/'formal02.xml').iter('testsuite'))
    assert sum(int(s.attrib.get('tests',0)) for s in suites) == 5
    assert all(int(s.attrib.get(k,0))==0 for s in suites for k in ('failures','errors','skipped'))
    fast_suites = list(ET.parse(root/'fast03.xml').iter('testsuite'))
    assert sum(int(s.attrib.get('tests',0)) for s in fast_suites) == 8
    assert all(int(s.attrib.get(k,0))==0 for s in fast_suites for k in ('failures','errors','skipped'))
    sys.path.insert(0, str(root / 'review/src'))
    from q3_rtc_benchmark import launch, task, digest, write_csv
    contract = read(root / 'inputs/contract.json')
    for name, expected in contract['file_sha256'].items():
        assert sha(root / 'inputs' / name) == expected, name
    assets = json.loads((root / 'inputs/all_assets.json').read_text())
    audit_path = root / 'source_audit.json'
    if not audit_path.exists():
        audit = {'started_utc': utc(), 'assets': {}, 'passed': False}
        for asset in assets:
            path = Path(asset.get('native_path') or asset.get('cache_path') or asset.get('path'))
            stat = path.stat()
            actual = sha(path)
            assert (stat.st_size, actual) == (asset['bytes'], asset['sha256']), str(path)
            audit['assets'][str(path.resolve())] = {'bytes': stat.st_size, 'mtime_ns': stat.st_mtime_ns, 'sha256': actual}
        audit.update(passed=True, finished_utc=utc())
        write(audit_path, audit)
    assert read(audit_path)['passed']
    if args.preflight_only:
        return
    while not read(root / 'pilot_status.json')['passed']:
        probe = subprocess.run(['systemctl', '--user', 'is-active', 'q3-cube-six-pilot-20261128'], capture_output=True)
        if probe.returncode:
            raise RuntimeError('Pilot has ended without acceptance; formal run not started')
        write(root / 'formal_status.json', {'stage': 'waiting_for_pilot', 'utc': utc()})
        time.sleep(30)
    import psutil
    assert psutil.virtual_memory().available >= 40*1024**3
    assert shutil.disk_usage(root).free >= 20*1024**3
    runtime = {'core_src': str((root / 'src').resolve()), 'odc_deps': str(root / 'python_env/lib/python3.12/site-packages'),
               'helper_path': '/srv/s1grits/analysis_runs/q3_17mpu_2026h1_20261120/rtc_cube/formal_20261121a/review/tooling/diagnostics/q3-rtc-cube-20261121',
               'workers': 8, 'compute_workers': 8, 'cpu_limit': 8, 'cpu_affinity': list(range(16,24)), 'memory_limit_gib': 32,
               'formal_timing_eligible': True}
    sys.path.insert(0, runtime['helper_path'])
    from compare_native_fast import compare
    arms = ['S1_scenes', 'ODC_scenes', 'STACKSTAC_scenes', 'XCUBE_scenes', 'ODCCORE_scenes', 'GDALCUBES_scenes']
    orders = [arms, arms[::-1], arms[2:]+arms[:2]]
    fingerprint = digest({'contract': sha(root / 'inputs/contract.json'), 'runtime': runtime,
        'sources': {p.name: sha(p) for p in (root / 'review/src').glob('*') if p.is_file()},
        'runner': sha(root/'formal.py'), 'orders': orders, 'environment': sha(root / 'python_freeze.txt')})
    assert read(root/'formal_contract.json')['fingerprint'] == fingerprint
    write(root / 'controller_revision.json', {'utc':utc(), 'measurement_fingerprint':fingerprint,
        'controller_sha256':sha(Path(__file__)), 'comparison_sha256':sha(Path(__file__).with_name('compare_native_fast.py')),
        'changes':['Reuse accepted seeds outside timing', 'Read full-width strips for the same full-array comparisons'],
        'preserved':['Timed worker code', 'Inputs', 'CPU/memory limits', 'Timing boundary', 'Three build/update repetitions']})
    write(root / 'formal_resource_resume.json', {'utc':utc(), 'available_memory_bytes':psutil.virtual_memory().available,
        'free_output_bytes':shutil.disk_usage(root).free, 'cpu_percent':psutil.cpu_percent(interval=1),
        'concurrent_job':'Henan uses /mnt/hdd16 for output/cache/spill; Q3 input /mnt/hddb and output NVMe',
        'disk_counters': {name: value._asdict() for name,value in psutil.disk_io_counters(perdisk=True).items()}})
    (root / 'output').mkdir(exist_ok=True)
    results, queries, retained = [], [], {}
    reference = None
    completed = []
    checkpoint_path = root/'formal_checkpoint.json'
    if checkpoint_path.exists():
        checkpoint = read(checkpoint_path)
        assert checkpoint['fingerprint'] == fingerprint
        results, queries = checkpoint['results'], checkpoint['queries']
        retained, reference, completed = checkpoint['retained'], checkpoint['reference'], checkpoint['completed']
    for repeat, order in enumerate(orders, 1):
        for arm in order:
            if [repeat,arm] in completed:
                continue
            write(root / 'formal_status.json', {'stage': 'running', 'repeat': repeat, 'arm': arm, 'utc': utc(), 'completed_arms': len(completed)})
            built = execute(root, runtime, contract, arm, repeat, 'build', fingerprint, task, launch)
            if reference is None:
                assert arm == 'S1_scenes'
                reference = built
            checks = []
            for group in contract['groups']:
                key = group['group_id']
                check = compare(reference['result']['groups'][key], built['result']['groups'][key])
                assert_exact(check)
                checks.append({'scope': 'cross_arm', 'group': key, **check})
            for group in contract['groups']:
                key = group['group_id']
                for kind in ('point', 'window', 'full_tile'):
                    config = {'phase': 'query', 'arm': arm, 'repeat': repeat, 'group_id': key,
                        'runtime': runtime, 'cube_path': built['result']['groups'][key]['stores'][0],
                        'query_kind': kind, 'selection': {**contract['query'], 'time_index': group['query_event_index']}}
                    receipt = launch(root, f'query_r{repeat}_{arm}_{key}_{kind}', config, fingerprint)
                    queries.extend({**record, 'arm': arm, 'repeat': repeat, 'group_id': key, 'query_kind': kind}
                                   for record in receipt['result']['reads'])
            seed = reusable_seed(root, arm, fingerprint)
            if seed is None:
                seed = execute(root, runtime, contract, arm, repeat, 'seed', fingerprint, task, launch)
            updated = execute(root, runtime, contract, arm, repeat, 'update', fingerprint, task, launch, seed)
            for group in contract['groups']:
                key = group['group_id']
                check = compare(built['result']['groups'][key], updated['result']['groups'][key])
                assert_exact(check)
                checks.append({'scope': 'updated_vs_rebuild', 'group': key, **check})
                if key in seed['result']['groups']:
                    check = compare(seed['result']['groups'][key], updated['result']['groups'][key], prefix=True)
                    assert_exact(check)
                    checks.append({'scope': 'old_layers_preserved', 'group': key, **check})
            write(root / 'output' / f'acceptance_r{repeat}_{arm}.json', {'passed': True, 'checks': checks})
            for receipt in (built, seed, updated):
                if any((row['arm'],row['repeat'],row['phase']) == (arm,receipt['repeat'],receipt['phase']) for row in results):
                    continue
                results.append({'arm': arm, 'repeat': receipt['repeat'], 'phase': receipt['phase'], 'wall_s': receipt['build_wall_s'],
                    'peak_rss_bytes': receipt['peak_build_process_tree_rss_bytes'],
                    'peak_disk_bytes': receipt['sampled_disk_peak_bytes'], **receipt['storage'],
                    'time_saved_percent': (100*(1-receipt['build_wall_s']/built['build_wall_s']) if receipt['phase']=='update' else None)})
            write_csv(root / 'construction_update.csv', results)
            write_csv(root / 'queries.csv', queries)
            if repeat == 3:
                retire_products(root, seed)
            for previous in retained.get(arm, []):
                if previous['signature'] != reference['signature']:
                    retire_products(root, previous)
            retained[arm] = [built, updated]
            completed.append([repeat,arm])
            write(checkpoint_path, {'fingerprint':fingerprint, 'results':results, 'queries':queries,
                  'retained':retained, 'reference':reference, 'completed':completed})
    summaries = []
    for arm in arms:
        for phase in ('build', 'seed', 'update'):
            selected = [r for r in results if r['arm']==arm and r['phase']==phase]
            values = [r['wall_s'] for r in selected]
            assert values and (phase == 'seed' or len(values) == 3)
            summaries.append({'arm': arm, 'phase': phase, 'repetitions': len(values), 'median_wall_s': median(values),
                              'min_wall_s': min(values), 'max_wall_s': max(values),
                              'max_rss_bytes': max(r['peak_rss_bytes'] for r in selected)})
    write_csv(root / 'summary.csv', summaries)
    write(root / 'formal_status.json', {'stage': 'complete', 'passed': True, 'utc': utc(),
        'arms': len(arms), 'build_runs':18, 'seed_runs':sum(row['phase']=='seed' for row in results), 'update_runs':18, 'query_records':len(queries)})


def reusable_seed(root, arm, fingerprint):
    from q3_rtc_benchmark import digest
    for path in sorted((root/'output').glob(f'seed_r*_{arm}/receipt.json')):
        receipt = read(path)
        if not receipt['passed']:
            continue
        if not all(Path(group['source_index']).is_file() and Path(group['stores'][0]).is_dir()
                   for group in receipt['result']['groups'].values()):
            continue
        assert receipt['signature'] == digest({'config':read(path.with_name('config.json')), 'fingerprint':fingerprint})
        return receipt
    return None


def execute(root, runtime, contract, arm, repeat, phase, fingerprint, task, launch, seed=None):
    config = task(root, runtime, contract, arm, phase, repeat)
    name = f'{phase}_r{repeat}_{arm}'
    for key, settings in config['groups'].items():
        settings.update(source_audit_path=str(root/'source_audit.json'), rscript=str(root/'r_env/bin/Rscript'),
                        gdalcubes_work_root=str(root/'output'/name/'intermediate'/key))
    if seed:
        config['seeds'] = {key:value['output_root'] for key,value in seed['result']['groups'].items()}
    return launch(root, name, config, fingerprint)


def assert_exact(check):
    assert check['passed'], check
    assert all(c.get('max_abs_difference_db', 0)==0 for c in check['checks']), check


def retire_products(root, receipt):
    assert receipt['passed']
    output_root = (root/'output').resolve()
    retired = []
    for group in receipt['result']['groups'].values():
        path = Path(group['output_root']).resolve()
        assert path.is_relative_to(output_root) and path.name=='product' and path.parent.parent.name=='groups'
        assert Path(group['source_index']).is_file()
        shutil.rmtree(path)
        assert not path.exists()
        retired.append(str(path))
    write(root/'output'/f"retired_{receipt['phase']}_r{receipt['repeat']}_{receipt['arm']}.json",
          {'utc':utc(), 'reason':'Full-array acceptance saved; redundant generated copy', 'paths':retired})


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8*1024**2), b''):
            digest.update(block)
    return digest.hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, default=str))


if __name__ == '__main__':
    main()
