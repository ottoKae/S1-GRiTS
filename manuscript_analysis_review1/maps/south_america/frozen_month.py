"""Replay the complete frozen month at the native ASF metadata boundary."""
import json
from pathlib import Path
import sys
import pandas as pd


class CatalogueFeature:
    def __init__(self,feature):
        self.feature=feature
        self.properties=feature['properties']

    def geojson(self):return self.feature


def select(features,burst_ids,start,stop):
    ids={b.upper().replace('_','-') for b in burst_ids}
    start,stop=pd.Timestamp(start),pd.Timestamp(stop)
    assert start==pd.Timestamp('2026-01-01T00:00:00Z')
    # The native year/month config supplies a date-only last day; include that whole day.
    if stop==stop.normalize() and stop.date().isoformat()=='2026-01-31':
        stop+=pd.Timedelta(days=1)
    assert stop>=pd.Timestamp('2026-01-31T23:59:59Z')
    return [CatalogueFeature(f) for f in features if
        f['properties']['operaBurstID'].upper().replace('_','-') in ids]


def main():
    root=Path(__file__).parent
    features=json.loads((root/'inventory/selected_features.json').read_text())
    assert features and all(f['properties']['platform']=='Sentinel-1A' and
        f['properties']['flightDirection']=='DESCENDING' and
        '2026-01-01T00:00:00Z'<=f['properties']['startTime']<'2026-02-01T00:00:00Z' for f in features)
    config=Path(sys.argv[1]);ledger=root/'pilot_logs'/(config.stem+'_query_identity.jsonl')
    import s1grits.asf_tiles as native
    def frozen_search(burst_ids,start,stop,query_workers):
        rows=select(features,burst_ids,start,stop)
        with ledger.open('a') as stream:
            stream.write(json.dumps(dict(burst_ids=burst_ids,start=str(start),stop=str(stop),
                product_ids=[r.properties['sceneName'] for r in rows]))+'\n')
        return rows
    native._geo_search_bursts=frozen_search
    from s1grits.cli import main as native_main
    sys.argv=['s1grits','process_scenes','--config',str(config)]
    native_main()


if __name__=='__main__':main()
