"""Verify existing RTC payload hashes and the isolated benchmark dependencies."""
import csv
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys
import time

root = Path('/srv/s1grits/analysis_runs/q3_17mpu_2026h1_20261120')
archive = Path('/srv/s1grits/volumes/hddb/OPERA_RTC_17MPU_burst_archive_20261116')
deps = Path('/srv/s1grits/analysis_runs/q4_prepare_20261118/odc_deps')
core = Path('/srv/s1grits/analysis_runs/q4_prepare_20261118/core_src')
sys.path[:0] = [str(deps), str(core)]
import odc.stac
from odc.geo.geobox import GeoBox
import s1grits.scenes.mosaic as mosaic

started = time.monotonic()
with (root / 'evidence/source_assets.csv').open(newline='') as stream:
    rows = [r for r in csv.DictReader(stream) if r['arm'] == 'RTC' and r['role'] in ('VV', 'VH')]
issues = []
for row in rows:
    path = archive / row['historical_relative_path']
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if digest != row['historical_sha256']:
        issues.append({'file': str(path), 'problem': 'sha256 mismatch'})
code_hashes = {}
for name in ('s1grits/asf_io.py', 's1grits/scenes/mosaic.py', 's1grits/scenes/blocks.py',
             's1grits/scenes/scene_writer.py', 's1grits/zarr_cf.py'):
    code_hashes[name] = hashlib.sha256((core / name).read_bytes()).hexdigest()
print(json.dumps({'utc': datetime.now(timezone.utc).isoformat(), 'passed': not issues,
                  'files_hashed': len(rows), 'bytes_hashed': sum(int(r['bytes']) for r in rows),
                  'issues': issues, 'hash_wall_s': time.monotonic() - started,
                  'odc_stac_version': importlib.metadata.version('odc-stac'),
                  'odc_path': odc.stac.__file__, 'core_path': str(core), 'core_sha256': code_hashes,
                  'scene_window_reader_exists': hasattr(mosaic, '_mosaic_align_scene_window'),
                  'scope': 'full source payload hash verification; no downloads or source mutations'}, indent=2))
