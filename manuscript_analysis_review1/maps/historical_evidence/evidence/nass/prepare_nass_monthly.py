"""Freeze Nass tile inventories and render the existing bounded production runner."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import os
import shutil
import sys

import pandas as pd
import yaml

from s1grits import asf_tiles
from s1grits.burst_cache import BurstCache
from s1grits.frozen_inventory import load_inventory
from render_job import validate_spec, render_config, render_runner


def main():
    root = Path(sys.argv[1])
    spec = validate_spec(json.loads((root / 'job.json').read_text()))
    template = yaml.safe_load((root / 'template.yaml').read_text())
    configs = root / 'rendered/configs'
    configs.mkdir(parents=True, exist_ok=True)
    old_roots = [Path('/srv/s1grits/volumes/hddb/analysis_runs/bc_09uvb_monthly_20261121/burst_cache'),
                 Path('/srv/s1grits/volumes/hddb/S1-GRiTS_external_execution_20261026/three_datasets_20261027/bc/production_burst_cache')]
    old_caches = [BurstCache(p) for p in old_roots]
    records, names = [], {}
    original = asf_tiles._complete_search
    raw = []

    def record(search, **kwargs):
        result = original(search, **kwargs)
        raw.extend(x.geojson() for x in result)
        return result

    asf_tiles._complete_search = record
    for tile in spec['tiles']:
        print('INVENTORY ' + tile, flush=True)
        raw.clear()
        frame = asf_tiles.get_rtc_s1_ts_metadata_from_mgrs_tiles(
            [tile], track_numbers=[108],
            start_acq_dt=pd.Timestamp('2025-07-01T00:00:00Z').to_pydatetime(),
            stop_acq_dt=pd.Timestamp('2025-07-31T23:59:59Z').to_pydatetime(),
            polarizations='VV+VH', query_workers=1)
        folder = root / 'inventories' / tile
        folder.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(folder / 'inventory.parquet', index=False)
        raw_path = folder / 'inventory_raw.geojson'
        raw_path.write_text(json.dumps({'type':'FeatureCollection', 'complete':True, 'features':raw}))
        manifest = dict(schema='single_track_inventory_v1', complete=True, tile=tile,
                        track=108, direction='ASCENDING', start='2025-07-01', end='2025-07-31',
                        products=len(frame), parquet='inventory.parquet',
                        parquet_sha256=hashlib.sha256((folder/'inventory.parquet').read_bytes()).hexdigest(),
                        queried_utc=datetime.now(timezone.utc).isoformat(), raw_products=len(raw),
                        raw_sha256=hashlib.sha256(raw_path.read_bytes()).hexdigest(),
                        burst_count=int(frame.jpl_burst_id.nunique()), pass_count=int(frame.pass_id.nunique()),
                        selected_product_ids=frame.opera_id.tolist())
        inventory = folder / 'inventory.json'
        inventory.write_text(json.dumps(manifest, indent=2))
        slice_spec = spec['time_slices'][0]
        cfg = render_config(template, spec, tile, slice_spec)
        cfg['query']['frozen_inventory'] = {'manifest':str(inventory), 'sha256':hashlib.sha256(inventory.read_bytes()).hexdigest()}
        cfg['memory']['burst_cache_dir'] = str(root/'cache'/tile)
        cfg['memory']['spill_dir'] = str(root/'spill'/tile)
        load_inventory(tile, cfg)
        name = f"{tile}_{slice_spec['name']}.yaml"
        (configs/name).write_text(yaml.safe_dump(cfg,sort_keys=False))
        names[(tile,slice_spec['name'])] = name
        cache = BurstCache(root/'cache'/tile)
        reuse = []
        for url in sorted(set(frame.url_copol) | set(frame.url_crosspol)):
            destination, sidecar = cache._paths(url)
            source = None
            for old in old_caches:
                source = old.path_for(url)
                if source is not None:
                    if not destination.exists():
                        os.link(source,destination)
                    shutil.copyfile(old._paths(url)[1],sidecar)
                    break
            reuse.append({'url':url,'source':str(source) if source else None})
        summary = {'tile':tile,'products':len(frame),'bursts':manifest['burst_count'],
                   'reused_dynamic_assets':sum(x['source'] is not None for x in reuse),
                   'requested_dynamic_assets':len(reuse),
                   'inventory_sha256':cfg['query']['frozen_inventory']['sha256']}
        (folder/'cache_reuse.json').write_text(json.dumps(reuse,indent=2))
        records.append(summary)
        print(json.dumps(summary),flush=True)
    runner = root / 'rendered' / f"run_{spec['name']}.sh"
    runner.write_text(render_runner(spec,names))
    (root/'preparation_receipt.json').write_text(json.dumps({'tiles':records,'runner':str(runner),
        'config_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in configs.glob('*.yaml')}},indent=2))
    print('PREPARATION COMPLETE',flush=True)


if __name__ == '__main__':
    main()
