"""Bounded native-30m Figure 5 rendering; reuse frozen Q1 source IDs and release scratch."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.windows import Window, from_bounds

from compare_peru_processing_order import process, save
from peru_tv_contrast import ROOT, TEXTURE, NAMES, write

PLAN=ROOT/'continental_tv_planning_20261123'
STATE=PLAN/'production'
OUT=Path('/srv/s1grits/volumes/hdd16/S1-GRiTS_SouthAmerica_Q1_TV_selected_20261123')
BASE=Path('/srv/s1grits/volumes/hdd16/S1-GRiTS_SouthAmerica_2026Q1_coverage_20261119')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--job',type=Path)
    parser.add_argument('--check-input',action='store_true')
    parser.add_argument('--workers',type=int,choices=[2,4,8])
    args=parser.parse_args()
    cv2.setNumThreads(1)
    if args.check_input:
        check_input()
        return
    if args.job:
        compute(args.job)
        return
    for folder in [STATE,STATE/'jobs',STATE/'receipts',STATE/'tiles',OUT,OUT/'tiles',OUT/'scratch']:
        folder.mkdir(parents=True,exist_ok=True)
    prior=json.loads((STATE/'progress.json').read_text()) if (STATE/'progress.json').exists() else {}
    elapsed_before=prior.get('elapsed_seconds',0)
    if elapsed_before:
        elapsed_before+=(datetime.now(timezone.utc)-datetime.fromisoformat(prior['utc'])).total_seconds()
    required=[PLAN/'selected_resource_estimate.json',PLAN/'worker_benchmark/acceptance.json',STATE/'input_check.json']
    while not all(p.exists() for p in required):
        write(STATE/'progress.json',dict(stage='waiting_for_source_inventory_and_parallel_benchmark',
            completed_domains=0,total_domains=None,completed_tiles=0,total_tiles=2093))
        time.sleep(30)
    bench=json.loads(required[1].read_text());assert bench['passed']
    assert json.loads(required[2].read_text())['passed']
    write(STATE/'progress.json',dict(stage='preparing_context_manifest',completed_domains=0,total_domains=None,
        completed_tiles=0,total_tiles=2093))
    contract=prepare(bench['recommended_workers'])
    jobs=contract['jobs'];workers=args.workers or contract['workers']
    if workers==8:
        tuning=json.loads((PLAN/'worker_benchmark_4v8/acceptance.json').read_text())
        assert tuning['passed'] and tuning['recommended_workers']==8
    contract['workers']=workers
    started=time.monotonic()-elapsed_before;completed=[]
    pending=[]
    for job in jobs:
        receipt=STATE/'receipts'/(job['id']+'.json')
        if receipt.exists() and json.loads(receipt.read_text()).get('assembled'):
            release(job)
            completed.append(job)
        else:pending.append(job)
    needed=defaultdict(set)
    for job in jobs:
        for member in job['members']:needed[member['tile']].add(job['id'])
    done_ids={j['id'] for j in completed}
    finished={p.stem for p in (STATE/'tiles').glob('*.json')}
    contract['session_initial_pixels']=sum(j['pixels'] for j in completed)
    for job in pending:
        receipt=STATE/'receipts'/(job['id']+'.json')
        if receipt.exists() and json.loads(receipt.read_text()).get('computed'):
            contract['session_initial_pixels']+=job['pixels']
    contract['session_started_monotonic']=time.monotonic()
    (STATE/'execution_runs').mkdir(exist_ok=True)
    write(STATE/'execution_runs'/(str(time.time_ns())+'.json'),dict(workers=workers,
        resumed_completed_domains=len(completed),scientific_plan_sha256=contract['plan_sha256'],
        code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        scheduling='Refill completed compute slots before serial assembly; at most two waves of scratch cores.',
        max_scratch_core_block_payload_bytes=2*workers*12288**2*12,
        change='Worker count and verified-scratch resume only; source selection, TV, GLCM, domains and output grid unchanged.'))
    progress(contract,completed,finished,started,'computing')
    # Only the parent writes final tiles; workers own independent scratch files.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        iterator=iter(pending);active={}
        for _ in range(workers):
            job=next(iterator,None)
            if job is not None:active[pool.submit(run,job)]=job
        while active:
            ready,_=wait(active,return_when=FIRST_COMPLETED)
            ready_jobs=[]
            for future in ready:
                job=active.pop(future);future.result()
                ready_jobs.append(job)
                next_job=next(iterator,None)
                if next_job is not None:active[pool.submit(run,next_job)]=next_job
            for job in ready_jobs:
                assemble(job)
                done_ids.add(job['id']);completed.append(job)
                for tile in {m['tile'] for m in job['members']}:
                    if tile not in finished and needed[tile]<=done_ids:
                        finish_tile(tile);finished.add(tile)
                release(job)
                progress(contract,completed,finished,started,'computing')
    for tile in contract['tiles']:
        if tile not in finished:finish_tile(tile);finished.add(tile)
    progress(contract,completed,finished,started,'native_tiles_complete_map_pending')
    write(STATE/'acceptance.json',dict(passed=True,native_tiles_complete=True,map_complete=False,
        tiles=len(finished),domains=len(completed),elapsed_seconds=time.monotonic()-started,
        scratch_files_remaining=len(list((OUT/'scratch').glob('*.tif'))),
        limitation=contract['limitation']))


def prepare(workers):
    plan=PLAN/'selected_domain_candidates_halo2048.json'
    checksum=hashlib.sha256(plan.read_bytes()).hexdigest()
    target=STATE/'contract.json'
    if target.exists():
        contract=json.loads(target.read_text());assert contract['plan_sha256']==checksum
        return contract
    candidates=json.loads(plan.read_text());sources=defaultdict(dict);tiles=[];final_bytes=0
    for path in sorted((ROOT/'q1_coverage_20261119/receipts').glob('*.json')):
        if path.name.endswith('.failed.json'):continue
        receipt=json.loads(path.read_text());assert receipt['passed'];tiles.append(receipt['tile'])
        with rasterio.open(receipt['output']) as raw:
            final_bytes+=((raw.width+511)//512)*((raw.height+511)//512)*512**2*12
        for item in receipt['sources']:
            key=tuple(item[k] for k in ['month','platform','direction','track'])+(receipt['epsg'],)
            sources[key][item['path']]=dict(tile=receipt['tile'],path=item['path'])
    contexts={}
    for identity in {tuple(j['identity']) for j in candidates}:
        contexts[identity]=[]
        for item in sorted(sources[identity].values(),key=lambda s:(s['tile'],s['path'])):
            with rasterio.open(item['path']) as src:
                assert src.res==(30.,30.) and src.crs.to_epsg()==identity[-1]
                assert src.descriptions[:2]==('VV_dB','VH_dB')
                contexts[identity].append(dict(item,bounds=list(src.bounds)))
    for job in candidates:
        job['sources']=[s for s in contexts[tuple(job['identity'])] if intersection(s['bounds'],job['bounds'])]
        assert job['sources']
        job['id']=hashlib.sha256(json.dumps(job,sort_keys=True).encode()).hexdigest()[:24]
        write(STATE/'jobs'/(job['id']+'.json'),job)
    # Large tasks first reduce the tail; final tile files are the sole persistent raster layer.
    candidates.sort(key=lambda j:(-j['pixels'],j['id']))
    assert max(j['pixels'] for j in candidates)<260_000_000
    assert workers in [2,4]
    contract=dict(plan_sha256=checksum,jobs=candidates,tiles=tiles,workers=workers,halo_pixels=2048,
        core_pixels=12000,tv=dict(method='tv_bregman',reg_param=5),texture=TEXTURE,
        intermediate_policy='At most one verified scratch core per active worker; delete after final tile readback and assembly receipt.',
        final_format='Tiled float32 GeoTIFF, uncompressed to permit bounded in-place assembly; no retained full-domain layers.',
        selection='Frozen original Q1 source IDs; same month/platform/direction/track/EPSG context, lexical tile ownership.',
        output_root=str(OUT),source_root=str(BASE),
        final_uncompressed_block_payload_upper_bound_bytes=final_bytes,active_scratch_budget_bytes=120_000_000_000,
        revision=subprocess.check_output(['git','-C','/srv/s1grits/volumes/hddb/S1-GRiTS','rev-parse','HEAD'],text=True).strip(),
        code_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),Path(__file__).with_name('compare_peru_processing_order.py')]},
        limitation='Figure 5 visualization: finite 61.44 km halos, not certified identical to one continent-sized TV solution. True source gaps remain missing. Across-track/UTM differences retained.')
    assert contract['revision']=='902232eab9c8611db24bbc4b2c8f37f4a7206197'
    assert shutil.disk_usage(OUT).free>final_bytes+120_000_000_000+200_000_000_000
    write(target,contract)
    return contract


def run(job):
    receipt=STATE/'receipts'/(job['id']+'.json')
    if receipt.exists():
        record=json.loads(receipt.read_text())
        if record.get('computed') and record.get('write_readback_exact'):
            assert not record.get('assembled') and (OUT/'scratch'/(job['id']+'.tif')).exists()
            return
    if shutil.disk_usage(OUT).free<200_000_000_000:raise RuntimeError('Free disk reserve below 200 GB')
    available=int(next(s.split()[1] for s in Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:')))*1024
    assert available>job['pixels']*64+40_000_000_000
    with (STATE/'jobs'/(job['id']+'.log')).open('a') as log:
        subprocess.run([sys.executable,'-u',__file__,'--job',str(STATE/'jobs'/(job['id']+'.json'))],
            stdout=log,stderr=subprocess.STDOUT,check=True)


def compute(path):
    job=json.loads(path.read_text());started=time.monotonic()
    data,profile=load_joint(job['sources'],job['bounds'],job['identity'][-1])
    expected=np.isfinite(data).all(axis=0)
    result=process(data);del data
    assert np.array_equal(np.isfinite(result[:2]).all(axis=0),expected)
    core=intersection(job['core'],job['bounds']);window=aligned_window(core,profile['transform'])
    x,y,w,h=map(int,window.flatten());cropped=result[:,y:y+h,x:x+w]
    profile.update(transform=rasterio.windows.transform(window,profile['transform']),height=h,width=w)
    scratch=OUT/'scratch'/(job['id']+'.tif');save(scratch,cropped,profile)
    write(STATE/'receipts'/(job['id']+'.json'),dict(computed=True,assembled=False,job_id=job['id'],
        seconds=time.monotonic()-started,pixels=job['pixels'],write_readback_exact=True,
        peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,scratch_bytes=scratch.stat().st_size))


def load_joint(sources,bounds,epsg):
    left,bottom,right,top=bounds;tf=from_origin(left,top,30,30)
    h,w=round((top-bottom)/30),round((right-left)/30)
    data=np.full((2,h,w),np.nan,'float32')
    for item in sources:
        with rasterio.open(item['path']) as src:
            assert src.crs.to_epsg()==epsg
            overlap=intersection(bounds,src.bounds)
            if not overlap:continue
            source_window=aligned_window(overlap,src.transform);dest=aligned_window(overlap,tf)
            values=src.read([1,2],window=source_window)
            x,y,bw,bh=map(int,dest.flatten());current=data[:,y:y+bh,x:x+bw]
            selected=np.isfinite(values).all(axis=0)&~np.isfinite(current).all(axis=0)
            current[:,selected]=values[:,selected]
    return data,dict(driver='GTiff',height=h,width=w,count=2,dtype='float32',crs=f'EPSG:{epsg}',transform=tf,nodata=np.nan)


def assemble(job):
    with rasterio.open(OUT/'scratch'/(job['id']+'.tif')) as computed:
        for member in job['members']:
            tile=member['tile'];target=OUT/'tiles'/(tile+'.tif')
            initialize_tile(tile)
            with rasterio.open(BASE/'tiles'/(tile+'.tif')) as raw:
                overlap=intersection(raw.bounds,computed.bounds)
                assert overlap
                raw_window=aligned_window(overlap,raw.transform)
                selected=raw.read(3,window=raw_window)==member['source_id']
                values=computed.read(window=aligned_window(overlap,computed.transform))
                assert np.isfinite(values[:2,selected]).all(),(tile,'Lost VV/VH support')
            with rasterio.open(target,'r+') as dst:
                existing=dst.read(window=raw_window);existing[:,selected]=values[:,selected]
                dst.write(existing,window=raw_window)
            with rasterio.open(target) as check:np.testing.assert_array_equal(check.read(window=raw_window),existing)
    path=STATE/'receipts'/(job['id']+'.json');receipt=json.loads(path.read_text())
    receipt['assembled']=True;receipt['final_windows_readback_exact']=True;write(path,receipt)


def finish_tile(tile):
    initialize_tile(tile)
    counts=dict(vv_vh=0,texture=0,raw=0)
    with rasterio.open(BASE/'tiles'/(tile+'.tif')) as raw,rasterio.open(OUT/'tiles'/(tile+'.tif')) as src:
        assert src.transform==raw.transform and src.shape==raw.shape and src.crs==raw.crs
        for _,window in raw.block_windows(1):
            original=np.isfinite(raw.read([1,2],window=window)).all(axis=0)
            result=src.read(window=window);valid=np.isfinite(result[:2]).all(axis=0)
            np.testing.assert_array_equal(valid,original)
            counts['raw']+=int(original.sum());counts['vv_vh']+=int(valid.sum());counts['texture']+=int(np.isfinite(result).all(axis=0).sum())
    write(STATE/'tiles'/(tile+'.json'),dict(passed=True,tile=tile,counts=counts,source_ids_preserved=True,
        texture_missing_does_not_erase_vv_vh=True,output=str(OUT/'tiles'/(tile+'.tif'))))


def initialize_tile(tile):
    target=OUT/'tiles'/(tile+'.tif')
    if target.exists():return
    with rasterio.open(BASE/'tiles'/(tile+'.tif')) as raw:profile=raw.profile.copy()
    profile.pop('compress',None)
    profile.update(driver='GTiff',count=3,dtype='float32',nodata=np.nan,tiled=True,
        blockxsize=512,blockysize=512,BIGTIFF='IF_SAFER',SPARSE_OK=True)
    with rasterio.open(target,'w',**profile) as dst:dst.descriptions=NAMES


def release(job):
    path=OUT/'scratch'/(job['id']+'.tif')
    receipt=STATE/'receipts'/(job['id']+'.json');record=json.loads(receipt.read_text());assert record['assembled']
    assert path.resolve().parent==(OUT/'scratch').resolve()
    if path.exists():path.unlink()
    assert not path.exists();record['scratch_removed_after_readback']=True;write(receipt,record)


def intersection(a,b):
    rectangle=[max(a[0],b[0]),max(a[1],b[1]),min(a[2],b[2]),min(a[3],b[3])]
    return rectangle if rectangle[0]<rectangle[2] and rectangle[1]<rectangle[3] else None


def aligned_window(bounds,transform):
    window=from_bounds(*bounds,transform=transform)
    assert all(abs(v-round(v))<1e-4 for v in window.flatten())
    return Window(*(round(v) for v in window.flatten()))


def progress(contract,completed,finished,started,stage):
    write(STATE/'progress.json',dict(stage=stage,completed_domains=len(completed),total_domains=len(contract['jobs']),
        completed_pixels=sum(j['pixels'] for j in completed),total_pixels=sum(j['pixels'] for j in contract['jobs']),
        completed_tiles=len(finished),total_tiles=len(contract['tiles']),workers=contract['workers'],
        session_completed_pixels=max(0,sum(j['pixels'] for j in completed)-contract['session_initial_pixels']),
        session_elapsed_seconds=time.monotonic()-contract['session_started_monotonic'],
        elapsed_seconds=time.monotonic()-started))


def check_input():
    STATE.mkdir(parents=True,exist_ok=True)
    path=next((ROOT/'quarter_tv_pilot_20261122/jobs').glob('005*_runtime.json'))
    job=json.loads(path.read_text());out=Path(job['output_dir'])
    with rasterio.open(out/'raw_month_owner.vrt') as reference:
        sources=[dict(path=s['raw']) for s in sorted(job['sources'],key=lambda s:s['tile'])]
        actual,profile=load_joint(sources,list(reference.bounds),reference.crs.to_epsg())
        assert profile['transform']==reference.transform
        for _,window in reference.block_windows(1):
            x,y,w,h=map(int,window.flatten())
            np.testing.assert_array_equal(actual[:,y:y+h,x:x+w],reference.read([1,2],window=window))
        pixels=reference.width*reference.height
    # Exercise sparse final-file initialization and masking with a real raster backend.
    with rasterio.io.MemoryFile() as memory:
        with memory.open(driver='GTiff',width=32,height=32,count=3,dtype='float32',nodata=np.nan,
                         transform=from_origin(0,960,30,30),SPARSE_OK=True) as dst:
            assert np.isnan(dst.read()).all()
            sample=np.ones((3,16,16),dtype='float32');sample[2,0,0]=np.nan
            dst.write(sample,window=Window(0,0,16,16))
        with memory.open() as src:
            values=src.read();np.testing.assert_array_equal(values[:,:16,:16],sample)
            assert np.isnan(values[:,16:,:]).all() and np.isnan(values[:,:,16:]).all()
    assert intersection([0,0,30,30],[30,0,60,30]) is None
    write(STATE/'input_check.json',dict(passed=True,reference_job=str(path),pixels=pixels,
        joint_input_equal_to_accepted_pilot=True,sparse_initialization_checked=True,
        scope='Real full-domain input priority and grid, sparse raster readback. New production domains still require runtime support and write/readback checks.'))


if __name__=='__main__':main()
