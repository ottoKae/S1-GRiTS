"""Recompute the adopted Figure 9 forest case from published monthly arrays."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / 'experiments/q2-track-organization-20261127/deployment/code'
sys.path.insert(0, str(CODE))
from q2_track_organization_metrics import annual_comparison

PREFIX = 'experiments/q2-track-organization-20261127/final_results/17MQV/'
MEMBERS = ['A18', 'A120']
KEYS = ['tile', 'role', 'combination', 'member', 'class_name']
SELECTION = "tile == '17MQV' and role == 'vv' and combination == 'A18+A120' and class_name == 'Native forest'"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True, help='Extracted final_results/17MQV directory')
    parser.add_argument('--manifest', type=Path, required=True, help='Published SOURCE_DATA_MANIFEST.csv')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()
    args.out.mkdir(parents=True, exist_ok=False)
    with args.manifest.open(encoding='utf-8-sig', newline='') as stream:
        manifest = {r['target']: r for r in csv.DictReader(stream)}
    inputs = {}
    for name in ['contract.json', 'class_member_summary.csv', 'class_support_summary.csv']:
        inputs[name] = verify_input(args.source / name, manifest[PREFIX + name])
    contract = json.loads((args.source / 'contract.json').read_text())
    assert contract['tile'] == '17MQV'
    for name in ['q2_track_organization_metrics.py', 'q2_annual_fast.py']:
        assert sha(CODE / name) == contract['code'][name], name
    tasks = [task for task in contract['tasks'] if task['role'] == 'vv']
    rows, support = [], []
    for i, task in enumerate(tasks, 1):
        relative = 'blocks/' + task['name'] + '/monthly.npz'
        path = args.source / relative
        inputs[relative] = verify_input(path, manifest[PREFIX + relative])
        block_rows, block_support = summarize_block(path, contract)
        rows.extend(block_rows)
        support.extend(block_support)
        print(json.dumps({'blocks': i, 'expected': len(tasks), 'block': task['name'],
                          'elapsed_seconds': round(time.monotonic() - started, 1)}), flush=True)
    reference = pd.DataFrame(rows).groupby(KEYS + ['metric'], as_index=False).sum(numeric_only=True)
    for prefix in ['single_abs', 'single_signed', 'mixed_abs', 'mixed_signed', 'delta_abs', 'delta_signed']:
        reference[prefix + '_mean'] = reference[prefix + '_sum'] / reference.eligible_pixel_years
    counts = pd.DataFrame(support).groupby(KEYS + ['year'], as_index=False).sum(numeric_only=True)
    old = pd.read_csv(args.source / 'class_member_summary.csv').query(SELECTION)
    check = old.merge(reference, on=KEYS + ['metric'], suffixes=('_old', '_new'), validate='one_to_one')
    assert len(check) == len(old) == len(reference) == 4
    np.testing.assert_array_equal(check.eligible_pixel_years_old, check.eligible_pixel_years_new)
    np.testing.assert_allclose(check.mean_abs, check.delta_abs_mean, rtol=1e-11, atol=1e-11)
    np.testing.assert_allclose(check['mean'], check.delta_signed_mean, rtol=1e-11, atol=1e-11)
    expected = pd.read_csv(args.source / 'class_support_summary.csv').query(SELECTION)
    columns = list(counts.columns)
    pd.testing.assert_frame_equal(counts.sort_values(KEYS + ['year']).reset_index(drop=True),
                                  expected[columns].sort_values(KEYS + ['year']).reset_index(drop=True),
                                  check_dtype=False, check_exact=True)
    assert len(counts) == 18 and counts.reference_pixels.eq(367932).all()
    reference.to_csv(args.out / 'reference_member_summary.csv', index=False)
    counts.to_csv(args.out / 'class_support_summary.csv', index=False)
    subprocess.run([sys.executable, str(ROOT / 'src/q2_track_organization_case.py'),
                    '--reference', str(args.out / 'reference_member_summary.csv'),
                    '--support', str(args.out / 'class_support_summary.csv'),
                    '--out', str(args.out / 'case')], check=True)
    receipt = {
        'passed': True, 'scope': '17MQV VV Native forest A18+A120; published monthly arrays to the adopted case',
        'blocks': len(tasks), 'source_manifest_sha256': sha(args.manifest), 'source_inputs': inputs,
        'code_sha256': {name: sha(CODE / name) for name in ['q2_track_organization_metrics.py', 'q2_annual_fast.py']},
        'entry_sha256': sha(Path(__file__)), 'reference_member_rows': len(reference), 'support_rows': len(counts),
        'spatial_support_pixels': 367932, 'public_support_counts_exact': True,
        'maximum_public_delta_error_db': float(np.abs(check.mean_abs - check.delta_abs_mean).max()),
        'elapsed_seconds': time.monotonic() - started,
    }
    (args.out / 'acceptance.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in receipt.items() if k != 'source_inputs'}), flush=True)


def summarize_block(path, contract):
    """Use the original spatial selection, annual function and reference aggregation."""
    member_ids = [contract['tracks'].index(member) for member in MEMBERS]
    subset = contract['subsets'].index(MEMBERS)
    code = contract['classes'].index('Native forest') + 1
    with np.load(path, allow_pickle=False) as source:
        selected = ((source['source_counts'][member_ids].sum(axis=1) > 0).all(axis=0)
                    & (source['class_code'] == code))
        pixels = int(selected.sum())
        if pixels:
            monthly = source['monthly_db']
            features = annual_comparison(monthly[subset][:, selected], monthly[member_ids][:, :, selected])
        else:
            features = None
    rows, support = [], []
    for mi, member in enumerate(MEMBERS, 1):
        base = dict(tile='17MQV', role='vv', combination='A18+A120', member=member, class_name='Native forest')
        for metric in ['D', 'R']:
            valid = features['eligible_' + metric] if features is not None else np.array([], dtype=bool)
            n = int(valid.sum())
            if n:
                mixed, single = features[metric][0][valid], features[metric][mi][valid]
                delta = mixed - single
                rows.append(dict(base, metric=metric, eligible_pixel_years=n,
                                 single_abs_sum=float(np.abs(single).sum()), single_signed_sum=float(single.sum()),
                                 mixed_abs_sum=float(np.abs(mixed).sum()), mixed_signed_sum=float(mixed.sum()),
                                 delta_abs_sum=float(np.abs(delta).sum()), delta_signed_sum=float(delta.sum())))
        for yi, year in enumerate(range(2017, 2026)):
            row = dict(base, year=year, reference_pixels=pixels)
            for name in ['native_n', 'native_eligible_R', 'native_eligible_D']:
                row[name] = int(features[name][mi, yi].sum()) if features is not None else 0
                row['mixed_' + name] = int(features[name][0, yi].sum()) if features is not None else 0
            row['added_months'] = int(features['added_months'][mi - 1, yi].sum()) if features is not None else 0
            support.append(row)
    return rows, support


def verify_input(path, identity):
    digest = sha(path)
    assert path.stat().st_size == int(identity['bytes']) and digest == identity['sha256'], path
    return {'bytes': path.stat().st_size, 'sha256': digest, 'archive': identity['archive']}


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


if __name__ == '__main__':
    main()
