"""Run the frozen common-RTC cube construction, query and update benchmark."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import time


def run(root: Path):
    root = root.resolve()
    runtime, contract = read(root / 'runtime.json'), read(root / 'inputs/contract.json')
    if runtime.get('formal_timing_eligible'):
        assert (contract['products'], contract['asset_count'], contract['events'],
                contract['seed_events'], contract['june_events'], len(contract['groups'])) == (905, 1810, 55, 46, 9, 6)
    for name, expected in contract.get('file_sha256', {}).items():
        assert sha(root / 'inputs' / name) == expected, name
    code = {str(path): sha(path) for path in [Path(__file__),
            *(Path(__file__).parent / name for name in ('q3_rtc_cube.py', 'q3_rtc_queries.py', 'q4_rtc.py')),
            Path(runtime['helper_path']) / 'compare_native.py']}
    code.update({str(path): sha(path) for path in Path(runtime['core_src']).rglob('*.py')})
    fingerprint = digest({'code': code, 'runtime': runtime, 'contract': sha(root / 'inputs/contract.json')})
    output = root / 'output'
    output.mkdir(exist_ok=True)
    sys.path.insert(0, runtime['helper_path'])
    from compare_native import compare
    results, comparisons, queries = {}, [], []
    arms = ('S1_scenes', 'ODC_scenes')
    order = (arms, arms[::-1], arms)
    for repeat, sequence in enumerate(order, 1):
        for arm in sequence:
            results[('build', repeat, arm)] = launch(root, f'build_r{repeat}_{arm}',
                task(root, runtime, contract, arm, 'build', repeat), fingerprint)
        for group in contract['groups']:
            comparisons.append(checked_compare(output, f'build_r{repeat}_{group["group_id"]}',
                results[('build', repeat, arms[0])]['result']['groups'][group['group_id']],
                results[('build', repeat, arms[1])]['result']['groups'][group['group_id']], compare, fingerprint))
        for arm in sequence:
            for group in contract['groups']:
                built = results[('build', repeat, arm)]['result']['groups'][group['group_id']]
                for kind in ('point', 'window', 'full_tile'):
                    query_task = {'phase': 'query', 'arm': arm, 'repeat': repeat, 'group_id': group['group_id'],
                        'runtime': runtime, 'cube_path': built['stores'][0], 'query_kind': kind,
                        'selection': {**contract['query'], 'time_index': group['query_event_index']}}
                    receipt = launch(root, f'query_r{repeat}_{arm}_{group["group_id"]}_{kind}', query_task, fingerprint)
                    queries.extend({**record, 'arm': arm, 'repeat': repeat, 'group_id': group['group_id'],
                                    'query_kind': kind, 'returned_mib_per_s': record['returned_bytes']/1024**2/record['wall_s']}
                                   for record in receipt['result']['reads'])
        for group in contract['groups']:
            for kind in ('point', 'window', 'full_tile'):
                pair = [[q for q in queries if q['repeat'] == repeat and q['group_id'] == group['group_id']
                         and q['query_kind'] == kind and q['arm'] == arm] for arm in arms]
                for left, right in zip(*pair):
                    for field in ('shape', 'mask_sha256', 'coordinates_sha256', 'finite_values'):
                        assert left[field] == right[field], (group['group_id'], kind, field)
        write_csv(output / 'queries.csv', queries)

    for arm in arms:
        results[('seed', 0, arm)] = launch(root, f'seed_{arm}',
            task(root, runtime, contract, arm, 'seed', 0), fingerprint)
    for repeat, sequence in enumerate(order, 1):
        for arm in sequence:
            seed = results[('seed', 0, arm)]['result']['groups']
            update_task = task(root, runtime, contract, arm, 'update', repeat)
            update_task['seeds'] = {key: value['output_root'] for key, value in seed.items()}
            updated = launch(root, f'update_r{repeat}_{arm}', update_task, fingerprint)
            results[('update', repeat, arm)] = updated
            for group in contract['groups']:
                key = group['group_id']
                comparisons.append(checked_compare(output, f'update_r{repeat}_{arm}_{key}',
                    updated['result']['groups'][key], results[('build', repeat, arm)]['result']['groups'][key], compare, fingerprint))
                if key in seed:
                    comparisons.append(checked_compare(output, f'prefix_r{repeat}_{arm}_{key}',
                        seed[key], updated['result']['groups'][key], compare, fingerprint, prefix=True))
        for group in contract['groups']:
            key = group['group_id']
            comparisons.append(checked_compare(output, f'update_cross_r{repeat}_{key}',
                results[('update', repeat, arms[0])]['result']['groups'][key],
                results[('update', repeat, arms[1])]['result']['groups'][key], compare, fingerprint))

    expected_queries = 2 * 3 * len(contract['groups']) * 3 * 2
    assert len(queries) == expected_queries
    rows = []
    for (phase, repeat, arm), receipt in results.items():
        row = {'phase': phase, 'repeat': repeat, 'arm': arm, 'wall_s': receipt['build_wall_s'],
               'peak_rss_bytes': receipt['peak_build_process_tree_rss_bytes'],
               'sampled_disk_peak_bytes': receipt['sampled_disk_peak_bytes'],
               'sampled_nonproduct_peak_bytes': receipt['sampled_nonproduct_peak_bytes'],
               'seed_copy_s': receipt['seed_copy_s'], **receipt['storage']}
        if phase == 'update':
            rebuild = results[('build', repeat, arm)]['build_wall_s']
            row.update(rebuild_s=rebuild, update_over_rebuild=row['wall_s']/rebuild,
                       time_saved_s=rebuild-row['wall_s'])
        rows.append(row)
    write_csv(output / 'construction_update.csv', rows)
    summary = []
    for phase in ('build', 'update'):
        for arm in arms:
            subset = [row for row in rows if row['phase'] == phase and row['arm'] == arm]
            values = [row['wall_s'] for row in subset]
            summary.append({'phase': phase, 'arm': arm, 'repetitions': len(values),
                'median_wall_s': median(values), 'min_wall_s': min(values), 'max_wall_s': max(values),
                'max_peak_rss_bytes': max(row['peak_rss_bytes'] for row in subset)})
    write_csv(output / 'construction_update_summary.csv', summary)
    query_totals = []
    for repeat in range(1, 4):
        for arm in arms:
            for kind in ('point', 'window', 'full_tile'):
                for read_kind in ('first', 'repeat'):
                    subset = [q for q in queries if (q['repeat'], q['arm'], q['query_kind'], q['read']) ==
                              (repeat, arm, kind, read_kind)]
                    elapsed = sum(q['wall_s'] for q in subset)
                    size = sum(q['returned_bytes'] for q in subset)
                    query_totals.append({'repeat': repeat, 'arm': arm, 'query_kind': kind, 'read': read_kind,
                        'groups': len(subset), 'wall_s': elapsed, 'returned_bytes': size,
                        'returned_mib_per_s': size/1024**2/elapsed})
    write_csv(output / 'query_totals.csv', query_totals)
    write(output / 'acceptance.json', {'passed': True, 'finished_utc': utc(), 'fingerprint': fingerprint,
        'formal_timing_eligible': runtime.get('formal_timing_eligible', False),
        'build_runs': 6, 'seed_runs': 2, 'update_runs': 6, 'query_records': len(queries),
        'group_comparisons': len(comparisons), 'comparison_checks': sum(len(c['checks']) for c in comparisons),
        'scope': 'common RTC construction, materialized queries and incremental update; no downloads',
        'timing': 'Popen-before monotonic clock to final index write; seed copying and all output validation excluded'})
    return read(output / 'acceptance.json')


def task(root, runtime, contract, arm, phase, repeat):
    configs = {}
    for group in contract['groups']:
        if phase == 'seed' and not group['seed_events']:
            continue
        configs[group['group_id']] = {'arm': arm, 'operation': 'update' if phase == 'update' else 'build',
            'input_state': 'source_ready', 'tile': contract['tile'], 'grid': contract['grid'],
            'platform': group['platform'], 'direction': group['direction'], 'track': group['track'],
            'rows_path': str(root / 'inputs' / group['rows_path']),
            'assets_path': str(root / 'inputs' / group['assets_path']), 'core_src': runtime['core_src'],
            'start': '2026-06-01' if phase == 'update' else contract['interval_utc'][0],
            'end': '2026-06-01' if phase == 'seed' else contract['interval_utc'][1],
            'workers': runtime.get('workers', 8), 'compute_workers': runtime.get('compute_workers', 8),
            'expected_events': group['seed_events'] if phase == 'seed' else group['events'],
            'expected_added': group['june_events'] if phase == 'update' else (group['seed_events'] if phase == 'seed' else group['events'])}
    return {'phase': phase, 'arm': arm, 'repeat': repeat, 'runtime': runtime, 'groups': configs}


def launch(root, name, config, fingerprint):
    import psutil

    output = root / 'output' / name
    signature = digest({'config': config, 'fingerprint': fingerprint})
    if output.exists():
        receipt_path = output / 'receipt.json'
        if receipt_path.exists():
            receipt = read(receipt_path)
            if receipt['passed'] and receipt['signature'] == signature:
                groups = receipt['result'].get('groups', {}).values()
                expected = [Path(group['source_index']) for group in groups]
                expected.extend(Path(group['stores'][0]) / 'zarr.json'
                                for group in receipt['result'].get('groups', {}).values())
                if config['phase'] == 'query':
                    expected.append(Path(config['cube_path']) / 'zarr.json')
                for path in expected:
                    if not path.is_file():
                        raise FileNotFoundError(f'Accepted output was removed: {path}')
                return receipt
        raise FileExistsError(f'Partial or changed task is preserved; use a new batch: {output}')
    output.mkdir()
    copy_start = time.perf_counter()
    for group, seed in config.get('seeds', {}).items():
        shutil.copytree(seed, output / 'groups' / group / 'product')
    copy_s = time.perf_counter()-copy_start if config.get('seeds') else 0.
    write(output / 'config.json', config)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    for variable in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'GDAL_NUM_THREADS'):
        env[variable] = '1'
    samples, disk_peak, nonproduct_peak, next_disk = [], 0, 0, 0.
    start_utc, started = utc(), time.perf_counter()
    with (output / 'worker.log').open('w', encoding='utf-8') as log:
        process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--worker', str(output / 'config.json')],
                                   stdout=log, stderr=subprocess.STDOUT, env=env)
        watched = psutil.Process(process.pid)
        while process.poll() is None:
            now = time.perf_counter()
            try:
                members = [watched, *watched.children(recursive=True)]
                samples.append((now, sum(p.memory_info().rss for p in members)))
            except psutil.NoSuchProcess:
                pass
            if now >= next_disk:
                sizes = disk_size(output)
                disk_peak, nonproduct_peak = max(disk_peak, sizes['total']), max(nonproduct_peak, sizes['nonproduct'])
                next_disk = now + 2.
            time.sleep(.05)
        code = process.wait()
    finished = time.perf_counter()
    result = read(output / 'worker_result.json') if (output / 'worker_result.json').exists() else {}
    passed = code == 0 and result.get('passed') is True
    cutoff = result.get('build_finished_monotonic_s', finished)
    sizes = disk_size(output)
    storage = {'array_bytes': 0, 'zarr_metadata_bytes': 0, 'source_index_bytes': 0, 'other_product_bytes': 0}
    for group in result.get('groups', {}).values():
        for path in Path(group['output_root']).rglob('*'):
            if path.is_file():
                category = ('zarr_metadata_bytes' if path.name == 'zarr.json' else
                            'source_index_bytes' if path.suffix == '.parquet' else
                            'array_bytes' if any(p.endswith('.zarr') for p in path.parts) else 'other_product_bytes')
                storage[category] += path.stat().st_size
    receipt = {'passed': passed, 'signature': signature, 'phase': config['phase'], 'arm': config['arm'],
        'repeat': config['repeat'], 'started_utc': start_utc, 'finished_utc': utc(), 'exit_code': code,
        'process_wall_s': finished-started, 'seed_copy_s': copy_s,
        'build_started_monotonic_s': started, 'build_finished_monotonic_s': cutoff,
        'build_wall_s': cutoff-started if config['phase'] != 'query' and passed else None,
        'peak_build_process_tree_rss_bytes': max((rss for t, rss in samples if t <= cutoff), default=0),
        'peak_process_tree_rss_bytes': max((rss for _, rss in samples), default=0),
        'sampled_disk_peak_bytes': max(disk_peak, sizes['total']),
        'sampled_nonproduct_peak_bytes': max(nonproduct_peak, sizes['nonproduct']),
        'rss_sampling_interval_s': .05, 'disk_sampling_interval_s': 2,
        'disk_scope': 'workspace logical bytes and nonproduct files including config/logs; excludes transient files inside Zarr from the nonproduct metric',
        'storage': storage, 'result': result}
    write(output / 'receipt.json', receipt)
    print(json.dumps({'task': output.name, 'passed': passed, 'build_s': receipt['build_wall_s']}), flush=True)
    if not passed:
        raise RuntimeError(f'Worker failed; preserved log: {output}/worker.log')
    return receipt


def worker(path):
    import psutil

    config = read(path)
    runtime = config['runtime']
    process = psutil.Process()
    available = process.cpu_affinity()
    process.cpu_affinity(runtime.get('cpu_affinity', available[:runtime.get('cpu_limit', 8)]))
    if config['phase'] == 'query':
        from q3_rtc_queries import query
        result = query(config['cube_path'], config['query_kind'], config['selection'])
    else:
        if config['arm'] == 'ODC_scenes':
            sys.path.insert(0, runtime['odc_deps'])
        from q3_rtc_cube import run, validate_output
        groups = {}
        for key, original in config['groups'].items():
            settings = dict(original)
            target = path.parent / 'groups' / key
            if settings['operation'] == 'update':
                settings['existing_output_root'] = str(target / 'product')
            groups[key] = run(settings, target, defer_output_reads=True)
            assert groups[key]['events_total'] == settings['expected_events'], key
            assert groups[key]['events_added'] == settings['expected_added'], key
        cutoff = max(group['build_finished_monotonic_s'] for group in groups.values())
        validation_start = time.perf_counter()
        for key, built in groups.items():
            validate_output(config['groups'][key], built)
            write(path.parent / 'groups' / key / 'result.json', built)
        result = {'passed': True, 'groups': groups, 'build_finished_monotonic_s': cutoff,
                  'output_validation_s': time.perf_counter()-validation_start}
    write(path.parent / 'worker_result.json', result)


def checked_compare(output, name, left, right, compare, fingerprint, prefix=False):
    path = output / 'comparisons' / (name + '.json')
    signature = digest({'left': left, 'right': right, 'prefix': prefix, 'code': fingerprint})
    if path.exists():
        saved = read(path)
        if saved['passed'] and saved['signature'] == signature:
            return saved
        raise FileExistsError(f'Comparison changed or failed: {path}')
    started = time.perf_counter()
    result = compare(left, right, prefix=prefix)
    result.update(signature=signature, wall_s=time.perf_counter()-started)
    path.parent.mkdir(exist_ok=True)
    write(path, result)
    assert result['passed'], str(path)
    return result


def disk_size(root):
    total = nonproduct = 0
    for directory, _, files in os.walk(root):
        product = 'product' in Path(directory).relative_to(root).parts
        for name in files:
            try:
                size = (Path(directory) / name).stat().st_size
            except FileNotFoundError:
                continue  # Zarr atomically replaces chunk files while the worker writes.
            total += size
            if not product:
                nonproduct += size
    return {'total': total, 'nonproduct': nonproduct}


def write_csv(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in row.items()} for row in rows)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    path.write_text(json.dumps(value, indent=2), encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--worker', type=Path)
    args = parser.parse_args()
    if args.worker:
        worker(args.worker)
    else:
        print(json.dumps(run(args.root)))
