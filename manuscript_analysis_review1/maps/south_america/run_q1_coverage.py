"""Checkpointed January-first native monthly download and coverage mosaic."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import traceback
import geopandas as gpd
import pandas as pd
from shapely.geometry import shape
import yaml
from burst_archive_inventory import query_cached
from render_job import render_config

ROOT=Path(__file__).parent
STATE=ROOT/'q1_coverage_20261119'
OUT=Path('/srv/s1grits/volumes/hdd16/S1-GRiTS_SouthAmerica_2026Q1_coverage_20261119')
CACHE=Path('/srv/s1grits/volumes/hdda/S1-GRiTS_SouthAmerica_202601_pilot_20261118/cache')
ACTIVE_CACHE=Path('/srv/s1grits/volumes/hdd16/S1-GRiTS_SouthAmerica_2026Q1_cache_20261121')
SPILL=Path('/srv/s1grits/spill/south_america_q1_20261119')
REPO=Path('/srv/s1grits/volumes/hddb/S1-GRiTS')
MONTHS=['2026-01','2026-02','2026-03']


def main():
    for p in [STATE,OUT,SPILL,ACTIVE_CACHE,STATE/'receipts',STATE/'jobs',STATE/'catalogue',OUT/'tiles']:
        p.mkdir(parents=True,exist_ok=True)
    revision=subprocess.check_output(['git','-C',str(REPO),'rev-parse','HEAD'],text=True).strip()
    assert revision=='902232eab9c8611db24bbc4b2c8f37f4a7206197'
    tiles=gpd.read_parquet(ROOT/'planning/tiles.parquet').to_crs(4326)
    land=shape(read(ROOT/'planning/south_america.geojson')['geometry'])
    contract=dict(months=MONTHS,tiles=sorted(tiles.mgrs_tile_id),revision=revision,bands=['VV','VH'],resolution_m=30,
        priority='month ascending; within month DESC before ASC, platform lexical, track ascending; joint-valid VV/VH',
        static=False,tv=False,contrast=False,output=str(OUT),cache=str(CACHE),workers=4,http_workers_each=2,
        input='native power-domain monthly median per isolated platform/direction/track; no quarterly median',
        coverage='valid pixels inside existing Natural Earth land boundary; remaining holes explicitly retained')
    freeze(STATE/'contract.json',contract)
    workers_count=6
    write(STATE/'runtime_tuning.json',dict(workers=workers_count,http_workers_each=2,utc=utc(),
        active_cache=str(ACTIVE_CACHE),previous_cache=str(CACHE),
        reason='Six workers; future cache writes moved to 16TB disk; original cache and science contract retained'))
    old=read(Path('/srv/s1grits/volumes/hdd16/S1-GRiTS_SouthAmerica_202601_map_20261118/maps/map_acceptance.json'))
    reused=defaultdict(dict)
    for source in old['sources']:
        track=int(source['group'].split('TK')[-1])
        reused[source['tile']][('Sentinel-1A','DESCENDING',track)]=source['cog']
    regions=read(ROOT/'planning/query_regions.json')['regions']
    # February/March catalogue requests overlap useful January native downloads.
    with ThreadPoolExecutor(max_workers=2) as inventory_pool:
        catalogues={m:inventory_pool.submit(catalogue,m,regions,tiles) for m in MONTHS[1:]}
        january=catalogue(MONTHS[0],regions,tiles)
        pending=[r for r in tiles.itertuples() if not (STATE/'receipts'/(r.mgrs_tile_id+'.json')).exists()]
        pending.sort(key=lambda r:(r.mgrs_tile_id in reused,not bool(january.get(r.mgrs_tile_id)),r.mgrs_tile_id))
        write(STATE/'progress.json',dict(stage='pilot_then_production',total=len(tiles),pending=len(pending),utc=utc()))
        if pending and not (STATE/'pilot_acceptance.json').exists():
            first=next(r for r in pending if january.get(r.mgrs_tile_id))
            # A real native group must pass resolver/COG acceptance before four-way production.
            identity,features=sorted(january[first.mgrs_tile_id].items(),key=lambda kv:priority(kv[0]))[0]
            result=native_job(first.mgrs_tile_id,int(first.utm_epsg),MONTHS[0],identity,features)
            assert result['available'],'Pilot produced no jointly valid pixels; inspect its native log'
            write(STATE/'pilot_acceptance.json',dict(passed=True,tile=first.mgrs_tile_id,result=result,utc=utc()))
        failures=[]
        with ThreadPoolExecutor(max_workers=workers_count) as workers:
            futures={workers.submit(one_tile,row,land,january,catalogues,reused):row.mgrs_tile_id for row in pending}
            for future in as_completed(futures):
                tile=futures[future]
                try:future.result()
                except Exception as exc:
                    failures.append(dict(tile=tile,error=str(exc)))
                    write(STATE/'receipts'/(tile+'.failed.json'),dict(tile=tile,error=str(exc),utc=utc()))
                write(STATE/'progress.json',dict(stage='production',utc=utc(),total=len(tiles),
                    completed=len([p for p in (STATE/'receipts').glob('*.json') if not p.name.endswith('.failed.json')]),failures=failures))
    write(STATE/'production_acceptance.json',dict(computation_complete=not failures,failures=failures,utc=utc()))
    subprocess.run([sys.executable,str(ROOT/'q1_coverage_render.py'),'--state',str(STATE),'--output',str(OUT/'maps')],check=True)
    assert not failures,'Some tiles failed; partial results preserved for resume'
    write(STATE/'progress.json',dict(stage='complete',total=len(tiles),completed=len(tiles),utc=utc()))


def catalogue(month,regions,tiles):
    folder=STATE/'catalogue'/month;folder.mkdir(exist_ok=True)
    target=folder/'selected_features.json'
    if month=='2026-01':
        target=ROOT/'coverage_expansion_20261119/selected_features.json'
    if target.exists():
        selected=read(target)
    else:
        end=(pd.Timestamp(month+'-01')+pd.offsets.MonthBegin(1)).strftime('%Y-%m-%dT00:00:00Z')
        specs=[dict(dataset='OPERA-S1',processingLevel='RTC',intersectsWith=shape(r).wkt,
                    start=month+'-01T00:00:00Z',end=end) for r in regions]
        chosen={}
        with ThreadPoolExecutor(max_workers=2) as pool:
            queries=[pool.submit(query_cached,spec,folder/f'query_{i}.json') for i,spec in enumerate(specs)]
            for i,future in enumerate(as_completed(queries),1):
                snapshot=future.result();assert snapshot['complete']
                for feature in snapshot['features']:
                    p=feature['properties']
                    if not all(b in str(p.get('polarization','')) for b in ['VV','VH']):continue
                    if p['flightDirection'] not in ['ASCENDING','DESCENDING']:continue
                    if not (month+'-01T00:00:00Z'<=p['startTime']<end):continue
                    key=(p['platform'],p['operaBurstID'],p['orbit'])
                    rank=(p.get('processingDate') or '',p['sceneName'])
                    if key not in chosen or rank>chosen[key][0]:chosen[key]=(rank,feature)
                write(folder/'progress.json',dict(completed=i,total=len(specs),utc=utc()))
        selected=[v[1] for v in chosen.values()];write(target,selected)
    assert selected and all(f['properties']['startTime'].startswith(month) for f in selected)
    frame=gpd.GeoDataFrame(geometry=[shape(f['geometry']) for f in selected],crs=4326)
    joined=gpd.sjoin(tiles[['mgrs_tile_id','geometry']],frame,predicate='intersects',how='inner')
    groups=defaultdict(lambda:defaultdict(list))
    for tile,index in zip(joined.mgrs_tile_id,joined.index_right):
        feature=selected[int(index)];p=feature['properties']
        groups[tile][(p['platform'],p['flightDirection'],int(p['pathNumber']))].append(feature)
    write(folder/'acceptance.json',dict(complete=True,month=month,products=len(selected),tiles=len(groups),utc=utc(),
        selected_sha256=sha(target),scope='Full monthly metadata; imagery downloaded only for uncovered land'))
    return groups


def one_tile(row,land,january,catalogues,reused):
    from q1_coverage_mosaic import build_tile,could_fill,split_months
    tile=row.mgrs_tile_id;epsg=int(row.utm_epsg);output=OUT/'tiles'/(tile+'.tif')
    sources=[];report=None;unavailable=[]
    for month in MONTHS:
        groups=january.get(tile,{}) if month==MONTHS[0] else catalogues[month].result().get(tile,{})
        # Keep legacy accepted January groups even where the newer land-filtered catalogue omitted ocean-edge inputs.
        if month==MONTHS[0]:groups={**{key:[] for key in reused.get(tile,{})},**groups}
        for identity,features in sorted(groups.items(),key=lambda kv:priority(kv[0])):
            if report is not None and report['missing_land_pixels']==0:break
            existing=reused.get(tile,{}).get(identity) if month==MONTHS[0] else None
            if existing:
                path=existing
            else:
                if not features:continue
                if report is not None and not could_fill(output,[f['geometry'] for f in features],land):continue
                result=native_job(tile,epsg,month,identity,features)
                if not result['available']:
                    unavailable.append(result)
                    continue
                path=result['cog']
            sources.append(dict(path=str(path),month=month,platform=identity[0],direction=identity[1],track=identity[2]))
            report=build_tile(tile,epsg,sources,output,land)
        if report is not None and report['missing_land_pixels']==0:break
    if report is None:report=build_tile(tile,epsg,[],output,land)
    month_outputs=split_months(output)
    write(STATE/'receipts'/(tile+'.json'),dict(passed=True,tile=tile,epsg=epsg,output=str(output),
        sources=sources,month_outputs=month_outputs,coverage=report,unavailable_native_groups=unavailable,utc=utc()))


def native_job(tile,epsg,month,identity,features):
    platform,direction,track=identity
    name=f'{tile}_{month}_{platform}_{direction}_TK{track}'
    job=STATE/'jobs'/name;job.mkdir(exist_ok=True)
    config=job/'config.yaml';inputs=job/'features.json';receipt=job/'acceptance.json'
    freeze(inputs,features)
    if receipt.exists():
        result=read(receipt);assert result['features_sha256']==sha(inputs);return result
    assert shutil.disk_usage(OUT).free>1_000_000_000_000,'Output disk reserve below 1TB'
    assert shutil.disk_usage(ACTIVE_CACHE).free>500_000_000_000,'Cache disk reserve below 500GB'
    assert shutil.disk_usage(SPILL).free>100_000_000_000,'Spill reserve below 100GB'
    template=yaml.safe_load((ROOT/'native_template.yaml').read_text())
    spec=dict(execution_mode='independent_roots',stage_root=str(OUT/'native'/name),flight_direction=direction,
        polarization='VV+VH',min_tile_coverage_frac=0,target_resolution=30,max_download_workers=2,
        min_free_gb=1000,include_static=False,remote_log_dir=str(job))
    cfg=render_config(template,spec,tile,dict(name=month,years=[int(month[:4])],months=[int(month[-2:])]))
    cfg['metadata']['product_config']=str(REPO/'config/s1grits_products.yaml')
    cfg['memory'].update(max_memory_gb=24,batch_spill=True,spill_dir=str(SPILL/name),burst_cache_dir=str(ACTIVE_CACHE),
                         windowed_burst_reads=False,max_failed_ratio=0.)
    cfg['processing'].update(features_ratio=False,features_rvi=False,features_glcm=False,tile_clip=True,
                             incomplete_acquisition='skip',interior_hole_max_frac=.1)
    cfg['processing']['monthly'].update(generate_cog=True,generate_preview=False,blockwise_threads=1)
    cfg['output']['formats'].update(cog=True,preview=False)
    cfg['query'].update(max_workers=1,footprint_lookback_months=0)
    config.write_text(yaml.safe_dump(cfg,sort_keys=False))
    with (job/'console.log').open('a') as log:
        ledger=job/'query_identity.jsonl'
        ledger_offset=ledger.stat().st_size if ledger.exists() else 0
        completed=subprocess.run([sys.executable,str(ROOT/'q1_coverage_native.py'),'--config',str(config),
            '--features',str(inputs),'--ledger',str(ledger)],cwd=REPO,stdout=log,stderr=subprocess.STDOUT)
    if completed.returncode:
        summary=Path(cfg['output']['base_dir'])/'run_summary.json'
        queries=[]
        if ledger.exists():
            with ledger.open('rb') as stream:
                stream.seek(ledger_offset)
                queries=[json.loads(line) for line in stream if line.strip()]
        if summary.exists() and empty_native_selection(read(summary),tile,queries):
            assert not list(Path(cfg['output']['base_dir']).rglob('catalog.parquet'))
            result=dict(passed=True,available=False,tile=tile,month=month,direction=direction,track=track,
                classification='frozen_candidates_not_in_native_burst_selection',native_returncode=completed.returncode,
                summary=str(summary),features_sha256=sha(inputs),config_sha256=sha(config),utc=utc())
            write(receipt,result)
            return result
        completed.check_returncode()
    from q1_coverage_accept import accept
    result=accept(Path(cfg['output']['base_dir']),tile,month,direction,track,epsg)
    result.update(features_sha256=sha(inputs),config_sha256=sha(config),utc=utc())
    write(receipt,result)
    return result


def priority(identity):
    platform,direction,track=identity
    return (0 if direction=='DESCENDING' else 1,platform,track)


def empty_native_selection(summary,tile,queries):
    return (summary.get('n_tiles')==1 and summary.get('n_failed')==1
            and summary.get('tiles',{}).get(tile,{}).get('error')=='No data available'
            and bool(queries) and all(q.get('product_ids')==[] for q in queries))


def read(path):return json.loads(path.read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def utc():return datetime.now(timezone.utc).isoformat()
def write(path,value):
    temp=path.with_suffix('.writing');temp.write_text(json.dumps(value,indent=2)+'\n');temp.replace(path)
def freeze(path,value):
    if path.exists():assert read(path)==value,'Frozen input changed: '+str(path)
    else:write(path,value)


if __name__=='__main__':
    try:main()
    except Exception as exc:
        STATE.mkdir(exist_ok=True);write(STATE/'failure.json',dict(error=str(exc),utc=utc()));traceback.print_exc();sys.exit(3)
