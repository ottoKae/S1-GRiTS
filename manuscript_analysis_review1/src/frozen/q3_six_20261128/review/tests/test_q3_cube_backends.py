"""Exercise real stackstac selection and append against the production writer."""
import importlib.util
from pathlib import Path
import shutil
import sys
import os

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from q3_rtc_cube import run

spec = importlib.util.spec_from_file_location('q3_existing_tests', Path(__file__).with_name('test_q3_rtc_cube.py'))
existing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(existing)
inputs = existing.inputs


@pytest.mark.parametrize('arm,module', [('STACKSTAC_scenes','stackstac'),
    ('XCUBE_scenes','xcube'), ('ODCCORE_scenes','datacube'), ('GDALCUBES_scenes',None)])
def test_backend_actual_selection_and_update(inputs, tmp_path, arm, module):
    if module:
        pytest.importorskip(module)
    elif not os.environ.get('Q3_RSCRIPT'):
        pytest.skip('Q3_RSCRIPT is required for the real gdalcubes integration')
    import rasterio
    import hashlib
    import json
    path = tmp_path / '0_VH.tif'
    with rasterio.open(path, 'r+') as ds:
        values = ds.read(1)
        values[0, 3] = np.inf
        ds.write(values, 1)
    asset_path = Path(inputs['assets_path'])
    records = json.loads(asset_path.read_text())
    for record in records:
        if record['native_path'] == str(path):
            record.update(bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    asset_path.write_text(json.dumps(records))
    reference = run({**inputs, 'arm': 'S1_scenes'}, tmp_path / 'reference')
    config = {**inputs, 'arm': arm, 'rscript': os.environ.get('Q3_RSCRIPT'),
              'gdalcubes_work_root': str(tmp_path / 'gdalcubes_work')}
    actual = run(config, tmp_path / 'full')
    ref, encoding, index = existing.read(reference)
    got, got_encoding, got_index = existing.read(actual)
    for name in ref:
        np.testing.assert_array_equal(got[name], ref[name])
    assert encoding == got_encoding
    pd.testing.assert_frame_equal(index, got_index)
    seed = run({**config, 'end': '2026-06-01'}, tmp_path / 'seed')
    before, _, _ = existing.read(seed)
    copied = tmp_path / 'update_product'
    shutil.copytree(seed['output_root'], copied)
    updated = run({**config, 'operation': 'update', 'start': '2026-06-01',
                   'existing_output_root': str(copied)}, tmp_path / 'updated')
    after, _, after_index = existing.read(updated)
    for name in got:
        np.testing.assert_array_equal(after[name], got[name])
        np.testing.assert_array_equal(existing.read(seed)[0][name], before[name])
    pd.testing.assert_frame_equal(after_index, got_index)
    new_rows = pd.read_csv(config['rows_path'])
    new_rows['platform'] = 'S1D'
    new_path = tmp_path/'new_platform.csv'
    new_rows.to_csv(new_path,index=False)
    added = run({**config,'rows_path':str(new_path),'platform':'S1D','operation':'update',
                 'start':'2026-06-01','existing_output_root':str(tmp_path/'new_group')},tmp_path/'new_group_run')
    added_values,_,added_index = existing.read(added)
    assert added['events_before']==0 and added['events_total']==1
    assert added_index.platform.tolist()==['S1D']
    for name in ('VV_dB','VH_dB','time'):
        np.testing.assert_array_equal(added_values[name],got[name][-1:])


def test_formal_monitor_source_audit_and_retirement(inputs, tmp_path):
    import json
    import psutil
    pytest.importorskip('stackstac')
    from q3_rtc_benchmark import task, launch
    runner = Path(os.environ.get('Q3_FORMAL_RUNNER',
        ROOT/'tooling/diagnostics/q3-cube-comparison-20261128/formal.py'))
    specification = importlib.util.spec_from_file_location('q3_extended_formal', runner)
    formal = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(formal)
    records = json.loads(Path(inputs['assets_path']).read_text())
    audit = {str(Path(r['native_path']).resolve()): {'bytes':r['bytes'], 'sha256':r['sha256'],
             'mtime_ns':Path(r['native_path']).stat().st_mtime_ns} for r in records}
    formal.write(tmp_path/'source_audit.json', {'passed':True, 'assets':audit})
    (tmp_path/'output').mkdir()
    contract = {'tile':inputs['tile'], 'grid':inputs['grid'], 'interval_utc':['2026-01-01','2026-07-01'],
        'groups':[{'group_id':'test', 'platform':inputs['platform'], 'direction':inputs['direction'],
            'track':inputs['track'], 'rows_path':inputs['rows_path'], 'assets_path':inputs['assets_path'],
            'seed_events':2, 'events':3, 'june_events':1}]}
    runtime = {'core_src':inputs['core_src'], 'workers':1, 'compute_workers':1,
               'cpu_affinity':psutil.Process().cpu_affinity()[:1]}
    built = formal.execute(tmp_path,runtime,contract,'STACKSTAC_scenes',1,'build','test',task,launch)
    seed = formal.execute(tmp_path,runtime,contract,'STACKSTAC_scenes',1,'seed','test',task,launch)
    if hasattr(formal, 'reusable_seed'):
        assert formal.reusable_seed(tmp_path,'STACKSTAC_scenes','test') == seed
    updated = formal.execute(tmp_path,runtime,contract,'STACKSTAC_scenes',1,'update','test',task,launch,seed)
    assert built['passed'] and updated['passed'] and seed['passed']
    assert built['build_wall_s'] > 0 and updated['build_wall_s'] > 0
    fresh,_,index = existing.read(built['result']['groups']['test'])
    after,_,after_index = existing.read(updated['result']['groups']['test'])
    for name in fresh:
        np.testing.assert_array_equal(fresh[name],after[name])
    pd.testing.assert_frame_equal(index,after_index)
    if hasattr(formal, 'reusable_seed'):
        second = formal.execute(tmp_path,runtime,contract,'STACKSTAC_scenes',2,'update','test',task,launch,
                                formal.reusable_seed(tmp_path,'STACKSTAC_scenes','test'))
        for name, values in fresh.items():
            np.testing.assert_array_equal(values, existing.read(second['result']['groups']['test'])[0][name])
    formal.retire_products(tmp_path,seed)
    if hasattr(formal, 'reusable_seed'):
        assert formal.reusable_seed(tmp_path,'STACKSTAC_scenes','test') is None
    assert not Path(seed['result']['groups']['test']['output_root']).exists()
    assert Path(built['result']['groups']['test']['output_root']).exists()
    bad = {**inputs,'arm':'STACKSTAC_scenes','source_audit_path':str(tmp_path/'source_audit.json')}
    path = Path(records[0]['native_path'])
    os.utime(path, ns=(path.stat().st_atime_ns,path.stat().st_mtime_ns+1_000_000))
    with pytest.raises(ValueError,match='Frozen source differs'):
        run(bad,tmp_path/'changed_source')
