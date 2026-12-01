import json
from pathlib import Path
import sys
import pandas as pd
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from q1_native_full import full_events, completed
from q1_burst_numeric_pilot import digest


def test_full_event_extension_uses_same_anchor_and_keeps_all_events():
    old=pd.DataFrame([dict(event_id='Sentinel-1A:1:ASCENDING:T018',direction='ASC',
        anchor_burst='anchor',event_time_utc='2017-01-01T00:00:00Z')])
    products=[dict(platform='Sentinel-1A',absolute_orbit=i,direction='ASCENDING',track=18,
        selected=True,burst_id='anchor',acquisition_utc=f'2017-01-{i:02d}T00:00:00Z') for i in [1,2]]
    actual=full_events(products,old)
    assert len(actual)==2 and actual.event_array_index.tolist()==[0,1]
    products[1]['burst_id']='another'
    with pytest.raises(AssertionError,match='Missing fixed reference'):
        full_events(products,old)


def test_resume_checks_content_and_input_identity(tmp_path):
    assert not completed(tmp_path,'frozen')
    artifact=tmp_path/'values.npz'
    artifact.write_bytes(b'finished')
    receipt=dict(passed=True,contract_sha256='frozen',files={artifact.name:digest(artifact)})
    (tmp_path/'complete.json').write_text(json.dumps(receipt))
    assert completed(tmp_path,'frozen')
    with pytest.raises(AssertionError,match='different inputs'):
        completed(tmp_path,'changed')
    artifact.write_bytes(b'interrupted')
    assert not completed(tmp_path,'frozen')
