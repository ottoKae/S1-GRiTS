"""Read frozen Q1 source IDs to avoid processing unused monthly sources."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import rasterio

ROOT=Path('/srv/s1grits/analysis_runs/south_america_monthly_20261118')
OUT=ROOT/'continental_tv_planning_20261123/selected_sources'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--self-check',action='store_true')
    args=parser.parse_args()
    if args.self_check:
        a=np.array([[1,1,np.nan],[2,1,2]],dtype='float32')
        rows=source_windows(a)
        assert rows==[dict(source_id=1,pixels=3,window=[0,0,2,2]),dict(source_id=2,pixels=2,window=[0,1,3,1])]
        print('PASS: selected counts and minimal windows from the real source-window implementation')
        return
    OUT.mkdir(parents=True,exist_ok=True)
    paths=[p for p in sorted((ROOT/'q1_coverage_20261119/receipts').glob('*.json')) if not p.name.endswith('.failed.json')]
    started=time.monotonic();rows=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(scan,p) for p in paths]
        for f in as_completed(futures):
            rows.append(f.result())
            write(OUT/'progress.json',dict(completed_tiles=len(rows),total_tiles=len(paths),utc=utc()))
            if len(rows)%50==0:print(json.dumps(dict(completed_tiles=len(rows),total_tiles=len(paths))),flush=True)
    groups=defaultdict(list)
    for row in rows:
        for item in row['selected_sources']:
            key=(item['month'],item['platform'],item['direction'],item['track'],row['epsg'])
            groups[key].append(dict(item,tile=row['tile']))
    write(OUT/'manifest.json',dict(utc=utc(),groups=[dict(identity=k,members=v) for k,v in sorted(groups.items())]))
    write(OUT/'acceptance.json',dict(complete=True,utc=utc(),tiles=len(rows),identities=len(groups),
        used_tile_source_pairs=sum(len(r['selected_sources']) for r in rows),
        input_tile_source_pairs=sum(r['candidate_count'] for r in rows),
        selected_pixels_with_tile_overlap=sum(r['selected_pixels'] for r in rows),
        elapsed_seconds=time.monotonic()-started,scope='Exact selected source IDs and windows; no interpolation, download, filtering or deletion'))


def scan(path):
    receipt=json.loads(path.read_text());assert receipt['passed']
    checksum=hashlib.sha256(path.read_bytes()).hexdigest()
    target=OUT/(receipt['tile']+'.json')
    if target.exists():
        saved=json.loads(target.read_text());assert saved['receipt_sha256']==checksum
        return saved
    with rasterio.open(receipt['output']) as src:
        assert src.descriptions[2]=='source_id'
        ids=src.read(3);windows=source_windows(ids);tf=src.transform
        selected=[]
        for row in windows:
            index=row['source_id'];assert 1<=index<=len(receipt['sources'])
            x,y,w,h=row['window'];left,top=tf*(x,y);right,bottom=tf*(x+w,y+h)
            selected.append(dict(receipt['sources'][index-1],**row,bounds=[left,bottom,right,top]))
        count=int(np.isfinite(ids).sum())
        assert sum(r['pixels'] for r in windows)==count
    result=dict(tile=receipt['tile'],epsg=receipt['epsg'],receipt_sha256=checksum,
        candidate_count=len(receipt['sources']),selected_pixels=count,selected_sources=selected)
    write(target,result);return result


def source_windows(ids):
    finite=np.isfinite(ids);valid=ids[finite]
    assert np.equal(valid,np.floor(valid)).all() and (valid>=1).all()
    rows=[]
    for index in np.unique(valid).astype(int):
        yy,xx=np.nonzero(ids==index);x,y=int(xx.min()),int(yy.min())
        rows.append(dict(source_id=int(index),pixels=len(xx),window=[x,y,int(xx.max())-x+1,int(yy.max())-y+1]))
    return rows


def utc():return datetime.now(timezone.utc).isoformat()


def write(path,value):
    temp=path.with_suffix('.writing');temp.write_text(json.dumps(value,indent=2)+'\n');temp.replace(path)


if __name__=='__main__':main()
