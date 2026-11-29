"""Check the 22 spatial-summary rows against the exact Table 4 source values."""
import argparse
import csv
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
METRICS = ('mean_abs_diff', 'abs_mean_diff', 'loyo_mean_gain')
KEYS = ('tile', 'family', 'orbit_pair_id', 'role')
TOLERANCE = 1e-9
MPU_PAIRS = {
    'ASC 18': ('nonshared_phase0', 'ASC018'),
    'DESC 40': ('nonshared_phase0', 'DESC040'),
    'ASC 18 -- DESC 40': ('cross', 'A018_D040'),
}
MQV_PAIRS = {
    ('nonshared_phase0', 'ASC018'), ('nonshared_phase0', 'ASC120'),
    ('nonshared_phase0', 'DESC040'), ('nonshared_phase0', 'DESC142'),
    ('cross', 'A018_D040'), ('cross', 'A120_D142'),
    ('aux_4_6d', 'A018_A120'), ('aux_4_6d', 'D040_D142'),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--summary', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    mpu_path = ROOT/'experiments/table4-two-tiles-20261121/17MPU_metrics.json'
    mqv_path = ROOT/'experiments/17mqv-science-20261118/scientific_acceptance_20261119/results/q1/tile_summary.csv'
    expected = {}
    mpu = json.loads(mpu_path.read_text(encoding='utf-8'))
    for row in mpu['rows']:
        assert row['tile'] == '17MPU' and row['platform'] == 'Sentinel-1A'
        family, pair = MPU_PAIRS[row['track']]
        assert row['family'] == family
        key = ('17MPU', family, pair, row['role'])
        assert key not in expected, key
        expected[key] = {m: (row['means'][m], row['counts'][m]) for m in METRICS}
    with mqv_path.open(encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream):
            if (row['platform'] != 'Sentinel-1A' or row['metric'] not in METRICS
                    or (row['family'], row['orbit_pair_id']) not in MQV_PAIRS):
                continue
            key = ('17MQV', row['family'], row['orbit_pair_id'], row['role'])
            values = expected.setdefault(key, {})
            assert row['metric'] not in values, (key, row['metric'])
            values[row['metric']] = (float(row['mean']), int(row['n_pixels']))
    wanted = {
        (tile, family, pair, role)
        for tile, groups in [('17MPU', set(MPU_PAIRS.values())), ('17MQV', MQV_PAIRS)]
        for family, pair in groups for role in ('vv', 'vh')
    }
    assert len(wanted) == 22 and set(expected) == wanted
    with args.summary.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 22, f'Expected 22 rows, received {len(rows)}'
    observed = {}
    for row in rows:
        assert row['platform'] == 'Sentinel-1A', row
        key = tuple(row[name] for name in KEYS)
        assert key not in observed, f'Duplicate summary group: {key}'
        observed[key] = row
    assert set(observed) == wanted, dict(missing=sorted(wanted-set(observed)), extra=sorted(set(observed)-wanted))
    assert all(sum(key[-1] == role for key in observed) == 11 for role in ('vv', 'vh'))
    errors = {metric: 0.0 for metric in METRICS}
    matches = []
    for key in sorted(wanted):
        actual, reference = observed[key], expected[key]
        assert set(reference) == set(METRICS), key
        assert reference['mean_abs_diff'][1] == reference['abs_mean_diff'][1], key
        counts = {'eligible_pixels': reference['mean_abs_diff'][1],
                  'loyo_pixels': reference['loyo_mean_gain'][1]}
        for name, count in counts.items():
            assert int(actual[name]) == count, (key, name, actual[name], count)
        row_errors = {}
        for metric in METRICS:
            error = abs(float(actual[metric+'_mean'])-reference[metric][0])
            assert error <= TOLERANCE, (key, metric, error)
            errors[metric] = max(errors[metric], error)
            row_errors[metric] = error
        matches.append(dict(zip(KEYS, key), **counts, absolute_errors=row_errors))
    report = dict(passed=True, matched_rows=len(matches), groups_per_polarization=11,
                  matched_mean_values=len(matches)*len(METRICS), matched_count_values=len(matches)*2,
                  absolute_tolerance=TOLERANCE, max_absolute_error=max(errors.values()),
                  max_absolute_error_by_metric=errors, count_errors=0,
                  sources={name: dict(path=str(path.resolve()), sha256=sha(path))
                           for name, path in [('spatial_summary', args.summary),
                                              ('MPUmetrics', mpu_path), ('MQVsummary', mqv_path),
                                              ('validator', Path(__file__))]},
                  matches=matches)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(dict(passed=True, matched_rows=len(matches), max_absolute_error=max(errors.values()))))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == '__main__':
    main()
