"""Bounded parallel rendering of the frozen 30 m VRT onto its 300 m map grid."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
import multiprocessing
from pathlib import Path
import time

import numpy as np
from osgeo import gdal

ROOT = Path('/srv/s1grits/analysis_runs/south_america_monthly_20261118')
STATE = ROOT/'continental_tv_planning_20261123/production'
OUT = Path('/srv/s1grits/volumes/hdd16/S1-GRiTS_SouthAmerica_Q1_TV_selected_20261123')
FOLDER = OUT/'map'
NATIVE = FOLDER/'SouthAmerica_2026Q1_TVContrast_30m.vrt'
BOUNDARY = ROOT/'planning/south_america.geojson'
CHUNKS = Path('/srv/s1grits/chunks/s1_tv_map_chunks_20261124')
RECEIPTS = STATE/'map_parallel'
GT = (-7855200., 300., 0., 1574700., 0., -300.)
SHAPE = (25417, 15015)


def main(workers,cache_mb):
    from peru_tv_contrast import NAMES, write
    from render_selected_tv import finish

    gdal.UseExceptions()
    assert json.loads((STATE/'acceptance.json').read_text())['native_tiles_complete']
    CHUNKS.mkdir(exist_ok=True);RECEIPTS.mkdir(exist_ok=True)
    contract = dict(source=str(NATIVE),source_sha256=hashlib.sha256(NATIVE.read_bytes()).hexdigest(),
                    shape=SHAPE,transform=GT,crs='EPSG:6933',block=512,resampling='average',
                    cutline=str(BOUNDARY),cutline_sha256=hashlib.sha256(BOUNDARY.read_bytes()).hexdigest())
    # Completed parts may be resumed only against the same immutable input and grid.
    contract = json.loads(json.dumps(contract))
    cp = RECEIPTS/'contract.json'
    if cp.exists():
        old=json.loads(cp.read_text());old.pop('utc',None);assert old==contract
    else:write(cp,contract)
    jobs=[]
    for y in range(0,SHAPE[0],512):
        for x in range(0,SHAPE[1],512):
            w,h=min(512,SHAPE[1]-x),min(512,SHAPE[0]-y)
            jobs.append(dict(key=f'{y:05d}_{x:05d}',x=x,y=y,w=w,h=h,pixels=w*h))
    write(RECEIPTS/'plan.json',dict(jobs=jobs,total_pixels=sum(j['pixels'] for j in jobs)))
    completed={}
    for job in jobs:
        receipt=RECEIPTS/(job['key']+'.json')
        if receipt.exists() and (CHUNKS/(job['key']+'.tif')).exists():
            row=json.loads(receipt.read_text());assert row['job']==job and row['passed'];completed[job['key']]=row
    started=time.monotonic();initial=len(completed)
    initial_pixels=sum(r['job']['pixels'] for r in completed.values())
    with ProcessPoolExecutor(workers,mp_context=multiprocessing.get_context('spawn')) as pool:
        futures=[pool.submit(render_chunk,j,cache_mb) for j in jobs if j['key'] not in completed]
        for future in as_completed(futures):
            row=future.result();key=row['job']['key'];write(RECEIPTS/(key+'.json'),row);completed[key]=row
            status=dict(stage='parallel_warp',workers=workers,cache_mb_per_worker=cache_mb,completed_chunks=len(completed),
                        total_chunks=len(jobs),completed_pixels=sum(r['job']['pixels'] for r in completed.values()),
                        total_pixels=sum(j['pixels'] for j in jobs),
                        elapsed_seconds=time.monotonic()-started,session_completed_chunks=len(completed)-initial,
                        session_completed_pixels=sum(r['job']['pixels'] for r in completed.values())-initial_pixels)
            write(STATE/'map_progress.json',status)
            print(json.dumps(status),flush=True)
    write(STATE/'map_progress.json',dict(stage='assembling_overview',completed_chunks=len(jobs),total_chunks=len(jobs)))
    vrt=CHUNKS/'overview.vrt'
    bounds=[GT[0],GT[3]-SHAPE[0]*300,GT[0]+SHAPE[1]*300,GT[3]]
    ds=gdal.BuildVRT(str(vrt),[str(CHUNKS/(j['key']+'.tif')) for j in jobs],
                     options=gdal.BuildVRTOptions(resolution='user',xRes=300,yRes=300,outputBounds=bounds,
                                                 srcNodata='nan',VRTNodata='nan'));ds=None
    overview=FOLDER/'SouthAmerica_2026Q1_TVContrast_300m.tif'
    temporary=overview.with_suffix('.assembling.tif')
    ds=gdal.Translate(str(temporary),str(vrt),format='GTiff',creationOptions=[
        'TILED=YES','COMPRESS=DEFLATE','BIGTIFF=IF_SAFER','NUM_THREADS=8'])
    assert (ds.RasterYSize,ds.RasterXSize)==SHAPE and ds.GetGeoTransform()==GT
    for band,name in enumerate(NAMES,1):ds.GetRasterBand(band).SetDescription(name)
    ds=None;temporary.replace(overview)
    finish(overview,NATIVE)
    # The final map has been read in full by finish(); these are only restartable display parts.
    for job in jobs:(CHUNKS/(job['key']+'.tif')).unlink()
    vrt.unlink()
    write(RECEIPTS/'acceptance.json',dict(passed=True,chunks=len(jobs),workers=workers,last_session_cache_mb=cache_mb,
          session_elapsed_seconds=time.monotonic()-started,scratch_files_remaining=len(list(CHUNKS.iterdir())),
          scientific_native_tiles_unchanged=True,visual_inspection_pending=True))


def render_chunk(job,cache_mb=512):
    gdal.UseExceptions();gdal.SetCacheMax(cache_mb*1024**2)
    gdal.SetConfigOption('GDAL_MAX_DATASET_POOL_SIZE','128')
    gdal.SetConfigOption('GDAL_NUM_THREADS','1')
    x,y,w,h=(job[k] for k in ['x','y','w','h'])
    bounds=[GT[0]+x*300,GT[3]-(y+h)*300,GT[0]+(x+w)*300,GT[3]-y*300]
    path=CHUNKS/(job['key']+'.tif');temporary=path.with_suffix('.partial.tif')
    started=time.monotonic()
    ds=gdal.Warp(str(temporary),str(NATIVE),format='GTiff',dstSRS='EPSG:6933',
                 outputBounds=bounds,xRes=300,yRes=300,resampleAlg='average',
                 srcNodata=float('nan'),dstNodata=float('nan'),cutlineDSName=str(BOUNDARY),
                 warpMemoryLimit=512,creationOptions=['TILED=YES','COMPRESS=DEFLATE'])
    ds=None;ds=gdal.Open(str(temporary));a=ds.ReadAsArray()
    assert a.shape==(3,h,w) and ds.GetGeoTransform()==(bounds[0],300.,0.,bounds[3],0.,-300.)
    ds=None;temporary.replace(path)
    return dict(passed=True,job=job,seconds=time.monotonic()-started,cache_mb_per_worker=cache_mb,
                finite_vv_cells=int(np.isfinite(a[0]).sum()),bytes=path.stat().st_size)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--workers',type=int,default=8)
    parser.add_argument('--cache-mb',type=int,default=512)
    args=parser.parse_args();main(args.workers,args.cache_mb)
