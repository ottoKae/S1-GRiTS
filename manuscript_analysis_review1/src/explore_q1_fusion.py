"""Event-level fusion sensitivity using frozen Q1 pairs and existing statistics."""
import argparse
from contextlib import redirect_stdout
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd
from rasterio import Affine

from q1_pairing import direct_loyo_check
from q1_statistics import YEARS, accumulate_pairs, metrics_from_moments, temporal_summary
from q3_official_strategy import load_official, official_from_aligned

ARMS = ['FIRST', 'MEAN', 'LOOKS']
ROLES = ['vv', 'vh']
TRACKS = {18: 'ASC018', 120: 'ASC120', 40: 'DESC040', 142: 'DESC142'}
OFFICIAL_SHA = '3662754ca29cbe02d744f9b3c2ea1f2423d21987e17d0d142d6d4fbe690e6947'
CONTRASTS = [('MEAN', 'FIRST'), ('LOOKS', 'FIRST'), ('LOOKS', 'MEAN')]


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--official', type=Path, help='Path to the frozen OPERA mosaic module; overrides only its runtime location')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    root, out = args.input, args.out
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    acceptance = json.loads((root/'input_acceptance.json').read_text())
    assert acceptance['passed']
    for name, expected in acceptance['inputs_sha256'].items():
        assert sha(root/name) == expected, name
    runtime = json.loads((root/'runtime.json').read_text())
    if args.official is not None:
        runtime['official'] = str(args.official)
    points = pd.read_csv(root/'points.csv')
    points['stratum'] = points.origin_stratum
    locations = pd.read_csv(root/'locations.csv')
    events = pd.read_csv(root/'events.csv').sort_values('event_array_index')
    pairs = pd.read_csv(root/'pairs.csv')
    strict_same_direction_pairs = int((pairs.platform.eq('Sentinel-1A') & pairs.family.eq('same_direction_cross')).sum())
    assert len(locations) == 386 and not locations.duplicated(['row','col']).any()
    assert np.array_equal(events.event_array_index, np.arange(len(events)))
    assert points.groupby('location_id').track.nunique().eq(4).all()
    pairs = pairs[pairs.platform.eq('Sentinel-1A') &
        (pairs.family.isin(['nonshared_phase0', 'cross']) |
         (pairs.family.eq('aux_4_6d') & pairs.pair_type.isin(['ASC_ASC','DESC_DESC'])))].copy()
    for _, group in pairs.groupby(['family','orbit_pair_id']):
        assert not pd.concat([group.left_event_id,group.right_event_id]).duplicated().any()
    pairs.to_csv(out/'frozen_selected_pairs.csv', index=False)
    write(out/'contract.json', dict(scope='independent exploratory Q1 fusion sensitivity',
        input_acceptance_sha256=sha(root/'input_acceptance.json'), arms=ARMS,
        years=YEARS.tolist(), platform='Sentinel-1A', locations=len(locations),
        support='frozen static pair intersection; VV/VH joint; all arms valid; complete positive looks for every valid dynamic candidate',
        within_selection='original point-track membership; original reference strata',
        cross_selection='same location; reference overlap in either paired track, both single, or reference missing',
        averaging='equal eligible points within each declared group',
        strict_same_direction_48h_pairs=strict_same_direction_pairs,
        official_sha256=OFFICIAL_SHA,
        code_sha256={name:sha(Path(__file__).with_name(name)) for name in
            ['explore_q1_fusion.py','q1_statistics.py','q1_pairing.py','e1_preflight.py','q3_official_strategy.py','q3_rtc_benchmark.py']},
        created_utc=datetime.now(timezone.utc).isoformat()))
    power, counts, weighted, owners, burst_ids, numeric_checks = compose(root, runtime, points, locations, events)
    np.savez_compressed(out/'event_arrays.npz', power=power, sources=counts,
                        weighted_sources=weighted, first_source=owners, burst_ids=burst_ids)
    positive = np.isfinite(power) & (power > 0)
    values = np.full(power.shape, np.nan, dtype='f8')
    np.log10(power.astype(np.float64), out=values, where=positive)
    values *= 10
    raw_joint = positive.all(axis=1)
    shared = raw_joint.all(axis=0) & (counts == weighted).all(axis=0) & (counts > 0).all(axis=0)
    support, numeric = [], []
    for track, name in TRACKS.items():
        event_index = events.index[events.platform.eq('Sentinel-1A') & events.relative_orbit.eq(track)].to_numpy()
        meta = points[points.track.eq(track)].set_index('location_id').reindex(locations.location_id)
        static = locations['valid_'+name].to_numpy(bool)
        for j, location in enumerate(locations.location_id):
            common = shared[event_index,j] & static[j]
            owner = owners[0,event_index,j][common]
            support.append(dict(location_id=location, track=track, stratum=meta.iloc[j].stratum,
                is_original=bool(meta.iloc[j].is_original), static_valid=bool(static[j]),
                frozen_events=len(event_index), first_joint=int(raw_joint[0,event_index,j].sum()),
                mean_joint=int(raw_joint[1,event_index,j].sum()), looks_joint=int(raw_joint[2,event_index,j].sum()),
                all_arm_joint=int(raw_joint[:,event_index,j].all(axis=0).sum()),
                missing_weight_events=int(((counts[:,event_index,j] > weighted[:,event_index,j]).any(axis=0)).sum()),
                common_events=int(common.sum()), vv_overlap_events=int((common & (counts[0,event_index,j]>=2)).sum()),
                vv_first_source_switches=int((owner[1:] != owner[:-1]).sum())))
            if not meta.iloc[j].is_original or not static[j]:
                continue
            for scope in ['all_common','event_overlap']:
                for role_index, role in enumerate(ROLES):
                    keep = common & ((counts[role_index,event_index,j]>=2) if scope=='event_overlap' else True)
                    for left,right in CONTRASTS:
                        difference = values[ARMS.index(left),role_index,event_index,j] - values[ARMS.index(right),role_index,event_index,j]
                        numeric.append(dict(location_id=location,track=track,stratum=meta.iloc[j].stratum,
                            role=role,scope=scope,contrast=left+'-'+right,**describe(difference[keep])))
    pd.DataFrame(support).to_csv(out/'event_support.csv', index=False)
    numeric = pd.DataFrame(numeric)
    numeric.to_csv(out/'event_numeric_by_point.csv', index=False)
    numeric_summary = []
    for labels, part in numeric.groupby(['track','stratum','role','scope','contrast']):
        use = part[part['n']>0]
        numeric_summary.append(dict(zip(['track','stratum','role','scope','contrast'],labels),
            eligible_points=len(use),point_events=int(use['n'].sum()),
            **{name:float(use[name].mean()) for name in ['mean_db','mean_abs_db','fraction_gt1']},
            mean_point_p95_abs_db=float(use.p95_abs_db.mean()),
            max_abs_db=float(use.max_abs_db.max())))
    pd.DataFrame(numeric_summary).to_csv(out/'event_numeric_summary.csv',index=False)
    metric_rows, annual_rows, checks = [], [], []
    for (family,pair_name), group in pairs.groupby(['family','orbit_pair_id'],sort=False):
        first = group.iloc[0]
        left_track,right_track = int(first.left_relative_orbit),int(first.right_relative_orbit)
        static = locations['valid_'+TRACKS[left_track]].to_numpy(bool) & locations['valid_'+TRACKS[right_track]].to_numpy(bool)
        if family=='nonshared_phase0':
            meta = points[points.track.eq(left_track)].set_index('location_id').reindex(locations.location_id)
            selected = meta.is_original.to_numpy(bool)
            strata = meta.stratum.to_numpy()
        else:
            selected = np.ones(len(locations),dtype=bool)
            a = locations['january_sources_'+TRACKS[left_track]].to_numpy()
            b = locations['january_sources_'+TRACKS[right_track]].to_numpy()
            strata = np.where((a>=2)|(b>=2),'reference_overlap',
                             np.where((a==1)&(b==1),'both_single','reference_missing'))
        domain = static & selected
        valid = shared & domain[None,:]
        expected_n = expected_folds = None
        for arm_index,arm in enumerate(ARMS):
            for role_index,role in enumerate(ROLES):
                data = values[arm_index,role_index]
                moments = accumulate_pairs(data,valid,group)
                metrics = metrics_from_moments(moments['total'])
                temporal = temporal_summary(moments['annual'],moments['monthly'])
                if expected_n is None:
                    expected_n,expected_folds = metrics['n_pairs'].copy(),temporal['loyo_eligible'].copy()
                np.testing.assert_array_equal(metrics['n_pairs'],expected_n)
                np.testing.assert_array_equal(temporal['loyo_eligible'],expected_folds)
                check = direct_loyo_check(data,valid,group,temporal)
                assert check['max_absolute_error'] < 1e-9
                li,ri = group.left_index.to_numpy(),group.right_index.to_numpy()
                delta = data[li]-data[ri] if first.pair_type=='ASC_DESC' else data[ri]-data[li]
                delta = np.where(valid[li]&valid[ri],delta,np.nan)
                for j,location in enumerate(locations.location_id):
                    if not selected[j]:
                        continue
                    observed = delta[:,j][np.isfinite(delta[:,j])]
                    assert len(observed) == metrics['n_pairs'][j]
                    if len(observed)>=2:
                        np.testing.assert_allclose([metrics[k][j] for k in ['mean_diff','mean_abs_diff','SD_delta','RMSD']],
                            [observed.mean(),np.abs(observed).mean(),observed.std(ddof=1),np.sqrt(np.mean(observed**2))],atol=1e-9,rtol=0)
                    tags = dict(location_id=location,family=family,pair=pair_name,role=role,arm=arm,
                                stratum=strata[j],static_valid=bool(static[j]))
                    folds = temporal['loyo_eligible'][:,j]
                    metric_rows.append(dict(**tags,**{k:float(v[j]) for k,v in metrics.items()},
                        loyo_folds=int(folds.sum()),loyo_gain=float(temporal['loyo_mean_gain'][j]),
                        loyo_raw=float(temporal['loyo_R0'][folds,j].mean()) if folds.any() else np.nan,
                        loyo_residual=float(temporal['loyo_R1'][folds,j].mean()) if folds.any() else np.nan))
                    for y,year in enumerate(YEARS):
                        annual_rows.append(dict(**tags,year=int(year),n_pairs=int(temporal['annual_n_pairs'][y,j]),
                            mean_diff=float(temporal['annual_mean_diff'][y,j]),loyo_eligible=bool(folds[y]),
                            train_offset=float(temporal['loyo_train_bias'][y,j]),
                            raw_rmsd=float(temporal['loyo_R0'][y,j]),residual_rmsd=float(temporal['loyo_R1'][y,j]),
                            gain=float(temporal['loyo_G'][y,j])))
                checks.append(dict(family=family,pair=pair_name,arm=arm,role=role,**check))
        print(f'{pair_name} {family}: six metric and LOYO checks passed',flush=True)
    metrics = pd.DataFrame(metric_rows)
    metrics.to_parquet(out/'q1_metrics_by_point.parquet',index=False)
    metrics.to_csv(out/'q1_metrics_by_point.csv',index=False)
    pd.DataFrame(annual_rows).to_parquet(out/'q1_annual_by_point.parquet',index=False)
    pd.DataFrame(checks).to_csv(out/'q1_checks.csv',index=False)
    summarize_q1(metrics,out)
    write(out/'acceptance.json',dict(passed=True,locations=len(locations),pairs=len(pairs),
        event_composition_checks=numeric_checks,q1_checks=len(checks),
        max_loyo_error_db=max(row['max_absolute_error'] for row in checks),
        common_pair_support_identical=True,elapsed_seconds=time.monotonic()-started,
        created_utc=datetime.now(timezone.utc).isoformat()))
    print((out/'acceptance.json').read_text(),flush=True)


