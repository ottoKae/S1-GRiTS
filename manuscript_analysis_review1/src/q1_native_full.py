"""Run all native Q1 blocks with frozen inputs and per-block resume receipts."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
import shutil
import time

import numpy as np
import pandas as pd
from q1_burst_numeric_pilot import digest, write
from q1_native_block_pilot import make_plan, compute_block
from q1_pairing import build_pairs, pairing_checks, direct_loyo_check, PAIR_GROUP_COLUMNS
from q1_statistics import accumulate_pairs, metrics_from_moments, temporal_summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['archive','raw','pilot','planning','inputs','out']:
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--workers',type=int,choices=[1,2],default=2)
    parser.add_argument('--stage',choices=['pilot','run'],default='run')
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    # One service owns this output root; the kernel releases the lock on exit.
    import fcntl
    with (args.out/'runner.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(args)


def run(a):
    started=time.monotonic()
    audit=json.loads((a.archive/'archive_acceptance.json').read_text())
    pilot=json.loads((a.planning/'pilot_contract.json').read_text())
    frozen=json.loads((a.inputs/'freeze.json').read_text())
    prior=json.loads((a.pilot/'Q1_numeric_pilot_acceptance.json').read_text())
    assert audit['passed'] and prior['passed']
    assert audit['index_sha256']==pilot['archive_index_sha256']
    tile=pilot.get('tile_id','17MPU')
    g2={}
    if a.stage=='run':
        g2=json.loads((a.inputs/'G2_acceptance.json').read_text())
        assert g2['passed']
        if tile!='17MPU':
            assert g2['archive_index_sha256']==audit['index_sha256']
    grid=pilot['Q2_frame']['grid']
    frame=np.load(a.inputs/'static_frame.npy',mmap_mode='r')
    assert list(frame.shape)==grid['shape'] and int(frame.sum())==frozen.get('static_frame_pixels',13257258)
    for name,expected in frozen['frozen_files_sha256'].items():
        assert digest(a.inputs/name)==expected, name
    track_frames={key:a.inputs/path for key,path in frozen.get('track_frames',{}).items()}
    for key,path in track_frames.items():
        assert list(np.load(path,mmap_mode='r').shape)==grid['shape'], key
        assert str(path.relative_to(a.inputs)) in frozen['frozen_files_sha256']
    products=json.loads((a.archive/'products.json').read_text())
    old=pd.read_csv(a.pilot/'inputs/event_array_map.csv')
    events=full_events(products,old,frozen.get('clock_excluded_event_ids',[]))
    assert len(events)==frozen.get('expected_events',635) and set(old.event_id)<=set(events.event_id)
    pairs=build_pairs(events,**frozen.get('pairing',{}))
    assert pairing_checks(events,pairs)['passed']
    all_blocks=[(y,x) for y in range((grid['shape'][0]+511)//512) for x in range((grid['shape'][1]+511)//512)]
    blocks=[tuple(b) for b in frozen.get('pilot_blocks',all_blocks[:1])] if a.stage=='pilot' else all_blocks
    assert blocks and set(blocks)<=set(all_blocks)
    sources=[a.archive/'archive_acceptance.json',a.archive/'products.json',
             a.inputs/'static_frame.npy',a.inputs/'freeze.json',a.pilot/'Q1_numeric_pilot_acceptance.json',
             a.planning/'pilot_contract.json',a.pilot/'inputs/event_array_map.csv',
             a.pilot/'inputs/Q1_pilot_30_points.csv',a.pilot/'selected_sources.parquet']
    sources.extend(track_frames.values())
    if a.stage=='run':
        sources.append(a.inputs/'G2_acceptance.json')
    code=['q1_native_full.py','q1_native_block_pilot.py','q1_pairing.py',
          'q1_statistics.py','q1_burst_numeric_pilot.py','e1_preflight.py']
    contract=dict(tile_id=tile,stage=a.stage,events=len(events),years=list(range(2017,2026)),blocks=blocks,grid=grid,
        source_policy='latest processing per physical burst; first positive lexicographic burst per role',
        event_time_policy='fixed reference burst per platform/direction/track; explicit unsupported clocks excluded; historical event times checked',
        clock_excluded_event_ids=frozen.get('clock_excluded_event_ids',[]),pairing=frozen.get('pairing',{}),
        track_frames={key:str(path) for key,path in track_frames.items()},
        source_hashes={str(p):digest(p) for p in sources},
        code_hashes={n:digest(Path(__file__).with_name(n)) for n in code},
        endpoints='2016 and 2026 retained in archive and source support ledger; not complete main years')
    path=a.out/'contract.json'
    if path.exists():
        assert json.loads(path.read_text())==json.loads(json.dumps(contract)), 'Frozen run inputs changed'
    else:
        write(path,contract)
    identity=digest(path)
    events.to_csv(a.out/'events.csv',index=False)
    pairs.to_csv(a.out/'pairs.csv',index=False)
    pd.DataFrame(pairs.attrs['comparison_support']).to_csv(a.out/'comparison_support.csv',index=False)
    pd.DataFrame(blocks,columns=['block_y','block_x']).to_csv(a.out/'blocks.csv',index=False)
    points=pd.read_csv(a.pilot/'inputs/Q1_pilot_30_points.csv')
    assert frame[points.row,points.col].all()
    for key,path in track_frames.items():
        np.testing.assert_array_equal(points['valid_'+key].to_numpy(bool),
                                      np.load(path,mmap_mode='r')[points.row,points.col])
    selected=pd.read_parquet(a.pilot/'selected_sources.parquet')
    metrics,checks=point_reference(events,pairs,points,selected)
    metrics.to_parquet(a.out/'point_metrics.parquet',index=False)
    write(a.out/'point_acceptance.json',dict(passed=True,events=len(events),pairs=len(pairs),checks=checks))
    context=dict(raw=a.raw,plan=make_plan(products,events),events=events,pairs=pairs,
        points=points,point_sources=selected,point_metrics=metrics,grid=grid,out=a.out,
        static_frame=a.inputs/'static_frame.npy',track_frames=track_frames)
    pending=[b for b in blocks if not completed(a.out/f'y{b[0]}_x{b[1]}',identity)]
    # Old 17MPU output was about 1.6 GB/block; new-grid G2 supplies its measured budget.
    assert shutil.disk_usage(a.out).free>len(pending)*g2.get('q1_bytes_per_block',2_000_000_000)+30_000_000_000
    done=len(blocks)-len(pending)
    if pending and done==0:
        receipt=finish_block(pending.pop(0),context,identity)
        done+=1
        write(a.out/'first_block_acceptance.json',receipt)
        print(json.dumps(dict(stage='first_full_input_block_passed',completed=done,total=len(blocks))),flush=True)
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        futures={pool.submit(finish_block,b,context,identity):b for b in pending}
        for future in as_completed(futures):
            receipt=future.result()
            done+=1
            progress=dict(completed=done,total=len(blocks),last_block=receipt['block'],
                          elapsed_seconds=time.monotonic()-started)
            write(a.out/'progress.json',progress)
            print(json.dumps(progress),flush=True)
    assert all(completed(a.out/f'y{y}_x{x}',identity) for y,x in blocks)
    name='block_pilot_acceptance.json' if a.stage=='pilot' else 'full_acceptance.json'
    write(a.out/name,dict(passed=True,stage='Q1_native_'+a.stage+'_computation',
        blocks=len(blocks),events=len(events),pairs=len(pairs),contract_sha256=identity,
        elapsed_seconds=time.monotonic()-started,scientific_summary_complete=False))


def full_events(products,old,excluded_event_ids=()):
    legacy=not {'platform','relative_orbit'}<=set(old.columns)
    columns=['direction'] if legacy else ['platform','direction','relative_orbit']
    assert old.groupby(columns).anchor_burst.nunique().eq(1).all(), 'Multiple fixed reference bursts in one track'
    anchors=old.groupby(columns).anchor_burst.first().to_dict()
    excluded=set(excluded_event_ids)
    rows={}
    for p in products:
        direction={'ASCENDING':'ASC','DESCENDING':'DESC'}[p['direction']]
        if not p['selected'] or not '2017'<=p['acquisition_utc'][:4]<='2025':
            continue
        event=f"{p['platform']}:{p['absolute_orbit']}:{p['direction']}:T{int(p['track']):03d}"
        if event in excluded:
            continue
        key=direction if legacy else (p['platform'],direction,int(p['track']))
        assert key in anchors, 'Missing fixed reference group'
        if p['burst_id']==anchors[key]:
            row=dict(event_id=event,platform=p['platform'],direction=direction,relative_orbit=p['track'],
                     event_time_utc=p['acquisition_utc'],anchor_burst=p['burst_id'])
            if event in rows:
                assert rows[event]==row
            rows[event]=row
    result=pd.DataFrame(rows.values()).sort_values(['event_time_utc','event_id']).reset_index(drop=True)
    result.insert(0,'event_array_index',np.arange(len(result)))
    merged=old.merge(result,on='event_id',suffixes=('_old','_new'),validate='one_to_one')
    assert len(merged)==len(old)
    assert (pd.to_datetime(merged.event_time_utc_old,utc=True)==pd.to_datetime(merged.event_time_utc_new,utc=True)).all()
    all_ids={f"{p['platform']}:{p['absolute_orbit']}:{p['direction']}:T{int(p['track']):03d}" for p in products
             if p['selected'] and '2017'<=p['acquisition_utc'][:4]<='2025'}
    assert excluded<=all_ids, 'Frozen excluded clock is absent from the source inventory'
    assert set(result.event_id)==all_ids-excluded, 'Missing fixed reference burst: do not substitute a different clock'
    return result


def point_reference(events,pairs,points,selected):
    values={role:10*np.log10(selected[selected.role.eq(role)].pivot(index='event_id',columns='point_id',values='power')
        .reindex(index=events.event_id,columns=points.point_id).to_numpy(float)) for role in ['vv','vh']}
    valid=np.isfinite(values['vv'])&np.isfinite(values['vh'])
    rows=[]
    checks=[]
    for (platform,pair_type,family,orbit_pair),part in pairs.groupby(PAIR_GROUP_COLUMNS):
        pair_valid=valid
        if any(name.startswith('valid_') for name in points.columns):
            left,right=pair_type.split('_')
            a=points[f'valid_{left}{int(part.left_relative_orbit.iloc[0]):03d}'].to_numpy(bool)
            b=points[f'valid_{right}{int(part.right_relative_orbit.iloc[0]):03d}'].to_numpy(bool)
            pair_valid=valid & (a&b)[None,:]
        for role,value in values.items():
            moments=accumulate_pairs(value,pair_valid,part)
            metrics=metrics_from_moments(moments['total'])
            temporal=temporal_summary(moments['annual'],moments['monthly'])
            # RMS residual gain is sign invariant, so the independent check covers all families.
            check=direct_loyo_check(value,pair_valid,part,temporal)
            assert check['max_absolute_error']<1e-9
            checks.append(dict(platform=platform,pair_type=pair_type,family=family,orbit_pair_id=orbit_pair,role=role,**check))
            for i,point in enumerate(points.point_id):
                rows.append(dict(point_id=point,platform=platform,pair_type=pair_type,family=family,orbit_pair_id=orbit_pair,role=role,
                    **{k:float(v[i]) for k,v in metrics.items()},loyo_mean_gain=float(temporal['loyo_mean_gain'][i])))
    return pd.DataFrame(rows),checks


def completed(folder,identity):
    path=folder/'complete.json'
    if not path.exists():
        return False
    receipt=json.loads(path.read_text())
    assert receipt['contract_sha256']==identity, 'Completed block belongs to different inputs'
    assert receipt['passed']
    return all((folder/name).exists() and digest(folder/name)==value for name,value in receipt['files'].items())


def finish_block(block,context,identity):
    receipt=compute_block(block,context)
    folder=context['out']/f'y{block[0]}_x{block[1]}'
    receipt['contract_sha256']=identity
    receipt['files']={p.name:digest(p) for p in folder.glob('*.npz')}
    write(folder/'complete.json',receipt)
    return receipt


if __name__=='__main__':
    main()
