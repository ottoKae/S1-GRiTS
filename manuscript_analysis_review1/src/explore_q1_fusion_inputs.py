"""Extend the frozen exploratory locations to all four tracks without new sampling."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import time

import numpy as np
import pandas as pd
import rasterio


def main():
    parser = argparse.ArgumentParser(__doc__)
    for name in ['prior', 'out', 'science', 'formal']:
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    root, prior = args.out, args.prior
    root.mkdir(parents=True, exist_ok=True)
    runtime = json.loads((prior/'runtime.json').read_text())
    sys.path.insert(0, str(prior/'src'))
    sys.path.insert(0, runtime['core_src'])
    from explore_burst_seams import GRID, WINDOWS, extract, sha, write

    assert json.loads((prior/'summary_acceptance.json').read_text())['passed']
    old_manifest = json.loads((prior/'artifact_manifest.json').read_text())
    for name in ['points.csv', 'observations.parquet', 'weights.parquet', 'sources.csv']:
        assert sha(prior/name) == old_manifest[name]['sha256'], name
    frozen = json.loads((args.science/'inputs/freeze.json').read_text())
    full = json.loads((args.formal/'full_acceptance.json').read_text())
    assert full['passed']
    old = pd.read_csv(prior/'points.csv')
    assert len(old) == 388
    locations = old.drop_duplicates(['row', 'col']).copy().reset_index(drop=True)
    locations = locations.rename(columns={'point_id':'origin_point_id', 'track':'origin_track',
                                           'stratum':'origin_stratum', 'tag':'origin_tag'})
    locations.insert(0, 'location_id', [f'P{i:04d}' for i in range(len(locations))])
    assert len(locations) == 386
    rows, support_hashes = [], {}
    for tag, (track, _, _) in WINDOWS.items():
        direction = 'ASC' if tag.startswith('A') else 'DESC'
        group = f'{direction}{track:03d}'
        frame_path = args.science/'inputs'/f'static_{group}.npy'
        assert sha(frame_path) == frozen['frozen_files_sha256'][frame_path.name]
        frame = np.load(frame_path, mmap_mode='r')
        assert frame.shape == (GRID['height'], GRID['width'])
        valid = frame[locations.row.to_numpy(), locations.col.to_numpy()].astype(bool)
        path = Path(runtime['january_analysis'])/tag/'VV_support.tif'
        with rasterio.open(path) as ds:
            assert ds.crs.to_string() == GRID['crs'] and list(ds.transform)[:6] == GRID['transform']
            assert ds.shape == frame.shape
            counts = ds.read(1)[locations.row.to_numpy(), locations.col.to_numpy()]
        locations['valid_'+group] = valid
        locations['january_sources_'+group] = counts
        support_hashes[str(frame_path)] = sha(frame_path)
        support_hashes[str(path)] = sha(path)
        subset = locations[['location_id','origin_point_id','origin_track','origin_stratum',
                            'row','col','x','y']].copy()
        subset['point_id'] = subset.location_id + f'_T{track:03d}'
        subset['track'], subset['tag'] = track, tag
        subset['static_valid'], subset['january_sources'] = valid, counts
        subset = subset.merge(old[['point_id','track','row','col']].rename(
            columns={'point_id':'original_point_id'}), on=['track','row','col'], how='left', validate='one_to_one')
        subset['is_original'] = subset.original_point_id.notna()
        rows.append(subset)
    points = pd.concat(rows, ignore_index=True)
    assert len(points) == 1544 and points.is_original.sum() == 388
    assert not points.duplicated(['track','row','col']).any()
    locations.to_csv(root/'locations.csv', index=False)
    points.to_csv(root/'points.csv', index=False)
    points.loc[points.is_original, ['original_point_id','point_id','location_id','track']].to_csv(
        root/'original_point_mapping.csv', index=False)
    write(root/'runtime.json', runtime)
    for name in ['events.csv','pairs.csv']:
        shutil.copyfile(args.formal/name, root/name)
    contract = dict(scope='independent exploratory Q1 fusion sensitivity; no new locations',
        grid=GRID, locations=386, point_tracks=1544, original_point_tracks=388,
        points_sha256=sha(root/'points.csv'), locations_sha256=sha(root/'locations.csv'),
        source_calendar=['2016-01','2026-06'], q1_calendar=['2017','2025'],
        platform='Sentinel-1A', static_support_hashes=support_hashes,
        frozen_event_policy='copy original full-Q1 event and pair lists; do not re-pair on selected-burst clocks',
        formal_sha256={name:sha(args.formal/name) for name in ['events.csv','pairs.csv','contract.json','full_acceptance.json']},
        prior_sha256={name:sha(prior/name) for name in ['points.csv','observations.parquet','weights.parquet','sources.csv']},
        code_sha256={str(p):sha(p) for p in [Path(__file__),prior/'src/explore_burst_seams.py',
            prior/'src/q1_burst_numeric_pilot.py']},
        created_utc=datetime.now(timezone.utc).isoformat())
    write(root/'contract.json', contract)
    print('Frozen 386 locations x four tracks; existing Q1 event/pair clocks retained', flush=True)
    started = time.monotonic()
    extract(root, False)
    mapping = points.loc[points.is_original, ['original_point_id','point_id']]
    checks = {}
    for name, keys, value in [('observations.parquet',['point_id','product_id','role'],'power'),
                              ('weights.parquet',['point_id','burst_id'],'looks')]:
        before = pd.read_parquet(prior/name).rename(columns={'point_id':'original_point_id'}).merge(
            mapping, on='original_point_id', validate='many_to_one')
        after = pd.read_parquet(root/name)
        after = after[after.point_id.isin(mapping.point_id)]
        joined = before[keys+[value]].merge(after[keys+[value]], on=keys, how='outer',
            validate='one_to_one', indicator=True, suffixes=('_old','_new'))
        assert joined['_merge'].eq('both').all(), name
        np.testing.assert_array_equal(joined[value+'_old'], joined[value+'_new'], err_msg=name)
        checks[name] = dict(rows=len(joined), exact_equal=True)
    receipt = dict(passed=True, locations=len(locations), point_tracks=len(points),
        original_parity=checks, elapsed_seconds=time.monotonic()-started,
        inputs_sha256={name:sha(root/name) for name in ['locations.csv','points.csv','events.csv','pairs.csv',
            'observations.parquet','weights.parquet','contract.json','runtime.json']},
        created_utc=datetime.now(timezone.utc).isoformat())
    write(root/'input_acceptance.json', receipt)
    print(json.dumps(receipt), flush=True)


if __name__ == '__main__':
    main()
