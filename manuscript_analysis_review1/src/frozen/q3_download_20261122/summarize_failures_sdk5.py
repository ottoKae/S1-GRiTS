"""Report recorded formal failures without changing successful-run timing statistics."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


def summarize_failures(summary, registry_path, output):
    accepted = json.loads((summary / 'acceptance.json').read_text())
    registry = json.loads(registry_path.read_text())
    assert accepted['passed'], 'Complete the existing content/coverage audit first'
    with (summary / 'repetitions.csv').open(newline='') as stream:
        repetitions = list(csv.DictReader(stream))
    failures, evidence, identities = [], {}, set()
    for entry in registry['formal_failures']:
        path = Path(entry['receipt'])
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == entry['receipt_sha256'], path
        failed = json.loads(path.read_text())
        identity = (entry['route'], failed['started_utc'])
        assert identity not in identities, 'Failure registered twice'
        identities.add(identity)
        successful = next(r for r in repetitions if r['route'] == entry['route']
                          and int(r['repeat']) == entry['repeat'])
        reference = json.loads(Path(successful['receipt']).read_text())
        assert failed['passed'] is False and reference['passed'] is True
        for key in ('phase', 'manifest_hash', 'runner_sha256', 'max_requests',
                    'max_cpus', 'max_tile_size_mb', 'ee_max_retries', 'versions'):
            assert failed[key] == reference[key], f'Formal protocol differs: {key}'
        assert failed['phase'] == 'formal_monthly_repetition'
        restart_path = Path(entry['restart_snapshot'])
        assert hashlib.sha256(restart_path.read_bytes()).hexdigest() == entry['restart_sha256']
        restart = json.loads(restart_path.read_text())['queue']
        assert restart['active_task'] == f"GEEDIM_{entry['repeat']:02d}"
        waiting = (datetime.fromisoformat(restart['task_started_utc'])
                   - datetime.fromisoformat(failed['finished_utc'])).total_seconds()
        wall = failed['elapsed_seconds']
        precheck = failed['reference_precheck_seconds']
        assert waiting >= 0 and 0 <= precheck <= wall
        failures.append(dict(route=entry['route'], repeat=entry['repeat'],
            started_utc=failed['started_utc'], finished_utc=failed['finished_utc'],
            failed_wall_seconds=wall, reference_precheck_seconds=precheck,
            failed_acquire_seconds=wall-precheck, recovery_wait_seconds=waiting,
            completed_images=len(failed['images']), error_type=failed['error_type'],
            error_message=entry['error_message'], receipt=str(path)))
        evidence[str(path)] = digest
        evidence[str(restart_path)] = entry['restart_sha256']
    routes = []
    for route in accepted['routes']:
        group = [r for r in failures if r['route'] == route['route']]
        count = route['accepted_repetitions']
        routes.append(dict(route=route['route'], accepted_repetitions=count,
            recorded_failed_attempts=len(group), completed_formal_attempts=count+len(group),
            failed_acquire_seconds=sum(r['failed_acquire_seconds'] for r in group),
            failed_wall_seconds=sum(r['failed_wall_seconds'] for r in group),
            recovery_wait_seconds=sum(r['recovery_wait_seconds'] for r in group)))
    for entry in registry['excluded_runs']:
        path = Path(entry['receipt'])
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry['receipt_sha256'], path
        evidence[str(path)] = entry['receipt_sha256']
    evidence[str(registry_path)] = hashlib.sha256(registry_path.read_bytes()).hexdigest()
    evidence[str(summary / 'acceptance.json')] = hashlib.sha256((summary / 'acceptance.json').read_bytes()).hexdigest()
    result = dict(passed=True, checked_utc=datetime.now(timezone.utc).isoformat(),
        scope=registry['scope'], routes=routes, failures=failures,
        excluded_runs=registry['excluded_runs'], evidence_sha256=evidence,
        interpretation='Counts concern whole-month attempts under the accepted frozen protocol. '
        'Internal request retries are not consistently recorded. Recovery waiting includes operator '
        'response and does not measure provider outage duration. Success timings remain unchanged.')
    output.mkdir(parents=True, exist_ok=False)
    for name, rows in [('failed_attempts', failures), ('route_reliability', routes)]:
        if rows:
            with (output / f'{name}.csv').open('w', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    (output / 'reliability.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--summary', required=True, type=Path)
    parser.add_argument('--registry', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = summarize_failures(args.summary, args.registry, args.output)
    print(json.dumps({'passed': result['passed'], 'recorded_failed_attempts': len(result['failures'])}))
