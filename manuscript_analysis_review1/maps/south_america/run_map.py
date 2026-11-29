"""January-only map production: no STATIC, measured 2/4 workers, then cartography."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import traceback
import pandas as pd
import yaml
from render_job import render_config

ROOT = Path(__file__).parent
STATE = ROOT/'map_light'
OUT = Path('/srv/s1grits/volumes/hdd16/S1-GRiTS_SouthAmerica_202601_map_20261118')
OLD = Path('/srv/s1grits/volumes/hdda/S1-GRiTS_SouthAmerica_202601_pilot_20261118')
CACHE = OLD/'cache'
SPILL = Path('/srv/s1grits/spill/south_america_202601_map_20261118')
REPO = Path('/srv/s1grits/volumes/hddb/S1-GRiTS')


def main():
    for path in [STATE, OUT, SPILL, STATE/'configs', STATE/'logs', STATE/'receipts']:
        path.mkdir(parents=True, exist_ok=True)
    inventory = read(ROOT/'inventory/inventory_acceptance.json')
    assert inventory['passed'] and read(ROOT/'pilot_acceptance.json')['passed']
    revision = subprocess.check_output(['git','-C',str(REPO),'rev-parse','HEAD'],text=True).strip()
    assert revision == '902232eab9c8611db24bbc4b2c8f37f4a7206197'
    table = pd.read_csv(ROOT/'inventory/tile_support.csv').set_index('tile')
    tiles = sorted(table.index[table.products.gt(0)])
    contract = dict(month='2026-01',platform='Sentinel-1A',direction='DESCENDING',bands=['VV','VH'],
        resolution_m=30,composite='native power nanmedian then dB',include_static=False,
        output=str(OUT),cache=str(CACHE),spill=str(SPILL),repository_revision=revision,
        inventory_sha256=sha(ROOT/'inventory/inventory_acceptance.json'),
        native_source_sha256={name:sha(REPO/'src/s1grits'/name) for name in
            ['asf_tiles.py','workflow_scenes.py','scenes/pipeline.py','scenes/smonthly_writer.py','scenes/cog.py']},
        scientific_source_replay_sha256=sha(ROOT/'frozen_month.py'),tiles=tiles,
        no_catalogue_tiles=sorted(table.index[table.products.eq(0)]),http_workers_each=2,
        map_policy='fixed global VV/VH scale; lexical tile/group priority, later source fills nodata; no radiometric seam correction',
        retention='30m native monthly COG and native-required Zarr; 300m display and figures; no new STATIC')
    freeze(STATE/'contract.json',contract)
    template=yaml.safe_load((ROOT/'native_template.yaml').read_text())
    for tile in tiles:
        spec=dict(execution_mode='independent_roots',stage_root=str(OUT/'native'),flight_direction='DESCENDING',
            polarization='VV+VH',min_tile_coverage_frac=.001,target_resolution=30,max_download_workers=2,
            min_free_gb=500,include_static=False,remote_log_dir=str(STATE/'logs'))
        cfg=render_config(template,spec,tile,dict(name='202601',years=[2026],months=[1]))
        cfg['metadata']['product_config']=str(REPO/'config/s1grits_products.yaml')
        cfg['memory'].update(max_memory_gb=24,batch_spill=True,spill_dir=str(SPILL/tile),
            burst_cache_dir=str(CACHE),windowed_burst_reads=False,max_failed_ratio=0.0)
        cfg['processing'].update(features_ratio=False,features_rvi=False,features_glcm=False,
            tile_clip=True,incomplete_acquisition='skip',interior_hole_max_frac=.1)
        cfg['processing']['monthly'].update(generate_cog=True,generate_preview=False,blockwise_threads=1)
        cfg['output']['formats'].update(cog=True,preview=False)
        cfg['query'].update(max_workers=1,footprint_lookback_months=0)
        p=STATE/'configs'/('map_'+tile+'.yaml');text=yaml.safe_dump(cfg,sort_keys=False)
        if p.exists():assert p.read_text()==text
        else:p.write_text(text)
    for p in (ROOT/'pilot_receipts').glob('*.json'):
        old=read(p);tile=old['tile'];target=STATE/'receipts'/p.name
        if old['passed'] and not target.exists():
            write(target,dict(passed=True,tile=tile,origin='reused accepted pilot; no new STATIC',
                source_root=str(OLD/'native'/tile),acceptance=str(OLD/'acceptance'/tile/'acceptance.json'),
                elapsed_seconds=0,config_sha256=sha(STATE/'configs'/('map_'+tile+'.yaml'))))
    gate=STATE/'concurrency_acceptance.json'
    if '--prepare-only' in sys.argv:
        freeze(STATE/'benchmark_selection.json',choose_benchmark(table))
        print(json.dumps(dict(prepared=True,tiles=len(tiles),static=False,output=str(OUT))))
        return
    if not gate.exists():
        selection=choose_benchmark(table)
        freeze(STATE/'benchmark_selection.json',selection)
        two_path=STATE/'two_worker_measurement.json'
        if two_path.exists():two=read(two_path)
        else:
            two=wave(selection['two'],2,table,'two_worker_measurement')
            write(two_path,two)
        four=wave(selection['four'],4,table,'four_worker_measurement')
        gain=four['catalogue_work_bytes_per_second']/two['catalogue_work_bytes_per_second']
        workers=4 if gain>=1.15 else 2
        write(gate,dict(passed=True,workers=workers,work_throughput_ratio=gain,two=two,four=four,
            basis='fresh matched-size tiles, end-to-end catalogue work per wall second; not wire bandwidth or a controlled causal estimate',
            rule='four workers only if >=15% aggregate work-throughput gain and every pilot passes'))
    workers=read(gate)['workers']
    progress('production',tiles,workers)
    pending=[t for t in tiles if not passed(t)]
    priority_path=STATE/'priority_tiles.json'
    priority=set(read(priority_path)) if priority_path.exists() else set()
    pending.sort(key=lambda t:(t not in priority,t))
    write(STATE/'queue_order.json',dict(utc=utc(),priority_tiles=sorted(priority),pending_tiles=pending))
    failures=[]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures={pool.submit(one,t,table):t for t in pending}
        for future in as_completed(futures):
            tile=futures[future]
            try:future.result()
            except Exception as exc:failures.append(dict(tile=tile,error=str(exc)))
            progress('production',tiles,workers,failures=failures)
    write(STATE/'production_acceptance.json',dict(passed=not failures,utc=utc(),
        expected=len(tiles),accepted=sum(passed(t) for t in tiles),failures=failures,
        static_requested=False,no_catalogue_tiles=contract['no_catalogue_tiles']))
    subprocess.run([sys.executable,str(ROOT/'make_map.py'),'--state',str(STATE),'--output',str(OUT/'maps')],check=True)
    assert not failures,'Production contains failed tiles; available-data maps are explicitly partial'
    progress('complete',tiles,workers)


def choose_benchmark(table):
    p=STATE/'benchmark_selection.json'
    if p.exists():return read(p)
    from s1grits.burst_cache import BurstCache
    cache=BurstCache(CACHE)
    assets=pd.read_csv(ROOT/'inventory/assets.csv');assets=assets[assets.kind.eq('dynamic')]
    lut=pd.read_parquet(ROOT/'planning/tile_bursts.parquet')
    candidates=table[table.products.between(35,60)&table.dynamic_bytes.between(450_000_000,750_000_000)].copy()
    candidates['distance']=(candidates.dynamic_bytes-600_000_000).abs()
    chosen=[];claimed=set()
    for tile in candidates.sort_values(['distance','products']).index:
        if passed(tile):continue
        ids=set(lut.loc[lut.mgrs_tile_id.eq(tile),'jpl_burst_id'])
        if claimed.intersection(ids):continue
        files=assets[assets.burst_id.isin(ids)]
        if any(cache._paths(url)[0].exists() for url in files.url):continue
        chosen.append(tile);claimed.update(ids)
        if len(chosen)==6:break
    assert len(chosen)==6,'Need six fresh tiles for the concurrency comparison'
    return dict(two=chosen[:2],four=chosen[2:],selection='nearest 600 MB dynamic input, 35-60 products; no existing cache files or shared bursts')


def wave(tiles,workers,table,label):
    available=int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')))*1024
    assert available>workers*24_000_000_000+40_000_000_000
    started=time.monotonic();progress(label,tiles,workers)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(lambda t:one(t,table),tiles):assert result['passed']
    elapsed=time.monotonic()-started
    return dict(tiles=tiles,workers=workers,elapsed_seconds=elapsed,
                catalogue_work_bytes_per_second=int(table.loc[tiles,'dynamic_bytes'].sum())/elapsed)


def one(tile,table):
    target=STATE/'receipts'/(tile+'.json');config=STATE/'configs'/('map_'+tile+'.yaml')
    if passed(tile):
        result=read(target);assert result['config_sha256']==sha(config);return result
    assert shutil.disk_usage(OUT).free>500_000_000_000
    assert shutil.disk_usage(CACHE).free>500_000_000_000
    assert shutil.disk_usage(SPILL).free>100_000_000_000
    started=time.monotonic();write(target,dict(passed=False,stage='running',tile=tile,started_utc=utc()))
    resource=STATE/'logs'/(tile+'_resource.txt')
    with (STATE/'logs'/(tile+'_console.log')).open('a') as log:
        native=subprocess.run(['/usr/bin/time','-v','-o',str(resource),sys.executable,str(ROOT/'frozen_month.py'),str(config)],
            cwd=REPO,stdout=log,stderr=subprocess.STDOUT)
        accepted=native
        if native.returncode==0:
            accepted=subprocess.run([sys.executable,str(ROOT/'accept_map.py'),'--root',str(OUT/'native'/tile),
                '--tile',tile,'--out',str(OUT/'acceptance'/tile),'--dynamic-only'],stdout=log,stderr=subprocess.STDOUT)
    result=dict(passed=native.returncode==0 and accepted.returncode==0,tile=tile,source_root=str(OUT/'native'/tile),
        native_returncode=native.returncode,acceptance_returncode=accepted.returncode,elapsed_seconds=time.monotonic()-started,
        finished_utc=utc(),config_sha256=sha(config),catalogue_products=int(table.loc[tile].products),
        catalogue_dynamic_bytes=int(table.loc[tile].dynamic_bytes),acceptance=str(OUT/'acceptance'/tile/'acceptance.json'),
        peak_rss_bytes=int(re.search(r'Maximum resident set size \(kbytes\):\s*(\d+)',resource.read_text())[1])*1024)
    write(target,result)
    assert result['passed'],f'{tile} failed; see {STATE}/logs/{tile}_console.log'
    return result


def progress(stage,tiles,workers,**extra):
    write(STATE/'progress.json',dict(stage=stage,utc=utc(),workers=workers,total=len(tiles),
        accepted=sum(passed(t) for t in tiles),**extra))
def passed(tile):
    p=STATE/'receipts'/(tile+'.json');return p.exists() and read(p).get('passed',False)
def read(p):return json.loads(p.read_text())
def write(p,v):
    temp=p.with_suffix('.writing');temp.write_text(json.dumps(v,indent=2)+'\n');temp.replace(p)
def freeze(p,v):
    if p.exists():assert read(p)==v
    else:write(p,v)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def utc():return datetime.now(timezone.utc).isoformat()


if __name__=='__main__':
    try:main()
    except Exception as exc:
        STATE.mkdir(exist_ok=True)
        write(STATE/'failure.json',dict(utc=utc(),error=str(exc)))
        traceback.print_exc();sys.exit(3)
