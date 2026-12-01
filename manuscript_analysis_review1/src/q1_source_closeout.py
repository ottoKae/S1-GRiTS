"""Source-set strata and frozen-owner sensitivity on the existing Q1 sample."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from q1_statistics import YEARS, metrics_from_moments

ARMS = ['FIRST', 'MEAN', 'LOOKS']
TRACKS = {18: 'ASC018', 120: 'ASC120', 40: 'DESC040', 142: 'DESC142'}
CONDITIONS = ['all', 'set_same_source_same', 'set_changed_source_same',
              'set_changed_source_changed']
METRICS = ['mean_diff', 'mean_abs_diff', 'SD_delta']


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--prior', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--owners', type=Path)
    args = parser.parse_args()
    inp, previous, out = args.prior/'inputs', args.prior/'results', args.out
    out.mkdir(parents=True, exist_ok=True)
    receipt = json.loads((inp/'input_acceptance.json').read_text())
    assert receipt['passed'] and json.loads((previous/'acceptance.json').read_text())['passed']
    for name, expected in receipt['inputs_sha256'].items():
        assert sha(inp/name) == expected, name
    points = pd.read_csv(inp/'points.csv')
    locations = pd.read_csv(inp/'locations.csv')
    events = pd.read_csv(inp/'events.csv').sort_values('event_array_index')
    pairs = pd.read_csv(previous/'frozen_selected_pairs.csv')
    original = pd.read_parquet(previous/'q1_metrics_by_point.parquet')
    arrays = np.load(previous/'event_arrays.npz')
    power, first = arrays['power'], arrays['first_source']
    counts, weighted, bursts = arrays['sources'], arrays['weighted_sources'], arrays['burst_ids']
    assert len(bursts) <= 64
    positive = np.isfinite(power) & (power > 0)
    common = positive.all(axis=(0, 1)) & (counts == weighted).all(axis=0) & (counts > 0).all(axis=0)
    values = 10*np.log10(np.where(positive, power, np.nan).astype('f8'))
    obs = pd.read_parquet(inp/'observations.parquet').merge(
        points[['point_id', 'location_id']], on='point_id', validate='many_to_one')
    lookup = events.loc[events.platform.eq('Sentinel-1A'), ['event_id', 'relative_orbit', 'event_array_index']].copy()
    lookup['absolute_orbit'] = lookup.event_id.str.split(':').str[1].astype(int)
    obs = obs.merge(lookup, left_on=['track', 'absolute_orbit'],
                    right_on=['relative_orbit', 'absolute_orbit'], validate='many_to_one')
    assert obs.platform.eq('Sentinel-1A').all()
    event_idx = obs.event_array_index.to_numpy()
    loc_idx = pd.Index(locations.location_id).get_indexer(obs.location_id)
    role_idx = pd.Index(['vv', 'vh']).get_indexer(obs.role)
    burst_idx = pd.Index(bursts).get_indexer(obs.burst_id)
    valid = np.isfinite(obs.power.to_numpy()) & (obs.power.to_numpy() > 0)
    sets = np.zeros(first.shape, dtype='uint64')
    recreated_count = np.zeros(first.shape, dtype='int16')
    recreated_first = np.full(first.shape, len(bursts), dtype='int16')
    key = (role_idx[valid], event_idx[valid], loc_idx[valid])
    np.bitwise_or.at(sets, key, np.left_shift(np.uint64(1), burst_idx[valid].astype('uint64')))
    np.add.at(recreated_count, key, 1)
    np.minimum.at(recreated_first, key, burst_idx[valid])
    recreated_first[recreated_count == 0] = -1
    np.testing.assert_array_equal(recreated_count, counts)
    np.testing.assert_array_equal(recreated_first, first)
    selected = valid & (burst_idx == first[role_idx, event_idx, loc_idx])
    np.testing.assert_array_equal(obs.power.to_numpy()[selected].astype('f4'),
                                 power[0, role_idx[selected], event_idx[selected], loc_idx[selected]])
    fixed = fixed_joint = owners = None
    if args.owners:
        owners = pd.read_csv(args.owners)
        assert not owners.point_id.duplicated().any() and set(owners.point_id) == set(points.point_id)
        owner_map = owners.set_index('point_id').owner_burst
        use = valid & obs.burst_id.eq(obs.point_id.map(owner_map)).to_numpy()
        fixed_power = np.full(first.shape, np.nan, dtype='f4')
        fixed_power[role_idx[use], event_idx[use], loc_idx[use]] = obs.power.to_numpy()[use]
        fixed = 10*np.log10(fixed_power.astype('f8'))
        fixed_joint = np.isfinite(fixed).all(axis=0) & common
        # Equality is tested, not assumed: the frozen spatial owner must preserve FIRST priority.
        same = np.broadcast_to(fixed_joint, first.shape)
        np.testing.assert_array_equal(fixed[same], values[0][same])
        pd.DataFrame(owners).to_csv(out/'frozen_owners.csv', index=False)
    metadata = dict(created_utc=datetime.now(timezone.utc).isoformat(),
                    inputs={str(p): sha(p) for p in [inp/'observations.parquet', inp/'weights.parquet',
                         previous/'event_arrays.npz', previous/'frozen_selected_pairs.csv', Path(__file__)]},
                    owner_sha256=sha(args.owners) if args.owners else None,
                    mapping='frozen production warp, including cross-UTM approximation',
                    scope='17MQV S1A 2017-2025; existing locations and frozen pairs')
    write(out/'execution_contract.json', metadata)
    metrics_rows, contribution_rows, support_rows, fixed_rows, event_rows = [], [], [], [], []
    max_baseline_error = 0.
    impossible = 0
    for (family, pair_name), group in pairs.groupby(['family', 'orbit_pair_id'], sort=False):
        p = group.iloc[0]
        lt, rt = int(p.left_relative_orbit), int(p.right_relative_orbit)
        static = locations['valid_'+TRACKS[lt]].to_numpy(bool) & locations['valid_'+TRACKS[rt]].to_numpy(bool)
        if family == 'nonshared_phase0':
            meta = points[points.track.eq(lt)].set_index('location_id').reindex(locations.location_id)
            domain = static & meta.is_original.to_numpy(bool)
            strata = meta.origin_stratum.to_numpy()
        else:
            domain = static
            a, b = (locations['january_sources_'+TRACKS[t]].to_numpy() for t in [lt, rt])
            strata = np.where((a >= 2) | (b >= 2), 'reference_overlap',
                              np.where((a == 1) & (b == 1), 'both_single', 'reference_missing'))
        li, ri = group.left_index.to_numpy(), group.right_index.to_numpy()
        base = common[li] & common[ri] & domain[None, :]
        shared = base & fixed_joint[li] & fixed_joint[ri] if fixed is not None else None
        annual = np.stack([base[group.same_year.to_numpy() & group.year.eq(y).to_numpy()].sum(axis=0) for y in YEARS])
        if fixed is not None:
            fixed_annual = np.stack([shared[group.same_year.to_numpy() & group.year.eq(y).to_numpy()].sum(axis=0) for y in YEARS])
            for j in np.flatnonzero(domain):
                support_rows.append(dict(location_id=locations.location_id.iloc[j], family=family,
                    pair=pair_name, stratum=strata[j], original_pairs=int(base[:, j].sum()),
                    fixed_pairs=int(shared[:, j].sum()), original_eligible_years=int((annual[:, j] >= 2).sum()),
                    fixed_eligible_years=int((fixed_annual[:, j] >= 2).sum())))
        for role, pol in enumerate(['vv', 'vh']):
            delta = values[:, role, li] - values[:, role, ri]
            if p.pair_type != 'ASC_DESC':
                delta = -delta
            base_metric = paired_metrics(delta, base)
            for arm_index, arm in enumerate(ARMS):
                old = original[(original.family == family) & (original.pair == pair_name) &
                               (original.role == pol) & (original.arm == arm)].set_index('location_id')
                for name in ['n_pairs', *METRICS]:
                    expected = old.reindex(locations.location_id)[name].to_numpy()[domain]
                    actual = base_metric[name][arm_index, domain]
                    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-9)
                    diff = np.abs(actual-expected)
                    if np.isfinite(diff).any():
                        max_baseline_error = max(max_baseline_error, float(np.nanmax(diff)))
            if family == 'nonshared_phase0':
                same_set = sets[role, li] == sets[role, ri]
                same_source = first[role, li] == first[role, ri]
                impossible += int((base & same_set & ~same_source).sum())
                masks = [base, base & same_set, base & ~same_set & same_source, base & ~same_set & ~same_source]
                np.testing.assert_array_equal(sum(m.astype(int) for m in masks[1:]), base.astype(int))
                for condition, mask in zip(CONDITIONS, masks):
                    result = paired_metrics(delta, mask)
                    for arm_index, arm in enumerate(ARMS):
                        for j in np.flatnonzero(domain):
                            metrics_rows.append(dict(location_id=locations.location_id.iloc[j], family=family,
                                pair=pair_name, stratum=strata[j], role=pol, arm=arm, condition=condition,
                                **{k: float(v[arm_index, j]) for k, v in result.items()}))
                    if condition != 'all':
                        n = base.sum(axis=0)
                        for arm_index, arm in enumerate(ARMS[1:], 1):
                            term = np.where(mask, np.abs(delta[arm_index])-np.abs(delta[0]), 0).sum(axis=0)
                            for j in np.flatnonzero(domain & (n >= 2)):
                                contribution_rows.append(dict(location_id=locations.location_id.iloc[j], pair=pair_name,
                                    stratum=strata[j], role=pol, arm=arm, condition=condition,
                                    n_all=int(n[j]), n_condition=int(mask[:, j].sum()), contribution_db=float(term[j]/n[j])))
            if fixed is not None:
                fixed_delta = fixed[role, li]-fixed[role, ri]
                if p.pair_type != 'ASC_DESC':
                    fixed_delta = -fixed_delta
                result = paired_metrics(np.concatenate([delta, fixed_delta[None]]), shared)
                for arm_index, arm in enumerate([*ARMS, 'FIXED']):
                    for j in np.flatnonzero(domain):
                        fixed_rows.append(dict(location_id=locations.location_id.iloc[j], family=family, pair=pair_name,
                            stratum=strata[j], role=pol, arm=arm, condition='fixed_common',
                            **{k: float(v[arm_index, j]) for k, v in result.items()}))
        print(pair_name, 'checked', flush=True)
    assert impossible == 0
    metrics = pd.DataFrame(metrics_rows)
    metrics.to_parquet(out/'source_metrics_by_point.parquet', index=False)
    summarize(metrics).to_csv(out/'source_condition_summary.csv', index=False)
    contrib = pd.DataFrame(contribution_rows)
    contrib.to_parquet(out/'source_A_contributions_by_point.parquet', index=False)
    pooled = pd.concat([contrib, contrib.assign(pair='ALL_WITHIN')], ignore_index=True)
    pooled.groupby(['pair','stratum','role','arm','condition'], sort=False).agg(
        eligible_points=('contribution_db','size'), point_pairs=('n_condition','sum'),
        contribution_db=('contribution_db','mean')).reset_index().to_csv(out/'source_A_contributions.csv', index=False)
    totals = contrib.groupby(['location_id','pair','stratum','role','arm']).contribution_db.sum()
    baseline = metrics[metrics.condition.eq('all')].set_index(['location_id','pair','stratum','role','arm'])
    for key, total in totals.items():
        np.testing.assert_allclose(total, baseline.loc[key,'mean_abs_diff']-
            baseline.loc[(*key[:-1], 'FIRST'),'mean_abs_diff'], atol=1e-12, rtol=0)
    if fixed is not None:
        fixed_metrics = pd.DataFrame(fixed_rows)
        fixed_metrics.to_parquet(out/'fixed_common_metrics_by_point.parquet', index=False)
        summarize(fixed_metrics).to_csv(out/'fixed_common_summary.csv', index=False)
        support = pd.DataFrame(support_rows)
        support.to_csv(out/'fixed_support_by_point.csv', index=False)
        pooled = pd.concat([support, support[support.family.eq('nonshared_phase0')].assign(pair='ALL_WITHIN')])
        summary = []
        for keys, part in pooled.groupby(['family','pair','stratum'], sort=False):
            row = dict(zip(['family','pair','stratum'], keys), points=len(part))
            for arm in ['original','fixed']:
                row.update({arm+'_pairs': int(part[arm+'_pairs'].sum()),
                    arm+'_eligible_points': int(part[arm+'_pairs'].ge(2).sum()),
                    arm+'_eligible_point_years': int(part[arm+'_eligible_years'].sum()),
                    arm+'_points_ge3years': int(part[arm+'_eligible_years'].ge(3).sum()),
                    arm+'_points_9years': int(part[arm+'_eligible_years'].eq(9).sum())})
            summary.append(row)
        pd.DataFrame(summary).to_csv(out/'fixed_support_summary.csv', index=False)
        for point in points[points.is_original & points.static_valid].itertuples():
            j = int(locations.index[locations.location_id.eq(point.location_id)][0])
            idx = events.index[events.platform.eq('Sentinel-1A') & events.relative_orbit.eq(point.track)].to_numpy()
            original_events, fixed_events = common[idx, j], fixed_joint[idx, j]
            event_rows.append(dict(point_id=point.point_id, location_id=point.location_id, track=point.track,
                stratum=point.origin_stratum, original_events=int(original_events.sum()), fixed_events=int(fixed_events.sum())))
        pd.DataFrame(event_rows).to_csv(out/'fixed_event_support.csv', index=False)
        np.savez_compressed(out/'source_trace_arrays.npz', candidate_sets=sets, first_source=first,
                            fixed_db=fixed, common=common, fixed_common=fixed_joint, burst_ids=bursts)
    write(out/'acceptance.json', dict(passed=True, source_stratification_complete=True,
        fixed_control_complete=fixed is not None, impossible_same_set_switch_pairs=impossible,
        candidate_count_and_FIRST_identity_exact=True, first_power_exact=True,
        previous_metrics_max_error_db=max_baseline_error,
        additive_A_decomposition_passed=True,
        fixed_equals_FIRST_on_common_events=True if fixed is not None else None,
        frozen_pairs=len(pairs), locations=len(locations), created_utc=datetime.now(timezone.utc).isoformat()))


def paired_metrics(delta, mask):
    clean = np.where(mask[None], delta, 0.)
    shape = (len(delta), delta.shape[-1])
    return metrics_from_moments(dict(n=np.broadcast_to(mask.sum(axis=0), shape),
        S=clean.sum(axis=1), U=np.abs(clean).sum(axis=1), Q=np.square(clean).sum(axis=1)))


def summarize(frame):
    within = frame[frame.family.eq('nonshared_phase0')].assign(pair='ALL_WITHIN')
    rows = []
    for keys, part in pd.concat([frame, within]).groupby(['family','pair','stratum','role','arm','condition'], sort=False):
        eligible = part[part.n_pairs >= 2]
        rows.append(dict(zip(['family','pair','stratum','role','arm','condition'], keys),
            points_with_pairs=int(part.n_pairs.gt(0).sum()), eligible_points=len(eligible),
            all_point_pairs=int(part.n_pairs.sum()), metric_point_pairs=int(eligible.n_pairs.sum()),
            **{name: float(eligible[name].mean()) for name in METRICS}))
    return pd.DataFrame(rows)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
