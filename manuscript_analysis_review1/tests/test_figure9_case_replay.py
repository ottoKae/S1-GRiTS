"""Small checks for the public-monthly Figure 9 case entry."""
import importlib.util
from pathlib import Path
import sys

import numpy as np
import pytest


SPEC = importlib.util.spec_from_file_location(
    'figure9_case_replay', Path(__file__).resolve().parents[1] / 'tooling/reproduce_figure9_case.py')
REPLAY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REPLAY)


def test_frozen_spatial_support_and_annual_scales(tmp_path):
    contract = {'tracks': ['A18', 'A120'], 'subsets': [['A18'], ['A120'], ['A18', 'A120']],
                'classes': ['Native forest', 'Other']}
    years = np.repeat(np.arange(9), 12)
    monthly = np.broadcast_to(np.stack([years, 2 * years, 3 * years])[:, :, None], (3, 108, 3)).copy()
    counts = np.ones((2, 108, 3), dtype='uint8')
    counts[1, :, 1] = 0  # Finite monthly values do not grant original spatial support.
    path = tmp_path / 'monthly.npz'
    np.savez(path, monthly_db=monthly, source_counts=counts, class_code=np.array([1, 1, 2]))
    rows, support = REPLAY.summarize_block(path, contract)
    assert len(rows) == 4 and len(support) == 18
    assert set(support[0]) == {'tile', 'role', 'combination', 'member', 'class_name',
                               'year', 'reference_pixels', 'native_n', 'mixed_native_n',
                               'native_eligible_R', 'mixed_native_eligible_R',
                               'native_eligible_D', 'mixed_native_eligible_D', 'added_months'}
    assert {r['reference_pixels'] for r in support} == {1}
    for row in rows:
        if row['metric'] == 'D':
            assert row['eligible_pixel_years'] == 8
            assert row['mixed_abs_sum'] == 24
            assert row['single_abs_sum'] == (8 if row['member'] == 'A18' else 16)
            assert row['delta_abs_sum'] == (16 if row['member'] == 'A18' else 8)
        else:
            assert row['eligible_pixel_years'] == 9
            assert row['mixed_abs_sum'] == row['single_abs_sum'] == row['delta_abs_sum'] == 0


def test_input_hash_mismatch_is_rejected(tmp_path):
    path = tmp_path / 'monthly.npz'
    path.write_bytes(b'changed')
    with pytest.raises(AssertionError):
        REPLAY.verify_input(path, {'bytes': 7, 'sha256': '0' * 64})


def test_entry_reads_bom_manifest_before_reporting_missing_next_entry(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    source.mkdir()
    contract = source / 'contract.json'
    contract.write_bytes(b'{}')
    manifest = tmp_path / 'SOURCE_DATA_MANIFEST.csv'
    manifest.write_text('archive,target,bytes,sha256\nsource.zip,' + REPLAY.PREFIX
                        + 'contract.json,2,' + REPLAY.sha(contract) + '\n', encoding='utf-8-sig')
    monkeypatch.setattr(sys, 'argv', ['replay', '--source', str(source), '--manifest', str(manifest),
                                    '--out', str(tmp_path / 'out')])
    # A BOM must not turn the first valid row's "archive" key into a missing key.
    with pytest.raises(KeyError, match='class_member_summary.csv'):
        REPLAY.main()
