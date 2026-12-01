"""Actual Zarr reads, frozen selections and timing boundaries for Q3 queries."""
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import numpy as np
import pytest
import zarr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import q3_rtc_queries as queries
from q3_rtc_cube import run
from test_q3_rtc_cube import inputs


@pytest.fixture
def cube(inputs, tmp_path):
    result = run({**inputs, 'arm': 'S1_scenes'}, tmp_path / 'built')
    return result['stores'][0]


@pytest.mark.parametrize('kind,shape', [('point', [2, 3]), ('window', [2, 3, 3, 4]),
                                       ('full_tile', [2, 4, 260])])
def test_real_reads_materialize_both_bands_and_coordinates_twice(cube, kind, shape):
    selection = {'row': 1, 'col': 2, 'window': [0, 3, 0, 4], 'time_index': 1}
    result = queries.query(cube, kind, selection)
    assert result['passed'] and result['selection'] == selection
    first, repeat = result['reads']
    assert first['read'] == 'first' and repeat['read'] == 'repeat'
    assert first['includes_store_open'] and not repeat['includes_store_open']
    assert first['shape'] == repeat['shape'] == shape
    assert first['returned_bytes'] == int(np.prod(shape)) * 4
    for key in ('values_sha256', 'mask_sha256', 'coordinates_sha256', 'finite_values'):
        assert first[key] == repeat[key]
    assert first['wall_s'] > 0 and repeat['wall_s'] > 0
    changed_time = queries.query(cube, 'full_tile', dict(selection, time_index=2))
    if kind == 'full_tile':
        assert changed_time['reads'][0]['coordinates_sha256'] != first['coordinates_sha256']
        assert changed_time['reads'][0]['values_sha256'] != first['values_sha256']


def test_legal_nodata_position_is_preserved_and_out_of_bounds_rejected(cube):
    selection = {'row': 1, 'col': 200, 'window': [0, 4, 196, 204], 'time_index': 1}
    result = queries.query(cube, 'point', selection)
    assert result['selection'] == selection
    assert all(r['finite_values'] == 0 and r['returned_values'] == 6 for r in result['reads'])
    with pytest.raises(ValueError, match='outside'):
        queries.query(cube, 'point', dict(selection, col=260))


def test_first_timer_contains_open_and_both_timers_contain_real_reads(cube, monkeypatch):
    events = []
    original_open, original_clock = zarr.open_group, queries.time.perf_counter
    original_read = zarr.Array.__getitem__

    def opened(*args, **kwargs):
        events.append('open')
        return original_open(*args, **kwargs)

    def read(array, index):
        events.append('read')
        return original_read(array, index)

    def clock():
        events.append('clock')
        return original_clock()

    monkeypatch.setattr(zarr, 'open_group', opened)
    monkeypatch.setattr(zarr.Array, '__getitem__', read)
    monkeypatch.setattr(queries, 'time', SimpleNamespace(perf_counter=clock))
    queries.query(cube, 'window', {'row': 1, 'col': 1, 'window': [0, 3, 0, 4], 'time_index': 1})
    boundaries = [i for i, event in enumerate(events) if event == 'clock']
    assert len(boundaries) == 4
    first = events[boundaries[0]+1:boundaries[1]]
    repeat = events[boundaries[2]+1:boundaries[3]]
    assert first.count('open') == 1 and repeat.count('open') == 0
    assert first.count('read') == repeat.count('read') == 5


def test_nans_have_canonical_hash_and_infinity_is_rejected(cube, tmp_path):
    left = np.array([0x7fc00001, 0x80000000], dtype='uint32').view('float32')
    right = np.array([np.nan, 0], dtype='float32')
    assert queries._digest(left) == queries._digest(right)
    damaged = tmp_path / 'inf.zarr'
    shutil.copytree(cube, damaged)
    group = zarr.open_group(str(damaged), mode='a')
    group['VV_dB'][0, 1, 1] = np.inf
    group.store.close()
    with pytest.raises(ValueError, match='infinite'):
        queries.query(damaged, 'point', {'row': 1, 'col': 1, 'window': [0, 3, 0, 4], 'time_index': 1})
