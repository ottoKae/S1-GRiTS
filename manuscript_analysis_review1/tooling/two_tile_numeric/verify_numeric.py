"""Verify adopted Q1 pixel summaries and replay Q2 from archived monthly arrays."""
import argparse
import csv
import importlib.util
import json
from pathlib import Path
import sys
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True, help='Extracted manuscript_analysis_review1 root')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--source-layout', action='store_true', help='Maintainer: read original server data')
    parser.add_argument('--make-reference', action='store_true', help='Maintainer: freeze small accepted Q2 outputs')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).parent
    rows = list(csv.DictReader((source / 'q1_adopted_rows.csv').open()))
    report = {'q1': [], 'q2': [], 'scope': 'All adopted Q1 pixels aggregated; Q2 annual metrics replayed at fixed pixels in two blocks per tile and polarization.'}
    q1root = {tile: args.root / f'experiments/q1-final-pixel-evidence-20261128/{tile}' for tile in ['17MPU', '17MQV']}
    q2root = {tile: args.root / f'experiments/q2-track-organization-20261127/final_results/{tile}' for tile in ['17MPU', '17MQV']}
    if args.source_layout:
        q1root = {'17MPU': Path('/srv/s1grits/analysis_runs/q1_native_full_20261117/results'),
                  '17MQV': Path('/srv/s1grits/volumes/hddb/analysis_outputs/17mqv_science_20261118/q1')}
        q2root = {tile: Path('/srv/s1grits/volumes/hdd16/analysis_outputs/q2_track_organization_20261127') / tile for tile in q2root}
    for row in rows:
        tile = row['tile']
        parts = [row['platform'], row['pair_type'], row['family']]
        if tile == '17MQV':
            parts.append(row['orbit_pair_id'])
        name = '_'.join(parts + [row['role']]) + '.npz'
        metrics = ['abs_mean_diff', 'mean_abs_diff', 'loyo_mean_gain']
        sums, counts = dict.fromkeys(metrics, 0.), dict.fromkeys(metrics, 0)
        blocks = sorted(q1root[tile].glob('y*_x*'))
        assert len(blocks) == 64
        for block in blocks:
            with np.load(block / name) as data:
                for metric in metrics:
                    values = data[metric]
                    finite = np.isfinite(values)
                    sums[metric] += float(values[finite].sum(dtype=np.float64))
                    counts[metric] += int(finite.sum())
        errors = {m: abs(sums[m]/counts[m] - float(row[m+'_mean'])) for m in metrics}
        assert max(errors.values()) < 1e-9, (tile, name, errors)
        assert counts['abs_mean_diff'] == counts['mean_abs_diff'] == int(row['eligible_pixels'])
        assert counts['loyo_mean_gain'] == int(row['loyo_pixels'])
        report['q1'].append({'tile':tile, 'file':name, 'max_error':max(errors.values()), 'counts':counts})
        print(json.dumps(report['q1'][-1]), flush=True)
    code = args.root / 'experiments/q2-track-organization-20261127/deployment/code'
    sys.path.insert(0, str(code))
    from q2_track_organization_metrics import annual_comparison
    for tile, root in q2root.items():
        contract = json.loads((root / 'contract.json').read_text())
        reference_dir = source / 'references' / tile
        if args.make_reference:
            reference_dir.mkdir(parents=True, exist_ok=True)
            cases, arrays = [], {}
            for block_name in ['y0_x0_vv', 'y0_x0_vh', 'y3_x3_vv', 'y3_x3_vh']:
                block = root / 'blocks' / block_name
                with np.load(block / 'monthly.npz') as monthly:
                    indices = monthly['pixel_indices']
                    for subset in contract['subsets']:
                        if len(subset) < 2:
                            continue
                        accepted = block / ('+'.join(subset) + '.npz')
                        if not accepted.exists():
                            continue
                        with np.load(accepted) as data:
                            full = data['pixel_indices']
                            take = np.unique(np.linspace(0, len(full)-1, min(32, len(full))).astype(int))
                            prefix = f'case{len(cases):03d}'
                            case = {'prefix':prefix, 'block':block_name, 'subset':subset,
                                    'monthly_columns':np.searchsorted(indices, full[take]).tolist(),
                                    'pixels':len(take)}
                            cases.append(case)
                            for key in ['D','R','delta_D','delta_R','eligible_D','eligible_R','n_common']:
                                arrays[prefix+'_'+key] = data[key][...,take]
            np.savez_compressed(reference_dir / 'expected.npz', **arrays)
            (reference_dir / 'cases.json').write_text(json.dumps(cases, indent=2))
        cases = json.loads((reference_dir / 'cases.json').read_text())
        with np.load(reference_dir / 'expected.npz') as expected:
            for block_name in sorted({c['block'] for c in cases}):
                with np.load(root / 'blocks' / block_name / 'monthly.npz') as data:
                    monthly = data['monthly_db']
                for case in [c for c in cases if c['block'] == block_name]:
                    cols = case['monthly_columns']
                    subset = case['subset']
                    si = contract['subsets'].index(subset)
                    member_ids = [contract['tracks'].index(t) for t in subset]
                    values = monthly[...,cols]
                    actual = annual_comparison(values[si], values[member_ids])
                    for key in ['D','R','delta_D','delta_R','eligible_D','eligible_R','n_common']:
                        np.testing.assert_allclose(actual[key], expected[case['prefix']+'_'+key], atol=1e-10, rtol=0, equal_nan=True)
                    report['q2'].append({'tile':tile, **case, 'passed':True})
                del monthly
        print(json.dumps({'q2_tile':tile, 'cases_passed':len(cases)}), flush=True)
    report['passed'] = True
    (args.out / 'numeric_acceptance.json').write_text(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
