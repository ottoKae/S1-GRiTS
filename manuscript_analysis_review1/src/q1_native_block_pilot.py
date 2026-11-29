"""Adapt native burst slices to the frozen Q1 grid; benchmark two whole blocks."""
import argparse
from functools import partial
import gc
import hashlib
import json
from pathlib import Path
import time
import numpy as np
import pandas as pd
from rasterio.warp import transform
import zarr
from q1_burst_numeric_pilot import digest, write
from q1_pairing import PAIR_GROUP_COLUMNS
from q1_statistics import accumulate_pairs, metrics_from_moments, temporal_summary


def main():
    p=argparse.ArgumentParser()
    for name in ['archive','raw','pilot','planning','out']:
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--workers',type=int,choices=[1,2],required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    contract=json.loads((a.planning/'pilot_contract.json').read_text())
    audit=json.loads((a.archive/'archive_acceptance.json').read_text())
    assert audit['passed'] and audit['index_sha256']==contract['archive_index_sha256']
    prior=json.loads((a.pilot/'Q1_numeric_pilot_acceptance.json').read_text())
    assert prior['passed'] and digest(Path(__file__).with_name('q1_statistics.py'))==prior['statistics_sha256']
    events=pd.read_csv(a.pilot/'inputs/event_array_map.csv').sort_values('event_array_index')
    points=pd.read_csv(a.pilot/'inputs/Q1_pilot_30_points.csv')
    pairs=pd.read_csv(a.pilot/'inputs/pairs.csv')
    products=json.loads((a.archive/'products.json').read_text())
    plan=make_plan(products,events)
    blocks=list(dict.fromkeys((int(r.row)//512,int(r.col)//512) for r in points.itertuples()))[:2]
    write(a.out/'block_contract.json',dict(blocks=blocks,selection='first two distinct blocks in frozen 30-point draw order',
        workers=a.workers,source_policy=prior['source_policy'],grid=contract['Q2_frame']['grid'],
        archive_receipt_sha256=digest(a.archive/'archive_acceptance.json'),
        point_receipt_sha256=digest(a.pilot/'Q1_numeric_pilot_acceptance.json'),
        driver_sha256=digest(Path(__file__)),statistics_sha256=prior['statistics_sha256'],
        mask_scope='all pixels in two fixed target-grid blocks; original Q1 static frame required at full run'))
    context=dict(raw=a.raw,plan=plan,events=events,pairs=pairs,points=points,
                 point_metrics=pd.read_parquet(a.pilot/'metrics.parquet'),
                 point_sources=pd.read_parquet(a.pilot/'selected_sources.parquet'),
                 grid=contract['Q2_frame']['grid'],out=a.out)
    start=time.monotonic()
    # Process workers isolate large block arrays and measure actual per-worker RSS.
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        receipts=list(pool.map(partial(compute_block,context=context),blocks))
    elapsed=time.monotonic()-start
    write(a.out/'block_pilot_receipt.json',dict(passed=True,blocks=receipts,workers=a.workers,
        elapsed_seconds=elapsed,estimated_64_block_hours=elapsed/len(blocks)*64/3600,
        estimate_limit='two northern blocks only; source coverage/cache/content vary across tile',
        full_stage_gate_passed=False,driver_sha256=digest(Path(__file__))))


def make_plan(products,events):
    event_index={r.event_id:int(r.event_array_index) for r in events.itertuples()}
    selected={}
    by_partition={}
    for prod in products:
        if prod['selected']:
            by_partition.setdefault(prod['partition'],[]).append(prod)
            key=(prod['platform'],prod['burst_id'],prod['absolute_orbit'])
            rank=(prod['processing_date'] or '',prod['product_id'])
            if key not in selected or rank>selected[key][0]:
                selected[key]=(rank,prod['product_id'])
    chosen={v[1] for v in selected.values()}
    jobs=[]
    for partition,group in by_partition.items():
        group=sorted(group,key=lambda p:p['acquisition_utc'])
        entries=[]
        for t,prod in enumerate(group):
            event=f"{prod['platform']}:{prod['absolute_orbit']}:{prod['direction']}:T{int(prod['track']):03d}"
            if prod['product_id'] in chosen and event in event_index:
                entries.append((t,event_index[event],prod['roles']))
        if entries:
            jobs.append(dict(partition=partition,grid=group[0]['grid'],burst_id=group[0]['burst_id'],entries=entries))
    return sorted(jobs,key=lambda j:(j['burst_id'],j['partition']))


def read_block(raw,plan,grid,block,n_events):
    cy,cx=block
    height=min(512,grid['shape'][0]-cy*512);width=min(512,grid['shape'][1]-cx*512)
    data={r:np.full((n_events,height,width),np.nan,dtype='float32') for r in ['vv','vh']}
    reads=0
    mappings={}
    for job in plan:
        g=job['grid'];tf=g['transform']
        key=(g['crs'],tuple(tf),g['height'],g['width'])
        if key not in mappings:
            mappings[key]=block_mapping(g,grid,block,height,width)
        mapping=mappings[key]
        if mapping is None:
            continue
        r0,r1,c0,c1=mapping['window']
        store=zarr.open_group(str(raw/'burst_zarr'/job['partition']),mode='r')
        for t,event,roles in job['entries']:
            for role in ['vv','vh']:
                if role not in roles:
                    continue
                value=store[role][t,r0:r1,c0:c1]
                target_view=data[role][event]
                if 'source_rows' in mapping:
                    value=value[mapping['source_rows'],mapping['source_cols']]
                    target_view=target_view.ravel()[mapping['target_indices']]
                else:
                    target_view=target_view[mapping['target_rows'],mapping['target_cols']]
                take=~np.isfinite(target_view)&np.isfinite(value)&(value>0)
                if 'source_rows' in mapping:
                    data[role][event].ravel()[mapping['target_indices'][take]]=value[take]
                else:
                    target_view[take]=value[take]
                reads+=1
    return {k:v.reshape(n_events,-1) for k,v in data.items()},dict(shape=[height,width],source_slices=reads)


def block_mapping(source,grid,block,height,width):
    """Map target pixel centres to native nearest neighbours without resampling the archive."""
    cy,cx=block
    tf,target=source['transform'],grid['transform']
    row=(target[5]+cy*512*target[4]-tf[5])/tf[4]
    col=(target[2]+cx*512*target[0]-tf[2])/tf[0]
    aligned=(source['crs']==grid['crs'] and tf[0]==target[0] and tf[4]==target[4]
             and abs(row-round(row))<1e-7 and abs(col-round(col))<1e-7)
    if aligned:
        row,col=round(row),round(col)
        r0,c0=max(row,0),max(col,0)
        r1,c1=min(row+height,source['height']),min(col+width,source['width'])
        if r1<=r0 or c1<=c0:
            return None
        return dict(window=(r0,r1,c0,c1),target_rows=slice(r0-row,r1-row),target_cols=slice(c0-col,c1-col))
    xx,yy=np.meshgrid(target[2]+(cx*512+np.arange(width)+.5)*target[0],
                      target[5]+(cy*512+np.arange(height)+.5)*target[4])
    if source['crs']!=grid['crs']:
        xx,yy=transform(grid['crs'],source['crs'],xx.ravel(),yy.ravel())
    rr=np.floor((np.asarray(yy).ravel()-tf[5])/tf[4]).astype('int32')
    cc=np.floor((np.asarray(xx).ravel()-tf[2])/tf[0]).astype('int32')
    inside=(rr>=0)&(rr<source['height'])&(cc>=0)&(cc<source['width'])
    if not inside.any():
        return None
    rr,cc=rr[inside],cc[inside]
    r0,r1,c0,c1=int(rr.min()),int(rr.max())+1,int(cc.min()),int(cc.max())+1
    return dict(window=(r0,r1,c0,c1),source_rows=rr-r0,source_cols=cc-c0,
                target_indices=np.flatnonzero(inside).astype('int32'))


def compute_block(block,context):
    import resource
    c=context;cy,cx=block
    folder=c['out']/f'y{cy}_x{cx}'
    folder.mkdir(exist_ok=True)
    started=time.monotonic()
    power,receipt=read_block(c['raw'],c['plan'],c['grid'],block,len(c['events']))
    receipt['read_seconds']=time.monotonic()-started
    points=c['points'][(c['points'].row//512==cy)&(c['points'].col//512==cx)]
    indices=((points.row-cy*512)*receipt['shape'][1]+points.col-cx*512).to_numpy(int)
    for role in ['vv','vh']:
        sources=c['point_sources'].query('role==@role')
        expected=sources.pivot(index='event_id',columns='point_id',values='power').reindex(
            index=c['events'].event_id,columns=points.point_id).to_numpy(dtype='float32')
        np.testing.assert_array_equal(power[role][:,indices],expected)
    values={k:10*np.log10(v.astype(float)) for k,v in power.items()}
    del power
    valid=np.isfinite(values['vv'])&np.isfinite(values['vh'])
    if 'static_frame' in c:
        frame=np.load(c['static_frame'],mmap_mode='r')
        height,width=receipt['shape']
        mask=frame[cy*512:cy*512+height,cx*512:cx*512+width].ravel().astype(bool)
        valid &= mask[None,:]
        receipt['static_frame_pixels']=int(mask.sum())
    summary=[];checks=0
    track_frames={key:np.load(path,mmap_mode='r') for key,path in c.get('track_frames',{}).items()}
    split_names=c['pairs'].groupby(['platform','pair_type','family']).orbit_pair_id.nunique().gt(1).any()
    for (platform,pair_type,family,orbit_pair),part in c['pairs'].groupby(PAIR_GROUP_COLUMNS):
        pair_valid=valid
        if track_frames:
            left,right=pair_type.split('_')
            a=track_frames[f'{left}{int(part.left_relative_orbit.iloc[0]):03d}']
            b=track_frames[f'{right}{int(part.right_relative_orbit.iloc[0]):03d}']
            height,width=receipt['shape']
            region=np.s_[cy*512:cy*512+height,cx*512:cx*512+width]
            pair_valid=valid & (a[region]&b[region]).ravel()[None,:]
        for role,value in values.items():
            moments=accumulate_pairs(value,pair_valid,part)
            metrics=metrics_from_moments(moments['total'])
            temporal=temporal_summary(moments['annual'],moments['monthly'])
            expected=c['point_metrics'].query('platform==@platform and pair_type==@pair_type and family==@family and role==@role')
            if 'orbit_pair_id' in expected:
                expected=expected[expected.orbit_pair_id.eq(orbit_pair)]
            else:
                assert not split_names, 'Multiple track pairs require track-specific point references'
            expected=expected.set_index('point_id').loc[points.point_id]
            for name,array in metrics.items():
                np.testing.assert_allclose(array[indices],expected[name],atol=1e-9,rtol=0,equal_nan=True)
                checks+=len(indices)
            np.testing.assert_allclose(temporal['loyo_mean_gain'][indices],expected.loyo_mean_gain,atol=1e-9,rtol=0,equal_nan=True)
            payload={**metrics,**{f'annual_{k}':v for k,v in moments['annual'].items()},
                     'loyo_mean_gain':temporal['loyo_mean_gain'],'loyo_n_folds':temporal['loyo_n_folds']}
            name=f'{platform}_{pair_type}_{family}_{orbit_pair}_{role}' if split_names else f'{platform}_{pair_type}_{family}_{role}'
            np.savez_compressed(folder/(name+'.npz'),**payload)
            checksum=hashlib.sha256()
            for key in sorted(payload):
                array=np.ascontiguousarray(payload[key]).copy()
                if np.issubdtype(array.dtype,np.floating):
                    array[np.isnan(array)]=np.nan
                checksum.update(key.encode());checksum.update(array.tobytes())
            summary.append(dict(platform=platform,pair_type=pair_type,family=family,orbit_pair_id=orbit_pair,role=role,
                qualified_pixels=int((metrics['n_pairs']>=2).sum()),array_sha256=checksum.hexdigest()))
            del moments,metrics,temporal,payload
            gc.collect()
    receipt.update(passed=True,block=list(block),point_checks=checks,points=points.point_id.tolist(),
        summaries=summary,elapsed_seconds=time.monotonic()-started,
        peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,
        output_bytes=sum(p.stat().st_size for p in folder.glob('*.npz')))
    write(folder/'receipt.json',receipt)
    return receipt


if __name__=='__main__':
    main()
