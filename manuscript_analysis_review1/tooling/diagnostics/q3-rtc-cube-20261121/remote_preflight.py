"""Read-only environment and existing RTC file audit for plan two."""
import csv
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import shutil
import subprocess
import sys

import psutil


def main():
    root = Path('/srv/s1grits/analysis_runs/q3_17mpu_2026h1_20261120')
    archive = Path('/srv/s1grits/volumes/hddb/OPERA_RTC_17MPU_burst_archive_20261116')
    report = {'utc': datetime.now(timezone.utc).isoformat(), 'python': sys.executable,
              'cpu_logical': psutil.cpu_count(), 'cpu_percent': psutil.cpu_percent(interval=1),
              'memory': psutil.virtual_memory()._asdict(), 'disks': {}, 'versions': {}}
    for path in (root, archive):
        report['disks'][str(path)] = {'exists': path.exists(),
                                     'usage': shutil.disk_usage(path)._asdict() if path.exists() else None}
    for name in ('s1grits', 'numpy', 'pandas', 'rasterio', 'zarr', 'odc-stac', 'xarray', 'dask', 'psutil', 'pytest'):
        try:
            report['versions'][name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            report['versions'][name] = None
    services = subprocess.run(['systemctl', '--user', 'list-units', '--type=service', '--state=running',
                               '--no-pager', '--no-legend'], capture_output=True, text=True)
    report['research_services'] = [line for line in services.stdout.splitlines()
                                   if any(key in line.lower() for key in ('q3', 'q4', 's1grits', 'burst', 'q1', 'q2'))]
    report['d_state'] = [{'pid': p.pid, 'name': p.info['name']} for p in psutil.process_iter(['name', 'status'])
                         if p.info['status'] == psutil.STATUS_DISK_SLEEP]
    source = root / 'evidence/source_assets.csv'
    with source.open(newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if r['arm'] == 'RTC' and r['role'] in ('VV', 'VH')]
    issues = []
    for row in rows:
        path = archive / row['historical_relative_path']
        if not path.is_file():
            issues.append({'file': str(path), 'problem': 'missing'})
        elif path.stat().st_size != int(row['bytes']):
            issues.append({'file': str(path), 'problem': 'size'})
    report['rtc_inventory'] = {'files': len(rows), 'products': len({r['product_id'] for r in rows}),
                               'bytes': sum(int(r['bytes']) for r in rows), 'issues': issues,
                               'scope': 'all declared paths and sizes; file content hashing is separate'}
    for label, path in [('core', Path('/srv/s1grits/analysis_runs/q4_prepare_20261118/core_src')),
                        ('odc_deps', Path('/srv/s1grits/analysis_runs/q4_prepare_20261118/odc_deps'))]:
        report[label] = {'path': str(path), 'exists': path.exists()}
    import pyproj
    import dask.array as da
    import xarray as xr
    report['environment_probe'] = {
        'epsg32717': pyproj.Transformer.from_crs(4326, 32717, always_xy=True).transform(-80.0, -1.0),
        'dask_sum': int(xr.DataArray(da.arange(8, chunks=4), dims=['x']).sum().compute().item())}
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