def compose(root,runtime,points,locations,events):
    official = load_official(runtime['official'],OFFICIAL_SHA)
    obs = pd.read_parquet(root/'observations.parquet').merge(pd.read_parquet(root/'weights.parquet'),
        on=['point_id','burst_id'],validate='many_to_one').merge(points[['point_id','location_id']],on='point_id',validate='many_to_one')
    obs.loc[~np.isfinite(obs.power)|obs.power.le(0),'power'] = np.nan
    shape = (2,len(events),len(locations))
    output = np.full((3,*shape),np.nan,dtype='f4')
    counts,weighted = np.zeros(shape,dtype='i2'),np.zeros(shape,dtype='i2')
    owners = np.full(shape,-1,dtype='i2')
    burst_ids = np.asarray(sorted(obs.burst_id.unique()))
    burst_lookup = {b:i for i,b in enumerate(burst_ids)}
    tf = Affine(30,0,699960,0,-30,10000020)
    grid = dict(crs='EPSG:32717',transform=list(tf)[:6],height=1,width=len(locations))
    metrics = dict(prepared_input_bytes=0,official_calls=0,source_counts=[],official_mosaic_s=0.,adapter_s=0.)
    event_lookup = {(int(e.relative_orbit),int(e.event_id.split(':')[1])):e.event_array_index
                    for e in events.itertuples() if e.platform=='Sentinel-1A'}
    checks = 0
    for (track,orbit),event in obs.groupby(['track','absolute_orbit'],sort=True):
        if (track,orbit) not in event_lookup:
            continue
        index = event_lookup[track,orbit]
        bursts = sorted(event.burst_id.unique())
        for role_index,role in enumerate(ROLES):
            rows = event[event.role.eq(role)]
            power = rows.pivot(index='burst_id',columns='location_id',values='power').reindex(index=bursts,columns=locations.location_id).to_numpy(dtype='f4')
            looks = rows.pivot(index='burst_id',columns='location_id',values='looks').reindex(index=bursts,columns=locations.location_id).to_numpy(dtype='f4')
            valid = np.isfinite(power)
            n = valid.sum(axis=0)
            k = (valid & np.isfinite(looks) & (looks>0)).sum(axis=0)
            counts[role_index,index],weighted[role_index,index] = n,k
            for a,arm in enumerate(ARMS):
                candidates = [(p[None,:].copy(),w[None,:].copy() if arm=='LOOKS' else None,tf) for p,w in zip(power,looks)]
                with redirect_stdout(io.StringIO()):
                    output[a,role_index,index] = official_from_aligned(official,candidates,grid,'first' if arm=='FIRST' else 'average',metrics)[0]
            has = n>0
            first = valid.argmax(axis=0)
            owners[role_index,index,has] = np.asarray([burst_lookup[b] for b in bursts])[first[has]]
            np.testing.assert_array_equal(output[0,role_index,index,has],power[first[has],np.flatnonzero(has)])
            np.testing.assert_allclose(output[1,role_index,index,has],np.nansum(power,axis=0)[has]/n[has],rtol=2e-6,atol=1e-8)
            complete = has & (n==k)
            numerator = np.sum(np.where(valid,power*looks,0),axis=0)
            denominator = np.sum(np.where(valid,looks,0),axis=0)
            np.testing.assert_allclose(output[2,role_index,index,complete],numerator[complete]/denominator[complete],rtol=2e-6,atol=1e-8)
            single = complete & (n==1)
            np.testing.assert_allclose(output[:,role_index,index,single],np.broadcast_to(output[0,role_index,index,single],(3,int(single.sum()))),rtol=2e-6,atol=1e-8)
            checks += 1
        if index % 100 == 0:
            print(f'composed frozen event index {index}',flush=True)
    return output,counts,weighted,owners,burst_ids,checks


