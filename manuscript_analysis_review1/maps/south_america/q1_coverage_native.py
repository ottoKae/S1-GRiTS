"""Run one frozen platform/direction/track/month through the existing native workflow."""
import argparse
import json
from pathlib import Path
import sys

import pandas as pd
import yaml

from frozen_month import CatalogueFeature


def select(features, burst_ids, start, stop, month):
    first = pd.Timestamp(month + '-01', tz='UTC')
    end = first + pd.offsets.MonthBegin(1)
    start, stop = pd.Timestamp(start), pd.Timestamp(stop)
    if stop == end - pd.Timedelta(days=1):
        stop = end
    assert start == first and end-pd.Timedelta(seconds=1) <= stop <= end, (start, stop, month)
    ids = {b.upper().replace('_', '-') for b in burst_ids}
    return [CatalogueFeature(f) for f in features
            if f['properties']['operaBurstID'].upper().replace('_', '-') in ids
            and first <= pd.Timestamp(f['properties']['startTime']) < end]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path)
    parser.add_argument('--features', type=Path)
    parser.add_argument('--ledger', type=Path)
    parser.add_argument('--self-check', action='store_true')
    args = parser.parse_args()
    if args.self_check:
        self_check()
        return
    assert args.config and args.features and args.ledger
    config = yaml.safe_load(args.config.read_text())
    assert len(config['time']['years']) == len(config['time']['months']) == 1
    month = f"{config['time']['years'][0]:04d}-{config['time']['months'][0]:02d}"
    first = pd.Timestamp(month+'-01', tz='UTC')
    end = first + pd.offsets.MonthBegin(1)
    features = json.loads(args.features.read_text())
    assert features, 'Frozen input is empty'
    identities = set()
    for feature in features:
        p = feature['properties']
        for key in ['sceneName','startTime','operaBurstID','pathNumber','platform','flightDirection','url','additionalUrls','polarization']:
            assert key in p, key
        assert feature['geometry'] and first <= pd.Timestamp(p['startTime']) < end
        assert all(b in str(p['polarization']) for b in ['VV','VH'])
        identities.add((p['platform'], p['flightDirection'], int(p['pathNumber'])))
    assert len(identities) == 1, 'Separate roots/jobs are required for platform, direction and track'
    identity = next(iter(identities))
    assert identity[1] == config['roi']['flight_direction']
    args.ledger.parent.mkdir(parents=True, exist_ok=True)
    import s1grits.asf_tiles as native
    def frozen_search(burst_ids, start, stop, query_workers):
        rows = select(features, burst_ids, start, stop, month)
        with args.ledger.open('a') as stream:
            stream.write(json.dumps(dict(month=month,identity=identity,burst_ids=burst_ids,
                start=str(start),stop=str(stop),product_ids=[r.properties['sceneName'] for r in rows]))+'\n')
        return rows
    native._geo_search_bursts = frozen_search
    from s1grits.cli import main as native_main
    sys.argv = ['s1grits','process_scenes','--config',str(args.config)]
    native_main()


def self_check():
    for month in ['2026-01','2026-02','2026-03']:
        first = pd.Timestamp(month+'-01', tz='UTC')
        end = first + pd.offsets.MonthBegin(1)
        features = [dict(properties=dict(operaBurstID='T001_000001_IW1',startTime=t.isoformat()))
                    for t in [first-pd.Timedelta(seconds=1),first,end-pd.Timedelta(milliseconds=1),end]]
        for stop in [end-pd.Timedelta(days=1),end-pd.Timedelta(seconds=1),end]:
            selected = select(features,['t001-000001-iw1'],first,stop,month)
            assert [r.feature for r in selected] == features[1:3]
        assert not select(features,['T002_000001_IW1'],first,end,month)
    print('Frozen month selection checks passed for January, February and March.')


if __name__ == '__main__':
    main()
