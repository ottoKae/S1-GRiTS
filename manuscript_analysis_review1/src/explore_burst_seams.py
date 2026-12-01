"""Independent point experiment: burst organization, monthly series, frozen CUSUM."""
import argparse
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import time
import warnings

import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import transform

ARMS = ['G_replay', 'FIRST', 'MEAN', 'LOOKS']
MONTHS = pd.date_range('2016-01-01', '2026-06-01', freq='MS').strftime('%Y-%m').tolist()
WINDOWS = {'A18': (18, 3072, 512), 'A120': (120, 3072, 3072),
           'D40': (40, 512, 0), 'D142': (142, 0, 3072)}
GRID = dict(crs='EPSG:32717', transform=[30, 0, 699960, 0, -30, 10000020],
            height=3661, width=3661)
OFFICIAL_SHA = '3662754ca29cbe02d744f9b3c2ea1f2423d21987e17d0d142d6d4fbe690e6947'


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('stage', choices=['points', 'extract', 'realign', 'compose', 'detect'])
    parser.add_argument('root', type=Path)
    parser.add_argument('--analysis', type=Path)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--pilot', action='store_true')
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if args.stage == 'points':
        freeze_points(root, args.analysis)
    elif args.stage == 'extract':
        extract(root, args.pilot)
    elif args.stage == 'realign':
        realign(root)
    elif args.stage == 'compose':
        compose(root)
    else:
        detect(root, args.workers, args.pilot)