def summarize_q1(metrics,out):
    names = ['mean_diff','abs_mean_diff','mean_abs_diff','SD_delta','RMSD','loyo_gain','loyo_raw','loyo_residual']
    keys = ['family','pair','stratum','role']
    rows,contrasts = [],[]
    for labels,part in metrics.groupby(keys,sort=False):
        for arm in ARMS:
            values = part[part.arm.eq(arm)]
            use = values[values.n_pairs>=2]
            rows.append(dict(zip(keys,labels),arm=arm,sampled_points=len(values),eligible_points=len(use),
                point_pairs=int(use.n_pairs.sum()),loyo_points=int(use.loyo_folds.gt(0).sum()),
                **{name:float(use[name].mean()) for name in names}))
        for left,right in CONTRASTS:
            a = part[part.arm.eq(left)].set_index('location_id')
            b = part[part.arm.eq(right)].set_index('location_id').reindex(a.index)
            np.testing.assert_array_equal(a.n_pairs,b.n_pairs)
            for name in names:
                diff = a[name]-b[name]
                finite = diff[np.isfinite(diff)].to_numpy()
                contrasts.append(dict(zip(keys,labels),contrast=left+'-'+right,metric=name,**describe(finite)))
    pd.DataFrame(rows).to_csv(out/'q1_summary.csv',index=False)
    pd.DataFrame(contrasts).to_csv(out/'q1_strategy_changes.csv',index=False)


def describe(values):
    if not len(values):
        return dict(n=0,mean_db=np.nan,mean_abs_db=np.nan,p95_abs_db=np.nan,max_abs_db=np.nan,fraction_gt1=np.nan)
    absolute = np.abs(values)
    return dict(n=len(values),mean_db=float(values.mean()),mean_abs_db=float(absolute.mean()),
                p95_abs_db=float(np.quantile(absolute,.95)),max_abs_db=float(absolute.max()),fraction_gt1=float((absolute>1).mean()))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path,value):
    path.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
