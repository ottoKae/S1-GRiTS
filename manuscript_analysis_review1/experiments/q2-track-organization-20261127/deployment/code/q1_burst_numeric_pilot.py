"""Read the frozen point pilot from native Zarr and reuse Q1 statistics."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import transform
import zarr
from q1_statistics import accumulate_pairs, metrics_from_moments, temporal_summary, YEARS


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--task',type=Path,required=True)
    p.add_argument('--raw',type=Path,required=True)
    p.add_argument('--inputs',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    contract=json.loads((a.inputs/'pilot_contract.json').read_text())
    audit=json.loads((a.task/'archive_acceptance.json').read_text())
    assert audit['passed'] and audit['completed_partitions']==contract['archive_expected_partitions']
    assert audit['completed_products']==contract['archive_expected_selected_products']
    for key,expected in [('source_manifest_sha256',contract['source_manifest_sha256']),
        ('index_sha256',contract['archive_index_sha256']),('audit_source_sha256',contract['archive_audit_source_sha256'])]:
        assert audit[key]==expected,key
    points=pd.read_csv(a.inputs/'Q1_pilot_30_points.csv')
    assert points.point_id.tolist()==contract['Q1_pilot_points']
    events=pd.read_csv(a.inputs/'event_array_map.csv').sort_values('event_array_index')
    pairs=pd.read_csv(a.inputs/'pairs.csv')
    track_columns=[name for name in points if name.startswith('valid_')]
    if track_columns:
        required={f'valid_{direction}{int(orbit):03d}' for row in pairs.itertuples()
            for direction,orbit in zip(row.pair_type.split('_'),[row.left_relative_orbit,row.right_relative_orbit])}
        assert required.issubset(track_columns),required-set(track_columns)
        assert points[sorted(required)].isin([True,False]).all().all(), 'track qualifications must be boolean'
    products=json.loads((a.task/'products.json').read_text())
    selected={}
    for prod in products:
        key=(prod['platform'],prod['burst_id'],prod['absolute_orbit'])
        rank=(prod['processing_date'] or '',prod['product_id'])
        if prod['selected'] and (key not in selected or rank>selected[key][0]):
            selected[key]=(rank,prod)
    chosen={v[1]['product_id'] for v in selected.values()}
    jobs=[];grids=set()
    by_partition={}
    for prod in products:
        if prod['selected']:
            by_partition.setdefault(prod['partition'],[]).append(prod)
    for key,group in sorted(by_partition.items()):
        group=sorted(group,key=lambda r:r['acquisition_utc'])
        ids,rr,cc=native_point_indices(points,contract['Q2_frame']['grid'],group[0]['grid'])
        if not len(ids):
            continue
        times=[i for i,r in enumerate(group) if r['product_id'] in chosen]
        if not times:
            continue
        check=group[0]['grid_id'] not in grids
        grids.add(group[0]['grid_id'])
        jobs.append((key,group,times,ids,rr,cc,points,a.raw,check))
    before=time.monotonic()
    records=[];checks=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i,(rows,check) in enumerate(pool.map(sample_partition,jobs),1):
            records.extend(rows);checks.append(check)
            if i%50==0:
                write(a.out/'progress.json',dict(stage='native_point_read',completed_partitions=i,total=len(jobs),
                    elapsed_seconds=time.monotonic()-before,utc=datetime.now(timezone.utc).isoformat()))
                print(json.dumps(dict(stage='native_point_read',completed=i,total=len(jobs))),flush=True)
    obs=pd.DataFrame(records)
    assert not obs.duplicated(['product_id','point_id','role']).any()
    obs.to_parquet(a.out/'native_observations.parquet',index=False)
    pd.DataFrame(checks).to_csv(a.out/'source_grid_checks.csv',index=False)
    obs['event_id']=obs.apply(lambda r:f'{r.platform}:{r.absolute_orbit}:{r.direction}:T{int(r.track):03d}',axis=1)
    valid=obs[np.isfinite(obs.power)&obs.power.gt(0)].sort_values('burst_id').drop_duplicates(['event_id','point_id','role'])
    valid.to_parquet(a.out/'selected_sources.parquet',index=False)
    values={}
    for role in ['vv','vh']:
        power=valid[valid.role.eq(role)].pivot(index='event_id',columns='point_id',values='power').reindex(index=events.event_id,columns=points.point_id)
        values[role]=10*np.log10(power.to_numpy(dtype=float))
    joint=np.isfinite(values['vv'])&np.isfinite(values['vh'])
    metrics=[];fold_checks=[]
    for (platform,pair_type,family,orbit_pair_id),part in pairs.groupby(['platform','pair_type','family','orbit_pair_id']):
        pair_valid=joint
        if track_columns:
            row=part.iloc[0]
            left_direction,right_direction=pair_type.split('_')
            left=points[f'valid_{left_direction}{int(row.left_relative_orbit):03d}'].to_numpy(dtype=bool)
            right=points[f'valid_{right_direction}{int(row.right_relative_orbit):03d}'].to_numpy(dtype=bool)
            pair_valid=joint & (left & right)[None,:]
        for role in ['vv','vh']:
            data=values[role]
            moments=accumulate_pairs(data,pair_valid,part)
            result=metrics_from_moments(moments['total'])
            temporal=temporal_summary(moments['annual'],moments['monthly'])
            li=part.left_index.to_numpy();ri=part.right_index.to_numpy()
            delta=data[li]-data[ri] if pair_type=='ASC_DESC' else data[ri]-data[li]
            delta=np.where(pair_valid[li]&pair_valid[ri],delta,np.nan)
            for j,point in enumerate(points.point_id):
                direct=delta[:,j];direct=direct[np.isfinite(direct)]
                assert len(direct)==result['n_pairs'][j]
                if len(direct)>=2:
                    np.testing.assert_allclose([result['mean_diff'][j],result['mean_abs_diff'][j],result['RMSD'][j]],
                        [direct.mean(),np.abs(direct).mean(),np.sqrt(np.mean(direct**2))],atol=1e-9,rtol=0)
                metrics.append(dict(point_id=point,platform=platform,pair_type=pair_type,family=family,orbit_pair_id=orbit_pair_id,role=role,
                    **{k:float(v[j]) for k,v in result.items()},loyo_folds=int(temporal['loyo_n_folds'][j]),
                    loyo_mean_gain=float(temporal['loyo_mean_gain'][j])))
                for y,year in enumerate(YEARS):
                    if not temporal['loyo_eligible'][y,j]:
                        continue
                    eligible_years=YEARS[temporal['annual_qualified'][:,j]]
                    test=delta[(part.same_year & part.year.eq(year)).to_numpy(),j]
                    train=delta[(part.same_year & part.year.isin(eligible_years) & part.year.ne(year)).to_numpy(),j]
                    test=test[np.isfinite(test)];train=train[np.isfinite(train)]
                    expected=np.sqrt(np.mean(test**2))-np.sqrt(np.mean((test-train.mean())**2))
                    error=abs(expected-temporal['loyo_G'][y,j])
                    assert error<1e-9
                    fold_checks.append(dict(point_id=point,platform=platform,pair_type=pair_type,family=family,orbit_pair_id=orbit_pair_id,role=role,year=int(year),error_db=float(error)))
    pd.DataFrame(metrics).to_parquet(a.out/'metrics.parquet',index=False)
    pd.DataFrame(fold_checks).to_csv(a.out/'independent_loyo_checks.csv',index=False)
    obs.assign(year=obs.acquisition_utc.str[:4]).groupby(['year','platform','direction','role']).agg(
        products=('product_id','nunique'),point_reads=('point_id','size'),finite_positive=('power',lambda s:int((np.isfinite(s)&s.gt(0)).sum()))).reset_index().to_csv(a.out/'full_period_support.csv',index=False)
    receipt=dict(passed=True,stage='Q1_native_read_and_frozen_pair_numeric_pilot',points=len(points),
        source_partitions=len(jobs),source_rows=len(obs),COG_checked_grids=sum(c['COG_checked'] for c in checks),
        independent_LOYO_checks=len(fold_checks),max_LOYO_error_db=max((r['error_db'] for r in fold_checks),default=0),
        elapsed_seconds=time.monotonic()-before,source_policy='latest processing date per platform/burst/physical orbit, then first finite positive burst in lexicographic order per role',
        primary_validity='joint finite VV/VH for frozen-pair Q1; frozen left/right track qualification intersection when supplied; single-polarization source support retained separately',
        historical_pixel_owner_reconstructed=False,full_stage_gate_passed=False,
        remaining=['full-block adapter parity and measured full-resolution resource budget','Q2 native U/J/S pilot'],
        archive_acceptance_sha256=digest(a.task/'archive_acceptance.json'),
        input_sha256={p.name:digest(p) for p in a.inputs.iterdir() if p.is_file()},
        driver_sha256=digest(Path(__file__)),statistics_sha256=digest(Path(__file__).with_name('q1_statistics.py')),
        created_utc=datetime.now(timezone.utc).isoformat())
    write(a.out/'Q1_numeric_pilot_acceptance.json',receipt)
    print(json.dumps(receipt),flush=True)


def native_point_indices(points,target_grid,native_grid):
    """Map target pixel centres to their containing native pixels."""
    target_crs=rasterio.crs.CRS.from_user_input(target_grid['crs'])
    native_crs=rasterio.crs.CRS.from_user_input(native_grid['crs'])
    x,y=points.x.to_numpy(),points.y.to_numpy()
    if target_crs!=native_crs:
        x,y=transform(target_crs,native_crs,x,y)
        x,y=np.asarray(x),np.asarray(y)
    native_tf=rasterio.Affine(*native_grid['transform'][:6])
    col,row=~native_tf*(x,y)
    rr,cc=np.floor(row).astype(int),np.floor(col).astype(int)
    inside=(rr>=0)&(rr<native_grid['height'])&(cc>=0)&(cc<native_grid['width'])
    ids=np.flatnonzero(inside)
    target_tf=rasterio.Affine(*target_grid['transform'][:6])
    offset=~native_tf*(target_tf.c,target_tf.f)
    aligned=(target_crs==native_crs and
        np.allclose([native_tf.a,native_tf.b,native_tf.d,native_tf.e],
                    [target_tf.a,target_tf.b,target_tf.d,target_tf.e],atol=1e-9,rtol=0) and
        np.allclose(offset,np.round(offset),atol=1e-7,rtol=0))
    if aligned:
        centre_x,centre_y=native_tf*(cc[inside]+.5,rr[inside]+.5)
        np.testing.assert_allclose(centre_x,x[inside],atol=1e-7,rtol=0)
        np.testing.assert_allclose(centre_y,y[inside],atol=1e-7,rtol=0)
    return ids,rr[inside],cc[inside]


def sample_partition(job):
    key,products,times,ids,rr,cc,points,raw,check=job
    store=zarr.open_group(str(raw/'burst_zarr'/key),mode='r')
    assert store['product_id'][:].tolist()==[p['product_id'] for p in products]
    records=[]
    for role in ['vv','vh']:
        if role in store:
            values=store[role].vindex[np.repeat(times,len(ids)),np.tile(rr,len(times)),np.tile(cc,len(times))].reshape(len(times),len(ids))
        else:
            values=np.full((len(times),len(ids)),np.nan,dtype='float32')
        if check and role in products[times[0]]['roles']:
            with rasterio.open(raw/products[times[0]]['roles'][role]['relative_path']) as ds:
                expected=ds.read(1)[rr,cc]
            np.testing.assert_array_equal(values[0],expected)
        for t,index in enumerate(times):
            p=products[index]
            for j,point_index in enumerate(ids):
                value=float(values[t,j]) if role in p['roles'] else float('nan')
                records.append(dict(point_id=points.point_id.iloc[point_index],role=role,power=value,
                    **{k:p[k] for k in ['product_id','burst_id','platform','absolute_orbit','direction','track','pge','acquisition_utc']}))
    return records,dict(partition=key,products=len(times),points=len(ids),COG_checked=check,grid_id=products[0]['grid_id'])


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n')


if __name__=='__main__':
    main()