def write(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def analysis_indices(points, native_grid):
    """Use the production warp's pixel selection, including cross-UTM approximation."""
    from q1_burst_numeric_pilot import native_point_indices
    from s1grits.scenes.mosaic import _prealign_scenes_to_master_grid, _direct_copy_offsets
    profile = dict(native_grid, transform=rasterio.Affine(*native_grid['transform'][:6]),nodata=np.nan)
    tf = rasterio.Affine(*GRID['transform'])
    if _direct_copy_offsets(profile,tf,GRID['crs']) is not None:
        return native_point_indices(points,GRID,native_grid)
    h,w = native_grid['height'],native_grid['width']
    assert h*w < 2**24, 'Float32 source pixel identities must be exact'
    identity = np.arange(h*w,dtype='f4').reshape(h,w)
    arrays, profiles = _prealign_scenes_to_master_grid([identity],[profile],tf,GRID['crs'],3661,3661)
    ids,rr,cc = native_point_indices(points,GRID,dict(profiles[0],transform=list(profiles[0]['transform'])[:6]))
    source = arrays[0][rr,cc]
    valid = np.isfinite(source)
    rr,cc = np.divmod(source[valid].astype(int),w)
    return ids[valid],rr,cc


def freeze_points(root, analysis):
    from scipy.ndimage import distance_transform_edt
    rng = np.random.default_rng(20261124)
    rows, inputs = [], {}
    tf = rasterio.Affine(*GRID['transform'])
    for tag, (track, row, col) in WINDOWS.items():
        path = analysis / tag / 'VV_support.tif'
        with rasterio.open(path) as ds:
            assert ds.shape == (3661, 3661) and ds.transform == tf
            counts = ds.read(1)
        distance = distance_transform_edt(counts < 2)
        window = np.zeros(counts.shape, dtype=bool)
        window[row:row+512, col:col+512] = True
        strata = {'overlap': counts >= 2,
                  'single_near': (counts == 1) & (distance <= 10),
                  'single_far': (counts == 1) & (distance > 10)}
        for stratum, mask in strata.items():
            candidates = np.argwhere(window & mask)
            for index, (r, c) in enumerate(candidates[rng.choice(len(candidates), 32, replace=False)]):
                x, y = tf * (int(c)+.5, int(r)+.5)
                rows.append(dict(point_id=f'{tag}_{stratum}_{index:02d}', tag=tag, track=track,
                                 stratum=stratum, row=int(r), col=int(c), x=x, y=y,
                                 january_sources=int(counts[r, c]), distance_pixels=float(distance[r, c])))
        inputs[str(path)] = sha(path)
    for label, lon, lat in [('a', -78.34825512113468, -.5579336555825635),
                            ('b', -78.3404447363031, -.5579301042932764)]:
        xx, yy = transform('EPSG:4326', GRID['crs'], [lon], [lat])
        c, r = np.floor(~tf * (xx[0], yy[0])).astype(int)
        x, y = tf * (int(c)+.5, int(r)+.5)
        for tag, track in [('A18', 18), ('A120', 120)]:
            rows.append(dict(point_id=f'GUI_{label}_{tag}', tag=tag, track=track,
                             stratum='GUI_case', row=int(r), col=int(c), x=x, y=y,
                             january_sources=None, distance_pixels=None))
    points = pd.DataFrame(rows)
    assert len(points) == 388 and not points.duplicated(['track', 'row', 'col']).any()
    points.to_csv(root / 'points.csv', index=False)
    write(root / 'contract.json', dict(scope='exploratory; not Q1/Q2 acceptance',
        grid=GRID, arms=ARMS, months=MONTHS, seed=20261124, points=388,
        points_sha256=sha(root/'points.csv'), selection_inputs=inputs,
        official_sha256=OFFICIAL_SHA, platform='Sentinel-1A',
        historical_exact_reconstruction=False, created_utc=datetime.now(timezone.utc).isoformat()))
    print('Frozen 388 point-track series', flush=True)


def extract(root, pilot):
    from q1_burst_numeric_pilot import native_point_indices, sample_partition
    runtime = json.loads((root/'runtime.json').read_text())
    sys.path.insert(0,runtime['core_src'])
    raw, task = Path(runtime['raw']), Path(runtime['task'])
    contract = json.loads((root/'contract.json').read_text())
    assert sha(root/'points.csv') == contract['points_sha256']
    points = pd.read_csv(root/'points.csv')
    products = json.loads((task/'products.json').read_text())
    audit = json.loads((task/'archive_acceptance.json').read_text())
    assert audit['passed'] and audit['completed_products'] == 18419
    chosen, partitions = {}, {}
    for p in products:
        if not p['selected'] or p['platform'] != 'Sentinel-1A':
            continue
        partitions.setdefault(p['partition'], []).append(p)
        if '2016-01-01' <= p['acquisition_utc'] < '2026-07-01':
            key = (p['burst_id'], p['absolute_orbit'])
            rank = (p['processing_date'] or '', p['product_id'])
            if key not in chosen or rank > chosen[key][0]:
                chosen[key] = (rank, p)
    selected = {p['product_id'] for _, p in chosen.values()}
    jobs, grids, used, mappings = [], set(), [], {}
    for key, group in sorted(partitions.items()):
        group.sort(key=lambda p: p['acquisition_utc'])
        subset = points[points.track.eq(group[0]['track'])].reset_index(drop=True)
        grid_id = group[0]['grid_id']
        if grid_id not in mappings:
            mappings[grid_id] = analysis_indices(subset,group[0]['grid'])
        ids, rr, cc = mappings[grid_id]
        times = [i for i, p in enumerate(group) if p['product_id'] in selected]
        if not len(ids) or not times:
            continue
        check = group[0]['grid_id'] not in grids
        grids.add(group[0]['grid_id'])
        jobs.append((key, group, times, ids, rr, cc, subset, raw, check))
        used.extend(group[i] for i in times)
    write(root/'input_identity.json', dict(products_sha256=sha(task/'products.json'),
        archive_acceptance_sha256=sha(task/'archive_acceptance.json'),
        static_index_sha256=sha(task/'static_source_index.json'),
        selected_products=len(used), source_partitions=len(jobs),
        source_policy='latest processing date per S1A/burst/absolute orbit',
        pge_counts=pd.Series([p['pge'] for p in used]).value_counts().to_dict()))
    pd.DataFrame([{k:p[k] for k in ['product_id','burst_id','absolute_orbit','direction','track',
                  'pge','acquisition_utc','processing_date','partition']} for p in used]).to_csv(root/'sources.csv',index=False)
    started = time.monotonic()
    records, checks = [], []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i, (rows, check) in enumerate(pool.map(sample_partition, jobs[:1] if pilot else jobs), 1):
            records.extend(rows)
            checks.append(check)
            if i % 20 == 0 or pilot:
                status = dict(stage='extract', completed=i, total=len(jobs), seconds=time.monotonic()-started)
                write(root/'progress.json', status)
                print(json.dumps(status), flush=True)
    if pilot:
        write(root/'read_pilot.json', dict(passed=True, seconds=time.monotonic()-started, checks=checks,
                                         rows=len(records), planned_partitions=len(jobs)))
        return
    obs = pd.DataFrame(records)
    assert not obs.duplicated(['product_id','point_id','role']).any()
    obs.to_parquet(root/'observations.parquet', index=False)
    pd.DataFrame(checks).to_csv(root/'read_checks.csv',index=False)
    extract_weights(root, obs, points, task, raw)
    write(root/'extract_receipt.json',dict(passed=True,seconds=time.monotonic()-started,rows=len(obs),
        partitions=len(jobs),cog_checked_grids=sum(c['COG_checked'] for c in checks),
        observations_sha256=sha(root/'observations.parquet')))


def extract_weights(root, obs, points, task, raw):
    from s1grits.scenes.mosaic import _prealign_scenes_to_master_grid
    from q1_burst_numeric_pilot import native_point_indices
    static = json.loads((task/'static_source_index.json').read_text())
    weights, assets = [], []
    for burst in sorted(obs.burst_id.unique()):
        candidates = [s for s in static if s['burst_id']==burst and s['platform']=='Sentinel-1A'
                      and s['filename'].endswith('_number_of_looks.tif')]
        s = max(candidates, key=lambda a:(a['processing_date'] or '', a['asset_id']))
        path = raw/s['relative_path']
        assert sha(path) == s['source_sha256']
        subset = points[points.point_id.isin(obs.loc[obs.burst_id.eq(burst),'point_id'].unique())]
        with rasterio.open(path) as ds:
            arrays,profiles = _prealign_scenes_to_master_grid([ds.read(1)],[dict(ds.profile)],
                rasterio.Affine(*GRID['transform']),GRID['crs'],3661,3661)
        ids,rr,cc = native_point_indices(subset,GRID,dict(profiles[0],transform=list(profiles[0]['transform'])[:6]))
        values = np.full(len(subset),np.nan,dtype='f4')
        values[ids] = arrays[0][rr,cc]
        assert not np.any(np.isfinite(values) & (values < 0))
        for point, value in zip(subset.point_id, values):
            weights.append(dict(point_id=point,burst_id=burst,looks=float(value)))
        assets.append(s)
    pd.DataFrame(weights).to_parquet(root/'weights.parquet',index=False)
    write(root/'static_assets.json',assets)


def realign(root):
    """Repair only changed samples after the full-raster parity gate identified a warp mismatch."""
    from q1_burst_numeric_pilot import native_point_indices,sample_partition
    runtime = json.loads((root/'runtime.json').read_text())
    sys.path.insert(0,runtime['core_src'])
    task,raw = Path(runtime['task']),Path(runtime['raw'])
    points = pd.read_csv(root/'points.csv')
    obs = pd.read_parquet(root/'observations.parquet')
    chosen = set(pd.read_csv(root/'sources.csv').product_id)
    partitions = {}
    for p in json.loads((task/'products.json').read_text()):
        if p['selected'] and p['platform']=='Sentinel-1A':
            partitions.setdefault(p['partition'],[]).append(p)
    mappings,checks = {},[]
    started = time.monotonic()
    for key,group in sorted(partitions.items()):
        group.sort(key=lambda p:p['acquisition_utc'])
        times = [i for i,p in enumerate(group) if p['product_id'] in chosen]
        if not times:
            continue
        subset = points[points.track.eq(group[0]['track'])].reset_index(drop=True)
        gid = group[0]['grid_id']
        if gid not in mappings:
            old = dict((int(i),(int(r),int(c))) for i,r,c in zip(*native_point_indices(subset,GRID,group[0]['grid'])))
            new = dict((int(i),(int(r),int(c))) for i,r,c in zip(*analysis_indices(subset,group[0]['grid'])))
            changed = [i for i in set(old)|set(new) if old.get(i)!=new.get(i)]
            mappings[gid] = changed,new
        changed,new = mappings[gid]
        if not changed:
            continue
        ids = np.asarray([i for i in changed if i in new],dtype=int)
        rr = np.asarray([new[i][0] for i in ids]);cc = np.asarray([new[i][1] for i in ids])
        records,check = sample_partition((key,group,times,ids,rr,cc,subset,raw,True))
        checks.append(dict(check,changed_points=len(changed)))
        remove = obs.product_id.isin([group[i]['product_id'] for i in times]) & obs.point_id.isin(subset.point_id.iloc[changed])
        obs = pd.concat([obs.loc[~remove],pd.DataFrame(records)],ignore_index=True)
    assert not obs.duplicated(['product_id','point_id','role']).any()
    for name in ['observations.parquet','weights.parquet']:
        backup = root/('pre_alignment_'+name)
        assert not backup.exists()
        (root/name).rename(backup)
    obs.to_parquet(root/'observations.parquet',index=False)
    extract_weights(root,obs,points,task,raw)
    write(root/'alignment_receipt.json',dict(passed=True,seconds=time.monotonic()-started,
        changed_grid_points={g:len(v[0]) for g,v in mappings.items() if v[0]},checks=checks,
        observations_sha256=sha(root/'observations.parquet'),
        core_mosaic_sha256=sha(Path(runtime['core_src'])/'s1grits/scenes/mosaic.py'),
        explanation='Production whole-footprint GDAL nearest warp differs from inverse point transform at some cross-UTM pixels. Original samples retained.'))
    print('Production alignment repair complete',flush=True)


def compose(root):
    from q3_official_strategy import load_official, official_from_aligned
    runtime = json.loads((root/'runtime.json').read_text())
    official = load_official(runtime['official'], OFFICIAL_SHA)
    points = pd.read_csv(root/'points.csv')
    obs = pd.read_parquet(root/'observations.parquet').merge(pd.read_parquet(root/'weights.parquet'),
                                                           on=['point_id','burst_id'],validate='many_to_one')
    obs.loc[~np.isfinite(obs.power) | obs.power.le(0), 'power'] = np.nan
    obs['month'] = obs.acquisition_utc.str[:7]
    event_rows, parity = [], []
    monthly = np.full((len(points),4,2,126),np.nan,dtype='f4')
    metrics = dict(prepared_input_bytes=0, official_calls=0, source_counts=[],official_mosaic_s=0.,adapter_s=0.)
    started = time.monotonic()
    for tag, (track, _, _) in WINDOWS.items():
        subset = points[points.track.eq(track)]
        ids = subset.point_id.tolist()
        pack_grid = dict(GRID, height=1, width=len(ids))
        tf = rasterio.Affine(*GRID['transform'])
        part = obs[obs.track.eq(track)]
        event_values, event_months = [], []
        for orbit, event in part.groupby('absolute_orbit',sort=True):
            assert event.month.nunique()==1, 'A physical orbit crosses a calendar boundary; handle explicitly'
            event_months.append(event.month.iloc[0])
            bursts = sorted(event.burst_id.unique())
            result = np.full((3,2,len(ids)),np.nan,dtype='f4')
            for b, role in enumerate(['vv','vh']):
                rows = event[event.role.eq(role)]
                power = rows.pivot(index='burst_id',columns='point_id',values='power').reindex(index=bursts,columns=ids).to_numpy(dtype='f4')
                looks = rows.pivot(index='burst_id',columns='point_id',values='looks').reindex(index=bursts,columns=ids).to_numpy(dtype='f4')
                n = np.isfinite(power).sum(axis=0)
                k = (np.isfinite(power)&np.isfinite(looks)&(looks>0)).sum(axis=0)
                for a, arm in enumerate(ARMS[1:]):
                    candidates = [(p[None,:].copy(),w[None,:].copy() if arm=='LOOKS' else None,tf)
                                  for p,w in zip(power,looks)]
                    with redirect_stdout(io.StringIO()):
                        result[a,b] = official_from_aligned(official,candidates,pack_grid,
                                                           'first' if arm=='FIRST' else 'average',metrics)[0]
                single = (n==1)&(k==1)
                np.testing.assert_allclose(result[0,b,single],result[1,b,single],rtol=2e-6,atol=1e-8)
                np.testing.assert_allclose(result[0,b,single],result[2,b,single],rtol=2e-6,atol=1e-8)
                for j, point in enumerate(ids):
                    event_rows.append(dict(point_id=point,track=track,absolute_orbit=int(orbit),
                        month=event_months[-1],role=role,sources=int(n[j]),weighted_sources=int(k[j]),
                        first_burst=bursts[int(np.flatnonzero(np.isfinite(power[:,j]))[0])] if n[j] else None))
                jan_orbits = {'A18':62740,'A120':62667,'D40':62587,'D142':62689}
                if orbit == jan_orbits[tag]:
                    path = Path(runtime['january_analysis'])/tag/f'{role.upper()}_comparison.tif'
                    with rasterio.open(path) as ds:
                        expected = np.asarray(list(ds.sample(zip(subset.x,subset.y),indexes=[1,2,3]))).T
                    actual = 10*np.log10(result[:,b])
                    valid = np.isfinite(expected)
                    assert valid.sum() > 0
                    np.testing.assert_allclose(actual[valid],expected[valid],rtol=0,atol=2e-5)
                    parity.append(dict(tag=tag,role=role,values=int(valid.sum()),
                                       max_error_db=float(np.max(np.abs(actual[valid]-expected[valid])))))
            event_values.append(result)
        event_values = np.stack(event_values)
        for m, month in enumerate(MONTHS):
            event_mask = np.asarray(event_months)==month
            for b, role in enumerate(['vv','vh']):
                rows = part[part.month.eq(month)&part.role.eq(role)]
                # The historical organization counts burst contributions, not independent acquisitions.
                direct = rows.pivot(index='product_id',columns='point_id',values='power').reindex(columns=ids).to_numpy(dtype='f4')
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore',RuntimeWarning)
                    if len(direct):
                        monthly[subset.index,0,b,m] = np.nanmedian(direct,axis=0)
                    if event_mask.any():
                        monthly[subset.index,1:,b,m] = np.nanmedian(event_values[event_mask,:,b,:],axis=0).T
        print(json.dumps(dict(stage='compose',track=track,events=len(event_months),seconds=time.monotonic()-started)),flush=True)
    assert len(parity)==8
    np.save(root/'monthly_power.npy',monthly)
    pd.DataFrame(event_rows).to_parquet(root/'event_support.parquet',index=False)
    joint = np.isfinite(monthly).all(axis=2)&(monthly>0).all(axis=2)
    common = joint.all(axis=1)
    db = np.where(common[:,None,:],10*np.log10(monthly[:,:,0,:]),np.nan)
    np.save(root/'detector_values.npy',db.reshape(-1,126))
    pd.DataFrame([dict(point_id=p.point_id,track=p.track,stratum=p.stratum,arm=arm,
        valid_months=int(joint[i,a].sum()),common_months=int(common[i].sum()))
        for i,p in points.iterrows() for a,arm in enumerate(ARMS)]).to_csv(root/'monthly_support.csv',index=False)
    pd.DataFrame(parity).to_csv(root/'january_parity.csv',index=False)
    write(root/'compose_receipt.json',dict(passed=True,seconds=time.monotonic()-started,
        official_metrics=metrics,parity=parity,points=len(points),months=126,
        values_sha256=sha(root/'detector_values.npy')))


def detector_init(engine_path, values_path, config_path):
    global ENGINE
    spec = importlib.util.spec_from_file_location('explore_frozen_detector',engine_path)
    ENGINE = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ENGINE)
    ENGINE.initialize(values_path,config_path)


