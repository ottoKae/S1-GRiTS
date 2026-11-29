"""Time both acceptance readers on the same completed full-grid acquisition group."""
import importlib.util
import json
from pathlib import Path
import time

root = Path('/srv/s1grits/analysis_runs/q3_cube_comparison_20261128')
paths = [Path('/srv/s1grits/analysis_runs/q3_17mpu_2026h1_20261120/rtc_cube/formal_20261121a/review/tooling/diagnostics/q3-rtc-cube-20261121/compare_native.py'), root/'compare_native_fast.py']
functions = []
for name, path in zip(('original','strip'),paths):
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    functions.append(module.compare)
groups = [json.loads((root/f'output/build_r1_{arm}/receipt.json').read_text())['result']['groups']
          for arm in ('S1_scenes','ODC_scenes')]
key = 'S1D_ASCENDING_T018'
measurements = []
reference = None
for index in (0,1,1,0):
    started = time.perf_counter()
    result = functions[index](groups[0][key],groups[1][key])
    elapsed = time.perf_counter()-started
    assert result['passed']
    if reference is None:
        reference = result
    assert result == reference
    measurements.append({'reader':('original','strip')[index],'wall_s':elapsed})
receipt = {'passed':True,'group':key,'identical_checks':True,'measurements':measurements,
           'scope':'Untimed acceptance implementation only; not a cube construction benchmark'}
(root/'comparison_speed_check.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt),flush=True)
