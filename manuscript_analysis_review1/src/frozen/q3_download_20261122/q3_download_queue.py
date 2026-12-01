"""Wait for named storage users, then execute the frozen download batches in order."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import time

from q4_transfer import file_sha256


def run(config):
    output = Path(config['status_dir'])
    output.mkdir(parents=True, exist_ok=False)
    status_path = output / 'queue_status.json'
    status = {'state': 'checking_blockers', 'formal_measurements_started': False,
              'completed': [], 'active_task': None, 'started_utc': utc()}
    write_status(status_path, status)
    try:
        commands = config['commands']
        if not commands or any(not task['id'] or not isinstance(task['argv'], list) or not task['argv']
                               or any(not isinstance(value, str) or not value for value in task['argv'])
                               for task in commands):
            raise ValueError('Each task requires an ID and a nonempty argv list')
        if len({task['id'] for task in commands}) != len(commands):
            raise ValueError('Task IDs must be unique')
        if not config['source_hashes'] or not config['pilot_receipts']:
            raise ValueError('Frozen source hashes and passed pilot receipts are required')
        required_free = int(config['required_free_bytes'])
        if required_free < 0:
            raise ValueError('required_free_bytes must be nonnegative')
        while True:
            states = {}
            for unit in config['blocker_units']:
                checked = subprocess.run(
                    ['systemctl', '--user', 'show', unit, '-p', 'LoadState', '-p', 'ActiveState',
                     '-p', 'SubState', '-p', 'MainPID'], capture_output=True, text=True)
                states[unit] = dict(line.split('=', 1) for line in checked.stdout.splitlines())
                state = states[unit]
                unloaded = (state.get('LoadState') == 'not-found' and state.get('ActiveState') == 'inactive'
                            and state.get('MainPID') == '0')
                if checked.returncode and not unloaded:
                    checked.check_returncode()
            active = [name for name, state in states.items()
                      if state['ActiveState'] in ('active', 'activating', 'deactivating', 'reloading')
                      or int(state['MainPID']) != 0]
            status.update(services=states, blocked_by=active)
            if not active:
                break
            status['state'] = 'queued_for_shared_storage'
            write_status(status_path, status)
            time.sleep(30)

        status['state'] = 'checking_frozen_inputs'
        write_status(status_path, status)
        for source, expected in config['source_hashes'].items():
            if file_sha256(source).lower() != expected.lower():
                raise ValueError('Frozen file hash mismatch: ' + source)
        for receipt in config['pilot_receipts']:
            if json.loads(Path(receipt).read_text(encoding='utf-8-sig')).get('passed') is not True:
                raise ValueError('Pilot receipt has not passed: ' + receipt)
        free = shutil.disk_usage(config['storage_root']).free
        status.update(free_disk_bytes=free, required_free_bytes=required_free)
        if free < required_free:
            raise RuntimeError('Insufficient free space for the frozen download queue')
        status['gate_passed_utc'] = utc()
        for task in commands:
            status.update(state='running', formal_measurements_started=True,
                          active_task=task['id'], task_started_utc=utc())
            write_status(status_path, status)
            print(json.dumps({'task': task['id'], 'state': 'running', 'utc': utc()}), flush=True)
            started = time.perf_counter()
            subprocess.run(task['argv'], check=True)
            status['completed'].append({'id': task['id'], 'started_utc': status['task_started_utc'],
                                        'finished_utc': utc(), 'elapsed_seconds': time.perf_counter() - started,
                                        'returncode': 0})
            status['active_task'] = None
            write_status(status_path, status)
        status.update(state='complete', passed=True, finished_utc=utc())
        write_status(status_path, status)
        return status
    except Exception as error:
        status.update(state='failed', passed=False, finished_utc=utc(), error_type=type(error).__name__)
        if isinstance(error, subprocess.CalledProcessError):
            status['returncode'] = error.returncode
        write_status(status_path, status)
        raise RuntimeError(f"Download queue failed during {status['active_task'] or 'preflight'} "
                           f"({status['error_type']}); see queue_status.json") from None


def utc():
    return datetime.now(timezone.utc).isoformat()


def write_status(path, status):
    status['updated_utc'] = utc()
    path.write_text(json.dumps(status, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    run(json.loads(Path(args.config).read_text(encoding='utf-8-sig')))
