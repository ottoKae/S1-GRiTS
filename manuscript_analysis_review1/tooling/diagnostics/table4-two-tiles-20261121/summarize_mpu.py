"""Read completed 17MPU pixel metrics; print the six Sentinel-1A table rows."""
import hashlib
import json
from pathlib import Path

import numpy as np

root = Path('/srv/s1grits/analysis_runs/q1_native_full_20261117/results')
contract = json.loads((root / 'contract.json').read_text())
identity = hashlib.sha256((root / 'contract.json').read_bytes()).hexdigest()
acceptance = json.loads((root / 'full_acceptance.json').read_text())
assert acceptance['passed'] and acceptance['contract_sha256'] == identity
assert len(contract['blocks']) == acceptance['blocks'] == 64
metrics = ['abs_mean_diff', 'mean_abs_diff', 'SD_delta', 'loyo_mean_gain']
rows, sources = [], {}
for pair_type, family, track in [('ASC_ASC', 'nonshared_phase0', 'ASC 18'),
                                  ('DESC_DESC', 'nonshared_phase0', 'DESC 40'),
                                  ('ASC_DESC', 'cross', 'ASC 18 -- DESC 40')]:
    for role in ['vv', 'vh']:
        totals = {metric: 0.0 for metric in metrics}
        counts = {metric: 0 for metric in metrics}
        name = f'Sentinel-1A_{pair_type}_{family}_{role}.npz'
        for y, x in contract['blocks']:
            folder = root / f'y{y}_x{x}'
            receipt = json.loads((folder / 'complete.json').read_text())
            assert receipt['passed'] and receipt['contract_sha256'] == identity
            sources[f'{folder.name}/{name}'] = receipt['files'][name]
            with np.load(folder / name) as saved:
                valid = saved['n_pairs'] >= 2
                for metric in metrics:
                    values = saved[metric]
                    eligible = np.isfinite(values)
                    if metric != 'loyo_mean_gain':
                        np.testing.assert_array_equal(eligible, valid)
                    else:
                        assert np.all(~eligible | valid)
                    totals[metric] += float(values[eligible].sum(dtype=np.float64))
                    counts[metric] += int(eligible.sum())
        rows.append(dict(tile='17MPU', platform='Sentinel-1A', family=family,
                         track=track, role=role, counts=counts,
                         means={metric: totals[metric] / counts[metric] for metric in metrics}))
print(json.dumps(dict(source_root=str(root), contract_sha256=identity, rows=rows,
                      source_hashes_from_completion_receipts=sources,
                      validation='Read stored pixel metrics; NPZ hashes not recomputed.'), indent=2))
