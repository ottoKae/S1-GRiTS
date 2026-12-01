"""Pause the old controller only after the current timed worker has exited."""
import json
from pathlib import Path
import signal
import subprocess
import time

import psutil

root = Path('/srv/s1grits/analysis_runs/q3_cube_comparison_20261128')
process = psutil.Process(303815)
assert str(root/'formal.py') in process.cmdline()
receipt_path = root/'output/update_r1_STACKSTAC_scenes/receipt.json'
for _ in range(600):
    if receipt_path.exists() and not process.children(recursive=True):
        receipt = json.loads(receipt_path.read_text())
        assert receipt['passed']
        process.send_signal(signal.SIGSTOP)
        if process.children(recursive=True):
            process.send_signal(signal.SIGCONT)
            raise RuntimeError('Next worker already started; old controller resumed')
        (root/'controller_handoff.json').write_text(json.dumps({
            'old_pid':process.pid, 'reason':'Untimed controller optimization',
            'completed_worker':str(receipt_path), 'worker_finished_utc':receipt['finished_utc'],
            'children_at_pause':0}, indent=2))
        subprocess.run(['systemctl','--user','stop','q3-cube-six-formal-20261128.service'],check=True)
        print('Old controller stopped after accepted update; all outputs preserved',flush=True)
        break
    time.sleep(1)
else:
    raise RuntimeError('Timed worker still running; old controller left unchanged')
