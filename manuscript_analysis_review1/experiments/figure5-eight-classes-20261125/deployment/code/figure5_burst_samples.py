"""Read the Figure 5 sample pixels from the audited, full-period Q1 burst archive."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window
import zarr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['archive', 'raw', 'q1-code', 'points', 'out']:
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--tile', choices=['17MPU', '17MQV'], default='17MPU')
    parser.add_argument('--sample-policy', default='Original Figure 5 sample IDs and original 30 m pixel centres')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.q1_code))
    from q1_native_block_pilot import make_plan
    started = time.monotonic()
    audit = json.loads((args.archive/'archive_acceptance.json').read_text())
    assert audit['passed'] and sha(args.archive/'products.json') == audit['index_sha256']
    products = [p for p in json.loads((args.archive/'products.json').read_text())
                if p['direction'] == 'ASCENDING' and p['track'] == 18
                and '2016' <= p['acquisition_utc'][:4] <= '2026']
    anchors = {}
    for p in products:
        if p['selected'] and (args.tile == '17MQV' or p['burst_id'] == 'T018-038645-IW2'):
            key = event_id(p)
            if key not in anchors or p['acquisition_utc'] < anchors[key]['event_time_utc']:
                anchors[key] = dict(event_id=key, platform=p['platform'], absolute_orbit=p['absolute_orbit'],
                                    event_time_utc=p['acquisition_utc'], anchor_burst=p['burst_id'])
    assert set(anchors) == {event_id(p) for p in products if p['selected']}
    events = pd.DataFrame(anchors.values()).sort_values(['event_time_utc', 'event_id']).reset_index(drop=True)
    events.insert(0, 'event_array_index', np.arange(len(events)))
    assert events.event_time_utc.is_unique
    points = pd.read_csv(args.points, dtype={'fid': str})
    assert len(points) > 0 and not points.duplicated(['crop', 'fid']).any()
    assert np.isfinite(points[['pixel_x', 'pixel_y']].to_numpy()).all()
    points['x'], points['y'] = points.pixel_x, points.pixel_y
    origin = (600000, 9900060) if args.tile == '17MPU' else (699960, 10000020)
    target_grid = dict(crs='EPSG:32717', transform=[30, 0, origin[0], 0, -30, origin[1]])
    groups = {}
    for p in products:
        if p['selected']:
            groups.setdefault(p['partition'], []).append(p)
    groups = {key: sorted(value, key=lambda p: p['acquisition_utc']) for key, value in groups.items()}
    jobs, source_rows = [], []
    for job in make_plan(products, events):
        grid, tf = job['grid'], job['grid']['transform']
        assert grid['crs'] == target_grid['crs']
        rr = np.floor((points.y.to_numpy()-tf[5])/tf[4]).astype(int)
        cc = np.floor((points.x.to_numpy()-tf[2])/tf[0]).astype(int)
        inside = (rr >= 0) & (rr < grid['height']) & (cc >= 0) & (cc < grid['width'])
        ids, rr, cc = np.flatnonzero(inside), rr[inside], cc[inside]
        if len(ids) == 0:
            continue
        np.testing.assert_allclose(tf[2]+(cc+.5)*tf[0], points.x.to_numpy()[ids], atol=1e-7, rtol=0)
        np.testing.assert_allclose(tf[5]+(rr+.5)*tf[4], points.y.to_numpy()[ids], atol=1e-7, rtol=0)
        job.update(ids=ids, rows=rr, cols=cc, raw=str(args.raw),
                   partition_product_ids=[p['product_id'] for p in groups[job['partition']]])
        indices = []
        for t, event, roles in job['entries']:
            p = groups[job['partition']][t]
            index = len(source_rows)
            source_rows.append(dict(source_index=index, event_array_index=event, **p))
            indices.append(index)
        job['source_indices'] = indices
        jobs.append(job)
    write(args.out/'selected_products.json', source_rows)
    events.to_csv(args.out/'events.csv', index=False)
    contract = dict(tile=args.tile, direction='ASCENDING', track=18, years=list(range(2016, 2027)),
                    archive=str(args.raw), samples=len(points), events=len(events), partitions=len(jobs),
                    source_policy='Q1 make_plan: latest processing per physical platform/burst/orbit; first finite positive lexicographic burst per role',
                    time_policy=('Q1 fixed reference burst T018-038645-IW2, extended to every archived platform and year'
                                 if args.tile == '17MPU' else 'Earliest archived burst timestamp per platform/orbit; all events retained because no single reference burst covers every event'),
                    sample_policy=args.sample_policy,
                    db_formula='10*log10(gamma0 power)', workers=args.workers,
                    source_hashes={str(p):sha(p) for p in [args.archive/'archive_acceptance.json', args.archive/'products.json', args.points]},
                    code_hashes={p.name:sha(p) for p in [Path(__file__), *sorted(args.q1_code.glob('*.py'))]})
    write(args.out/'contract.json', contract)
    shape = (len(events), len(points))
    power = {role: np.full(shape, np.nan, dtype='float32') for role in ['vv', 'vh']}
    owners = {role: np.full(shape, -1, dtype='int32') for role in power}
    checks, reads = [], 0

    def consume(job, result):
        for j, (t, event, roles) in enumerate(job['entries']):
            for role in power:
                value = result[role][j]
                take = ~np.isfinite(power[role][event, job['ids']]) & np.isfinite(value) & (value > 0)
                dest = job['ids'][take]
                power[role][event, dest] = value[take]
                owners[role][event, dest] = job['source_indices'][j]

    # The first real partition is also the numerical and resource pilot.
    pilot_start = time.monotonic()
    result = read_partition(jobs[0])
    checks.extend(check_cog(jobs[0], result))
    consume(jobs[0], result)
    write(args.out/'pilot_acceptance.json', dict(passed=True, partition=jobs[0]['partition'],
          samples=len(jobs[0]['ids']), events=len(jobs[0]['entries']), checks=checks,
          elapsed_seconds=time.monotonic()-pilot_start))
    print(json.dumps(dict(stage='pilot_passed', partitions=len(jobs), events=len(events), samples=len(points))), flush=True)
    # map yields the frozen burst order, preserving Q1's first-positive ownership rule.
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for i, (job, result) in enumerate(zip(jobs[1:], pool.map(read_partition, jobs[1:])), 2):
            consume(job, result)
            reads += result['slices']
            if i % 60 == 0 or i == len(jobs):
                checks.extend(check_cog(job, result))
                status = dict(completed=i, total=len(jobs), elapsed_seconds=time.monotonic()-started)
                write(args.out/'progress.json', status)
                print(json.dumps(status), flush=True)
    summaries = []
    for crop, frame in points.groupby('crop', sort=False):
        for role, array in power.items():
            values = array[:, frame.index].astype(float)
            with np.errstate(invalid='ignore', divide='ignore'):
                values = 10*np.log10(values)
            count = np.isfinite(values).sum(axis=1)
            with np.errstate(invalid='ignore', divide='ignore'):
                mean = np.nanmean(values, axis=1)
                std = np.nanstd(values, axis=1, ddof=1)
            mean[count < 2], std[count < 2] = np.nan, np.nan
            summaries.append(events.assign(date=events.event_time_utc, crop=crop, polarization=role.upper(),
                                            mean=mean, std=std, count=count))
    summary = pd.concat(summaries, ignore_index=True)
    summary.to_csv(args.out/'crop_date_statistics.csv', index=False)
    np.savez_compressed(args.out/'sample_power_and_sources.npz', vv=power['vv'], vh=power['vh'],
                        vv_source=owners['vv'], vh_source=owners['vh'])
    usage = []
    for role, indices in owners.items():
        codes, counts = np.unique(indices[indices >= 0], return_counts=True)
        usage.extend(dict(role=role, source_index=int(code), sample_values=int(count)) for code, count in zip(codes, counts))
    pd.DataFrame(usage).to_csv(args.out/'source_usage.csv', index=False)
    summary.assign(year=summary.date.str[:4]).groupby(['year','platform','crop','polarization']).agg(
        events=('event_id','size'), valid_events=('count',lambda s:int((s>=2).sum())),
        valid_sample_values=('count','sum'), min_samples=('count','min'), max_samples=('count','max')).reset_index().to_csv(args.out/'annual_support.csv',index=False)
    files = ['contract.json', 'events.csv', 'selected_products.json', 'sample_power_and_sources.npz',
             'crop_date_statistics.csv', 'source_usage.csv', 'annual_support.csv']
    valid_range = summary[summary['count'] >= 2].groupby('polarization').date.agg(['min','max']).to_dict('index')
    write(args.out/'extraction_acceptance.json', dict(passed=True, samples=len(points), events=len(events),
          selected_products=len(source_rows), partitions=len(jobs), COG_checks=checks, valid_range=valid_range,
          finite_sample_values={role:int(np.isfinite(a).sum()) for role,a in power.items()},
          source_pixels_crs='EPSG:32717', original_target_grid=target_grid,
          elapsed_seconds=time.monotonic()-started, files_sha256={name:sha(args.out/name) for name in files}))
    print(json.dumps(dict(stage='complete', valid_range=valid_range, elapsed_seconds=time.monotonic()-started)),flush=True)


def event_id(product):
    return f"{product['platform']}:{product['absolute_orbit']}:ASCENDING:T018"


def read_partition(job):
    store = zarr.open_group(str(Path(job['raw'])/'burst_zarr'/job['partition']), mode='r')
    assert store['product_id'][:].tolist() == job['partition_product_ids'], job['partition']
    times = np.array([entry[0] for entry in job['entries']])
    out = dict(slices=0)
    for role in ['vv', 'vh']:
        if role not in store:
            out[role] = np.full((len(times), len(job['ids'])), np.nan, dtype='float32')
            continue
        out[role] = store[role].vindex[np.repeat(times, len(job['ids'])),
                    np.tile(job['rows'], len(times)), np.tile(job['cols'], len(times))].reshape(len(times), -1)
        for j, (_, _, roles) in enumerate(job['entries']):
            if role not in roles:
                out[role][j] = np.nan
        out['slices'] += len(times)
    return out


def check_cog(job, result):
    checks = []
    for role in ['vv', 'vh']:
        valid = np.argwhere(np.isfinite(result[role]) & (result[role] > 0))
        if len(valid) == 0:
            continue
        for pos in np.unique(np.linspace(0, len(valid)-1, 3, dtype=int)):
            i, point = valid[pos]
            asset = job['entries'][i][2][role]
            with rasterio.open(Path(job['raw'])/asset['relative_path']) as source:
                value = float(source.read(1, window=Window(int(job['cols'][point]), int(job['rows'][point]), 1, 1))[0,0])
            actual = float(result[role][i,point])
            assert actual == value, (job['partition'], role)
            checks.append(dict(partition=job['partition'], role=role, power=value,
                               db=float(10*np.log10(value)), source_index=job['source_indices'][i], point_index=int(job['ids'][point])))
    return checks


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
