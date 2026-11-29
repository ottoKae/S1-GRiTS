"""Read-only five-second snapshot of the shared host before formal RTC timing."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import time

import psutil

unit = 'q4-sa-q1-coverage-20261119.service'
base = Path('/srv/s1grits/analysis_runs/q3_17mpu_2026h1_20261120')
archive = Path('/srv/s1grits/volumes/hddb/OPERA_RTC_17MPU_burst_archive_20261116')
details = subprocess.run(['systemctl', '--user', 'show', unit, '-p', 'MainPID', '-p', 'ActiveState',
                          '-p', 'SubState', '-p', 'CPUQuotaPerSecUSec', '-p', 'MemoryCurrent'],
                         capture_output=True, text=True, check=True).stdout
state = dict(line.split('=', 1) for line in details.splitlines())
pid = int(state['MainPID'])
processes = [psutil.Process(pid)] if pid and psutil.pid_exists(pid) else []
if processes:
    processes += processes[0].children(recursive=True)


unreadable = set()


def snapshot():
    data = {}
    for p in processes:
        try:
            io, cpu = p.io_counters(), p.cpu_times()
            data[p.pid] = {'read_bytes': io.read_bytes, 'write_bytes': io.write_bytes,
                           'cpu_s': cpu.user+cpu.system, 'status': p.status()}
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied:
            unreadable.add(p.pid)
    return data


before = snapshot()
disks_before = psutil.disk_io_counters(perdisk=True)
started = time.monotonic()
time.sleep(5)
elapsed = time.monotonic() - started
after = snapshot()
delta = {name: sum(after[p][name]-before[p][name] for p in before.keys() & after.keys())
         for name in ('read_bytes', 'write_bytes', 'cpu_s')}
disks_after = psutil.disk_io_counters(perdisk=True)
disks = {name: {field: getattr(value, field)-getattr(disks_before[name], field)
                for field in ('read_bytes', 'write_bytes', 'busy_time')}
         for name, value in disks_after.items() if name in disks_before}
mounts = [p._asdict() for p in psutil.disk_partitions(all=False)
          if p.mountpoint in ('/', '/home', '/mnt/hddb')]
report = {'utc': datetime.now(timezone.utc).isoformat(), 'unit': unit, 'unit_state': state,
          'sample_seconds': elapsed, 'observed_processes': len(processes), 'q1_process_delta': delta,
          'unreadable_io_pids': sorted(unreadable), 'io_scope': 'readable surviving processes; gaps are not zero activity',
          'system_disks_delta': disks, 'mounts': mounts, 'memory': psutil.virtual_memory()._asdict(),
          'disk_free': {str(p): shutil.disk_usage(p).free for p in (base, archive)},
          'research_services': subprocess.run(['systemctl', '--user', 'list-units', '--type=service',
              '--state=running', '--no-pager', '--no-legend'], capture_output=True, text=True, check=True).stdout.splitlines()}
print(json.dumps(report, indent=2))
