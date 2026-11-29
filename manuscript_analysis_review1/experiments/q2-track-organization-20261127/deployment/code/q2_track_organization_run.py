"""Run frozen, pixelwise track-subset comparisons from native burst archives."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
from itertools import combinations
import json
from pathlib import Path
import resource
import time
import warnings
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import transform

from q2_track_organization_metrics import annual_comparison
from q2_track_organization_read import prepare_source_plan, read_monthly

CLASSES = ['Oil Palm', 'Banana', 'Paddy', 'Maize', 'Soybean', 'Teak', 'Native forest', 'Paramo']
MONTHS = pd.period_range('2017-01', '2025-12', freq='M').astype(str).tolist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config', type=Path)
    parser.add_argument('--stage', choices=['prepare', 'pilot', 'run'], required=True)
    parser.add_argument('--workers', type=int, default=2)
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text())
    out = Path(cfg['out'])
    out.mkdir(parents=True, exist_ok=True)
    if args.stage == 'prepare':
        prepare(cfg, args.config)
        return
    contract = json.loads((out/'contract.json').read_text())
    assert contract['config_sha256'] == sha(args.config)
    assert all(sha(Path(__file__).with_name(n)) == h for n, h in contract['code'].items())
    assert sha(out/'source_plan.json') == contract['source_plan_sha256']
    assert sha(Path(cfg['frame'])/'class_mask.tif') == contract['mask_sha256']
    if args.stage == 'pilot':
        pilot(cfg, contract)
        return
    accepted = json.loads((out/'pilot_acceptance.json').read_text())
    assert accepted['passed'] and accepted['contract_sha256'] == sha(out/'contract.json')
    import fcntl
    with (out/'runner.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        started = time.monotonic()
        tasks = contract['tasks']
        receipts, pending = [], []
        for task in tasks:
            receipt = out/'blocks'/task['name']/'complete.json'
            if receipt.exists():
                prior = json.loads(receipt.read_text())
                assert prior['contract_sha256'] == sha(out/'contract.json') and prior['passed']
                assert all(sha(receipt.parent/n) == h for n, h in prior['files'].items())
                receipts.append(prior)
            else:
                pending.append(task)
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(compute_block, cfg, contract, task):task for task in pending}
            for future in as_completed(futures):
                receipts.append(future.result())
                status = dict(tile=cfg['tile'], completed=len(receipts), total=len(tasks),
                              workers=args.workers, elapsed_seconds=time.monotonic()-started)
                write(out/'progress.json', status)
                print(json.dumps(status), flush=True)
        summarize(out, contract, receipts)


def prepare(cfg, config_path):
    out = Path(cfg['out'])
    archive = Path(cfg['archive'])
    audit = json.loads((archive/'archive_acceptance.json').read_text())
    assert audit['passed']
    products = json.loads((archive/'products.json').read_text())
    monthly_contract = json.loads((Path(cfg['products'])/'contract.json').read_text())
    grid = monthly_contract['grid']
    with rasterio.open(Path(cfg['frame'])/'class_mask.tif') as ds:
        assert list(ds.shape) == grid['shape'] and ds.crs.to_string() == grid['crs']
        assert list(ds.transform)[:6] == grid['transform']
        labels = ds.read(1)
    assert set(np.unique(labels)) <= set(range(9)) | {255}
    tracks = cfg['tracks']
    subsets = [list(s) for k in range(1, len(tracks)+1) for s in combinations(tracks, k)]
    plan = prepare_source_plan(products, Path(cfg['raw']), tracks)
    if (out/'source_plan.json').exists():
        assert json.loads((out/'source_plan.json').read_text()) == plan
    else:
        write(out/'source_plan.json', plan)
    tasks = []
    for y in range((labels.shape[0]+511)//512):
        for x in range((labels.shape[1]+511)//512):
            mask = labels[y*512:(y+1)*512, x*512:(x+1)*512]
            count = int(((mask > 0) & (mask < 255)).sum())
            if count:
                tasks.extend(dict(name=f'y{y}_x{x}_{role}', block=[y,x], role=role, pixels=count)
                             for role in ['vv','vh'])
    code = ['q2_track_organization_run.py', 'q2_track_organization_read.py',
            'q2_track_organization_metrics.py', 'q2_annual_fast.py', 'q1_native_block_pilot.py',
            'q1_burst_numeric_pilot.py', 'q1_pairing.py', 'q1_statistics.py', 'e1_preflight.py']
    contract = dict(tile=cfg['tile'], config_sha256=sha(config_path), grid=grid,
        tracks=tracks, subsets=subsets, months=MONTHS, classes=CLASSES, tasks=tasks,
        source_plan_sha256=sha(out/'source_plan.json'), archive_sha256=sha(archive/'products.json'),
        archive_acceptance_sha256=sha(archive/'archive_acceptance.json'),
        mask_sha256=sha(Path(cfg['frame'])/'class_mask.tif'),
        code={n:sha(Path(__file__).with_name(n)) for n in code},
        mapping='Exact target pixel centre to containing native pixel; all subsets rebuilt identically',
        monthly='All finite positive selected burst samples; float32 linear median then 10log10',
        source_policy='Sentinel-1A; latest selected processing per burst and physical orbit; 2017-2025',
        annual='D: median adjacent-year same-month differences; R: Q90-Q10; >=9 common months and all quarters',
        support='Common months of mixture and all members; family spatial mask: every member observed at least once',
        statistics='Equal eligible pixel-year weights; per-member signed and absolute deltas retained')
    if (out/'contract.json').exists():
        assert json.loads((out/'contract.json').read_text()) == contract
    else:
        write(out/'contract.json', contract)
    print(json.dumps(dict(tile=cfg['tile'], subsets=len(subsets), tasks=len(tasks),
                         products=sum(len(j['entries']) for j in plan))), flush=True)


def compute_block(cfg, contract, task):
    started = time.monotonic()
    out = Path(cfg['out'])
    folder = out/'blocks'/task['name']
    folder.mkdir(parents=True, exist_ok=True)
    by, bx = task['block']
    with rasterio.open(Path(cfg['frame'])/'class_mask.tif') as ds:
        labels = ds.read(1, window=rasterio.windows.Window(bx*512, by*512,
                         min(512,ds.width-bx*512), min(512,ds.height-by*512)))
    indices = np.flatnonzero((labels.ravel()>0) & (labels.ravel()<255))
    codes = labels.ravel()[indices]
    plan = json.loads((out/'source_plan.json').read_text())
    def progress(value):
        if value.get('month_index', -1) % 12 == 11:
            write(folder/'progress.json', dict(value, elapsed_seconds=time.monotonic()-started))
    monthly, counts = read_monthly(plan, Path(cfg['raw']), contract['grid'], task['block'],
                                  indices, task['role'], contract['subsets'], contract['tracks'], progress)
    read_seconds = time.monotonic()-started
    save_arrays(folder/'monthly.npz', pixel_indices=indices, class_code=codes,
                monthly_db=monthly, source_counts=counts)
    rows, support_rows = [], []
    for si, subset in enumerate(contract['subsets']):
        if len(subset) < 2:
            continue
        member_indices = [contract['tracks'].index(t) for t in subset]
        spatial = (counts[member_indices].sum(axis=1)>0).all(axis=0)
        family = '+'.join(subset)
        if spatial.any():
            members = monthly[member_indices][:,:,spatial]
            features = annual_comparison(monthly[si][:,spatial], members)
            save_arrays(folder/(family+'.npz'), pixel_indices=indices[spatial], **features)
        else:
            features = None
        class_codes = codes[spatial]
        for ci, label in enumerate(CLASSES, 1):
            selected = class_codes == ci
            reference_pixels = int(selected.sum())
            for mi, member in enumerate(subset):
                base = dict(tile=cfg['tile'], role=task['role'], combination=family,
                            member=member, class_name=label, reference_pixels=reference_pixels)
                for yi, year in enumerate(range(2017,2026)):
                    for metric in ['D','R']:
                        values = (features['delta_'+metric][mi,yi,selected] if features is not None else np.array([]))
                        values = values[np.isfinite(values)]
                        rows.append(dict(base,year=year,metric=metric,eligible_pixels=len(values),
                            sum=float(values.sum()),sum_abs=float(np.abs(values).sum()),
                            positive=int((values>0).sum()),negative=int((values<0).sum()),zero=int((values==0).sum())))
                    support = dict(base,year=year)
                    for name, arr_index in [('native_n',mi+1),('native_eligible_R',mi+1),('native_eligible_D',mi+1)]:
                        support[name] = int(features[name][arr_index,yi,selected].sum()) if features is not None else 0
                        support['mixed_'+name] = int(features[name][0,yi,selected].sum()) if features is not None else 0
                    support['added_months'] = int(features['added_months'][mi,yi,selected].sum()) if features is not None else 0
                    support['eligible_pixels_any_year_R'] = int(features['eligible_R'][:,selected].any(axis=0).sum()) if features is not None else 0
                    support['eligible_pixels_any_year_D'] = int(features['eligible_D'][:,selected].any(axis=0).sum()) if features is not None else 0
                    support_rows.append(support)
        del features
    pd.DataFrame(rows).to_csv(folder/'annual_summary.csv', index=False)
    pd.DataFrame(support_rows).to_csv(folder/'support_summary.csv', index=False)
    files = {p.name:sha(p) for p in folder.iterdir() if p.suffix in ['.npz','.csv']}
    receipt = dict(passed=True,task=task,contract_sha256=sha(out/'contract.json'),files=files,
        pixels=len(indices),read_seconds=read_seconds,elapsed_seconds=time.monotonic()-started,
        peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,
        output_bytes=sum((folder/n).stat().st_size for n in files))
    write(folder/'complete.json', receipt)
    return receipt


def pilot(cfg, contract):
    """Check monthly mixing independently against TIFF samples, then one real block."""
    out = Path(cfg['out'])
    plan = json.loads((out/'source_plan.json').read_text())
    grid = contract['grid']
    points = pd.read_csv(cfg['points'])
    points = points.drop_duplicates(['row','col']).set_index('point_id').loc[cfg['pilot_points']].reset_index()
    # Fixed spatial draw order, not selected by response magnitude.
    first_block = tuple((points.iloc[0][['row','col']].to_numpy(int)//512).tolist())
    pts = points[(points.row//512==first_block[0])&(points.col//512==first_block[1])]
    assert len(pts)==len(points), 'Pilot points must share the frozen resource block'
    width = min(512,grid['shape'][1]-first_block[1]*512)
    indices = ((pts.row-first_block[0]*512)*width+pts.col-first_block[1]*512).to_numpy(int)
    months = ['2017-01','2018-01','2020-07','2024-01','2025-12']
    checks, annual_checks = [], 0
    for role in ['vv','vh']:
        monthly, counts = read_monthly(plan, Path(cfg['raw']), grid, first_block, indices,
                                      role, contract['subsets'], contract['tracks'])
        for month in months:
            index = MONTHS.index(month)
            samples, track_ids = [], []
            for job in plan:
                for entry in job['entries']:
                    if entry['month_index'] != index or role not in entry['roles']:
                        continue
                    with rasterio.open(Path(cfg['raw'])/entry['roles'][role]['relative_path']) as ds:
                        xx = grid['transform'][2]+(pts.col.to_numpy()+.5)*grid['transform'][0]
                        yy = grid['transform'][5]+(pts.row.to_numpy()+.5)*grid['transform'][4]
                        x,y = transform(grid['crs'],ds.crs,xx,yy)
                        sample = np.array([v[0] if not np.ma.is_masked(v[0]) else np.nan for v in ds.sample(zip(x,y),masked=True)], dtype='float32')
                        sample[~np.isfinite(sample)|(sample<=0)] = np.nan
                        samples.append(sample)
                        track_ids.append(job['track'])
            samples = np.stack(samples) if samples else np.empty((0,len(pts)),dtype='float32')
            track_ids = np.array(track_ids)
            for ti, track in enumerate(contract['tracks']):
                expected_count = np.isfinite(samples[track_ids==track]).sum(axis=0)
                np.testing.assert_array_equal(counts[ti,index],expected_count)
            for si, subset in enumerate(contract['subsets']):
                vals = samples[np.isin(track_ids,subset)]
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore',RuntimeWarning)
                    expected = 10*np.log10(np.nanmedian(vals,axis=0).astype('float32')) if len(vals) else np.full(len(pts),np.nan)
                np.testing.assert_allclose(monthly[si,index],expected,atol=2e-5,rtol=0,equal_nan=True)
                checks.append(dict(role=role,month=month,combination='+'.join(subset),
                                   finite_values=int(np.isfinite(expected).sum())))
        for si, subset in enumerate(contract['subsets']):
            if len(subset)<2:
                continue
            member_ids=[contract['tracks'].index(t) for t in subset]
            result=annual_comparison(monthly[si], monthly[member_ids])
            values=monthly[[si]+member_ids].astype(float).reshape(len(subset)+1,9,12,-1)
            common=np.isfinite(values).all(axis=0)
            for yi in range(9):
                for pi in range(len(pts)):
                    use=common[yi,:,pi]
                    qualified=use.sum()>=9 and use.reshape(4,3).any(axis=1).all()
                    assert result['eligible_R'][yi,pi]==qualified
                    if qualified:
                        quantiles=np.quantile(values[:,yi,use,pi],[.1,.9],axis=1,method='linear')
                        np.testing.assert_allclose(result['R'][:,yi,pi],quantiles[1]-quantiles[0],atol=1e-12,rtol=0)
                    previous=use & common[yi-1,:,pi] if yi else np.zeros(12,dtype=bool)
                    qualified=previous.sum()>=9 and previous.reshape(4,3).any(axis=1).all()
                    assert result['eligible_D'][yi,pi]==qualified
                    if qualified:
                        difference=values[:,yi,previous,pi]-values[:,yi-1,previous,pi]
                        np.testing.assert_allclose(result['D'][:,yi,pi],np.median(difference,axis=1),atol=1e-12,rtol=0)
                    annual_checks+=1
    task = next(t for t in contract['tasks'] if tuple(t['block'])==first_block and t['role']=='vv')
    block = compute_block(cfg,contract,task)
    receipt = dict(passed=True,contract_sha256=sha(out/'contract.json'),points=pts.point_id.tolist(),
                   checks=checks,annual_checks=annual_checks,block=block,
                   scope='Independent native TIFF pixel samples vs Zarr monthly subsets, plus one full reference-mask block')
    assert sum(c['finite_values'] for c in checks)>0
    write(out/'pilot_acceptance.json',receipt)
    print(json.dumps(dict(tile=cfg['tile'],pilot_passed=True,seconds=block['elapsed_seconds'],
                         peak_rss_bytes=block['peak_rss_bytes'])),flush=True)


def summarize(out, contract, receipts):
    keys = ['tile','role','combination','member','class_name','year','metric']
    frames = [pd.read_csv(out/'blocks'/r['task']['name']/'annual_summary.csv') for r in receipts]
    table = pd.concat(frames,ignore_index=True).groupby(keys,as_index=False).sum(numeric_only=True)
    table['mean'] = table['sum']/table.eligible_pixels.replace(0,np.nan)
    table['mean_abs'] = table.sum_abs/table.eligible_pixels.replace(0,np.nan)
    assert (table[['positive','negative','zero']].sum(axis=1)==table.eligible_pixels).all()
    table.to_csv(out/'class_annual_summary.csv',index=False)
    support = pd.concat([pd.read_csv(out/'blocks'/r['task']['name']/'support_summary.csv') for r in receipts])
    support = support.groupby(keys[:-1],as_index=False).sum(numeric_only=True)
    assert (support.mixed_native_n >= support.native_n).all()
    unique_columns=['eligible_pixels_any_year_R','eligible_pixels_any_year_D']
    support.loc[support.year.eq(2017),keys[:5]+['reference_pixels']+unique_columns].to_csv(
        out/'class_unique_support_summary.csv',index=False)
    support=support.drop(columns=unique_columns)
    support.to_csv(out/'class_support_summary.csv',index=False)
    pooled = table.groupby(keys[:5]+['metric'],as_index=False)[['eligible_pixels','sum','sum_abs']].sum()
    pooled=pooled.rename(columns={'eligible_pixels':'eligible_pixel_years'})
    pooled['mean'] = pooled['sum']/pooled.eligible_pixel_years.replace(0,np.nan)
    pooled['mean_abs'] = pooled.sum_abs/pooled.eligible_pixel_years.replace(0,np.nan)
    pooled.to_csv(out/'class_member_summary.csv',index=False)
    heatmap = pooled.groupby(['tile','role','combination','class_name','metric'],as_index=False).agg(
        mean_abs=('mean_abs','mean'),mean_signed=('mean','mean'),
        eligible_pixel_years=('eligible_pixel_years','min'),members=('member','size'))
    heatmap.to_csv(out/'class_combination_summary.csv',index=False)
    write(out/'scientific_acceptance.json',dict(passed=True,contract_sha256=sha(out/'contract.json'),
        blocks=len(receipts),expected_blocks=len(contract['tasks']),
        monthly_series=len(contract['subsets']),mixed_member_comparisons=sum(len(s) for s in contract['subsets'] if len(s)>1),
        rows=len(table),elapsed_block_seconds=sum(r['elapsed_seconds'] for r in receipts),
        files={p.name:sha(p) for p in out.glob('class_*summary.csv')},
        interpretation='Descriptive organization effects, not ecological accuracy or causal attribution'))


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda:handle.read(8*1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()


def save_arrays(path, **arrays):
    # Level 1 preserves NPZ compatibility while avoiding costly level-6 full-tile compression.
    with ZipFile(path,'w',compression=ZIP_DEFLATED,compresslevel=1,allowZip64=True) as archive:
        for name,array in arrays.items():
            with archive.open(name+'.npy','w',force_zip64=True) as handle:
                np.lib.format.write_array(handle,np.asanyarray(array),allow_pickle=False)


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    temp.replace(path)


if __name__=='__main__':
    main()
