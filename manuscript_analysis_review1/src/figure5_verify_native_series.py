"""Check final sample ownership and crop statistics against original RTC pixels."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window


parser = argparse.ArgumentParser(description=__doc__)
for name in ['out', 'points', 'raw']:
    parser.add_argument('--'+name, type=Path, required=True)
args = parser.parse_args()
out, raw = args.out, args.raw
acceptance = json.loads((out/'extraction_acceptance.json').read_text())
assert acceptance['passed']
for name, expected in acceptance['files_sha256'].items():
    with (out/name).open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == expected, name
points = pd.read_csv(args.points)
events = pd.read_csv(out/'events.csv')
sources = json.loads((out/'selected_products.json').read_text())
summary = pd.read_csv(out/'crop_date_statistics.csv')
samples = np.load(out/'sample_power_and_sources.npz')
source_events = np.array([s['event_array_index'] for s in sources])
checks = []
for role in ['vv', 'vh']:
    power, owners = samples[role], samples[role+'_source']
    assert power.shape == owners.shape == (len(events), len(points))
    valid = np.isfinite(power)
    assert np.array_equal(owners >= 0, valid)
    np.testing.assert_array_equal(source_events[owners[valid]], np.nonzero(valid)[0])
    for crop, frame in points.groupby('crop'):
        eligible = np.flatnonzero(valid[:, frame.index].sum(axis=1) >= 2)
        for event in eligible[np.unique(np.linspace(0, len(eligible)-1, 3, dtype=int))]:
            values = pd.Series(power[event, frame.index].astype('float64'))
            db = 10*np.log10(values)
            row = summary[(summary.event_array_index == event) & (summary.crop == crop)
                          & (summary.polarization == role.upper())].iloc[0]
            assert row['count'] == db.count()
            np.testing.assert_allclose([row['mean'], row['std']], [db.mean(), db.std()], rtol=0, atol=1e-10)
            point = frame.index[valid[event, frame.index]][0]
            owner = int(owners[event, point])
            source = sources[owner]
            assert source['platform'] == events.iloc[event].platform
            assert source['absolute_orbit'] == events.iloc[event].absolute_orbit
            pixel = points.iloc[point]
            with rasterio.open(raw/source['roles'][role]['relative_path']) as dataset:
                r, c = dataset.index(pixel.pixel_x, pixel.pixel_y)
                actual = float(dataset.read(1, window=Window(c, r, 1, 1))[0, 0])
            assert actual == float(power[event, point])
            checks.append(dict(crop=crop, role=role, date=row.date, samples=int(row['count']),
                               mean=float(row['mean']), std=float(row['std']), source_index=owner,
                               point_index=int(point), power=actual, db=float(10*np.log10(actual))))
result = dict(passed=True, final_owner_event_identity='all finite sample values checked',
              direct_COG_and_statistics_checks=checks, files_sha256=acceptance['files_sha256'])
(out/'independent_verification.json').write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(dict(passed=True, checks=len(checks))))