def detector_point(job):
    i, point = job
    rows, cache = [], {}
    for a, arm in enumerate(ARMS):
        index = 4*i+a
        key = ENGINE.STATE['values'][index].tobytes()
        if key not in cache:
            cache[key] = json.loads(ENGINE.batch([(point,point,index)])[0][1])
        payload = dict(cache[key],arm=arm,series_index=index)
        rows.append(payload)
    return rows


def detect(root, workers, pilot):
    runtime = json.loads((root/'runtime.json').read_text())
    points = pd.read_csv(root/'points.csv')
    jobs = list(enumerate(points.point_id))
    if pilot:
        jobs = [next((i,p) for i,p in jobs if p==f'{tag}_overlap_00') for tag in WINDOWS]
    output = root/('detector_pilot.jsonl' if pilot else 'detector_results.jsonl')
    started = time.monotonic()
    with ProcessPoolExecutor(max_workers=workers,initializer=detector_init,
            initargs=(runtime['engine'],str(root/'detector_values.npy'),runtime['config'])) as pool, output.open('w') as handle:
        for i, rows in enumerate(pool.map(detector_point,jobs,chunksize=1),1):
            for row in rows:
                handle.write(json.dumps(row,allow_nan=False)+'\n')
            handle.flush()
            if i%16==0 or pilot or i==len(jobs):
                status=dict(stage='detect_pilot' if pilot else 'detect',completed=i,total=len(jobs),seconds=time.monotonic()-started)
                write(root/'progress.json',status)
                print(json.dumps(status),flush=True)
    write(root/('detector_pilot_receipt.json' if pilot else 'detector_receipt.json'),
          dict(passed=True,points=len(jobs),series=4*len(jobs),seconds=time.monotonic()-started,
               paired_seed_identity=True,scope='pixel detector only; no B20 spatial aggregation',
               engine_sha256=sha(Path(runtime['engine'])),config_sha256=sha(Path(runtime['config']))))


if __name__ == '__main__':
    main()
