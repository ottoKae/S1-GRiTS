"""Collect Q3 task-one receipts, retained-file sizes and frozen coverage evidence."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import statistics

OLD = Path('/srv/s1grits/volumes/hddb/analysis_outputs/q3_download_17mpu_2026jan_20261121')
NEW = Path('/srv/s1grits/volumes/hdd16/analysis_outputs/q3_download_17mpu_2026jan_20261122')
DIRECT = Path('/srv/s1grits/volumes/hdd16/analysis_outputs/s1_grits_grd_20261122/formal_pinned01')
ROUTES = [
    ('S1-GRiTS', OLD/'formal_ab', 'RTC', 'RTC', 'OPERA RTC native package'),
    ('SNAP/ASF', OLD/'formal_ab', 'GRD', 'GRD', 'GRD ZIP; SNAP processing excluded'),
    ('MPC/d-pixel adapter', OLD/'formal_mpc', 'MPC', 'MPC', 'MPC RTC VV/VH COG'),
    ('aria2', OLD/'formal_native_grd', 'aria2', 'GRD', 'GRD ZIP'),
    ('curl', OLD/'formal_native_grd', 'curl', 'GRD', 'GRD ZIP'),
    *[(name, NEW/'formal_s3', name, 'GRD', 'GRD SAFE objects')
      for name in ('phidown', 'eodag_s3', 'aws', 'rclone')],
    ('S1-GRiTS-GRD', DIRECT/'formal_direct', 'Direct', 'GEE', 'GEE sigma0 dB native blocks + VRT'),
    ('geedim', DIRECT/'formal_geedim_sdk5', 'geedim', 'GEE', 'GEE sigma0 dB native GeoTIFF'),
]


def summarize(coverage, output, require_complete=False):
    output.mkdir(parents=True, exist_ok=True)
    rows, evidence, pending = [], {}, []
    for name, parent, prefix, provider, product in ROUTES:
        expected_products = sum(r['products'] for r in coverage['rows'] if r['provider']==provider)
        for repeat in range(1, 4):
            root = parent/f'{prefix}_{repeat:02d}'
            receipt_path = root/('run.json' if prefix=='Direct' else 'receipt.json')
            if not receipt_path.exists():
                pending.append(str(root)); continue
            receipt = json.loads(receipt_path.read_text())
            check_paths = [receipt_path]
            if prefix == 'Direct':
                verification = root/'verification.json'
                if not receipt.get('completed') or not verification.exists():
                    pending.append(str(root)); continue
                verified = json.loads(verification.read_text())
                assert verified['passed'] and len(receipt['attempts']) == 1, root
                attempt = receipt['attempts'][0]
                assert attempt['passed'] and not attempt['resume'], root
                manifest = json.loads((root/'manifest.json').read_text())
                assert {a['id'] for a in manifest['assets']} == set(coverage['source_ids']['GEE'])
                files = []
                for asset in manifest['assets']:
                    ledger = json.loads((root/asset['key']/'blocks.json').read_text())
                    files.extend((root/asset['key']/r['file'], r['size_bytes']) for r in ledger['blocks'].values())
                products, size = len(manifest['assets']), sum(n for _, n in files)
                fetch, validate = attempt['acquire_seconds'], verified['elapsed_seconds']
                acquire = attempt['elapsed_seconds'] + validate
                check_paths += [verification, root/'manifest.json']
                timing = 'Fetch includes block encoding and commit checks; validation is subsequent full read/hash.'
            else:
                if not receipt.get('passed'):
                    pending.append(str(root)); continue
                if prefix == 'geedim':
                    assert receipt['phase']=='formal_monthly_repetition'
                    assert receipt['ee_max_retries']==5
                    assert {r['source_id'] for r in receipt['images']} == set(coverage['source_ids']['GEE'])
                    files = [(root/r['file'], r['bytes']) for r in receipt['images']]
                    products, size = len(files), receipt['disk_bytes']
                    fetch, validate = receipt['acquire_seconds'], receipt['validate_seconds']
                    acquire = receipt['elapsed_seconds'] - receipt['reference_precheck_seconds']
                    timing = 'Independent reference precheck excluded; download and full comparison/hash included.'
                elif parent == NEW/'formal_s3':
                    products = len(receipt['products'])
                    assert {source_key(r['name']) for r in receipt['products']} == set(coverage['grd_keys'])
                    files = [(root/r['id']/(r['name'] if prefix=='phidown' else
                              r['name'].removesuffix('.SAFE') if prefix=='eodag_s3' else '')/f['relative_path'], f['bytes'])
                             for r in receipt['products'] for f in r['files']]
                    size = receipt['unique_bytes']
                    fetch, validate, acquire = (receipt[k] for k in ('T_fetch','T_validate','T_acquire'))
                    timing = receipt['concurrency']
                else:
                    index = root/'download_assets.json'
                    assets = json.loads(index.read_text())
                    files = [(Path(a['file']) if Path(a['file']).is_absolute() else root/'downloads'/a['file'], a['bytes']) for a in assets]
                    assert {p.name for p,_ in files} == set(coverage['filenames'][prefix if prefix in ('RTC','MPC') else 'GRD'])
                    products = receipt.get('products', expected_products)
                    size = receipt['unique_bytes']
                    fetch, validate, acquire = (receipt[k] for k in ('T_fetch','T_validate','T_acquire'))
                    check_paths.append(index)
                    timing = 'Original fresh-download receipt timing; no new image processing.'
            assert products == expected_products and len({p for p,_ in files}) == len(files), root
            assert sum(n for _,n in files) == size, root
            for path, expected_size in files:
                assert path.is_file() and path.stat().st_size == expected_size, path
            for path in check_paths:
                evidence[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
            rows.append(dict(route=name, repeat=repeat, provider=provider, product=product,
                products=products, events=coverage['provider_events'][provider], target_events=9,
                files=len(files), retained_bytes=size, fetch_seconds=fetch, validate_seconds=validate,
                acquire_seconds=acquire, disk_payload_mib_per_fetch_second=size/2**20/fetch,
                retained_size_check=True, receipt=str(receipt_path), timing_note=timing))
    write_csv(output/'repetitions.csv', rows)
    summary = []
    for name, _, _, provider, product in ROUTES:
        group = [r for r in rows if r['route']==name]
        summary.append(dict(route=name, accepted_repetitions=len(group), expected_repetitions=3,
            provider=provider, product=product, events=coverage['provider_events'][provider], target_events=9,
            mean_acquire_seconds=statistics.mean(r['acquire_seconds'] for r in group) if group else None,
            sd_acquire_seconds=statistics.stdev(r['acquire_seconds'] for r in group) if len(group)>1 else None,
            mean_fetch_seconds=statistics.mean(r['fetch_seconds'] for r in group) if group else None))
    write_csv(output/'route_summary.csv', summary)
    result = dict(passed=len(rows)==33, checked_utc=datetime.now(timezone.utc).isoformat(),
        accepted_repetitions=len(rows), expected_repetitions=33, pending=pending, routes=summary,
        coverage=coverage, evidence_sha256=evidence,
        validation_scope='Original content-validation receipts plus current file presence and size; no second content rehash.',
        interpretation='Completion audits each frozen provider catalogue. MPC has a known target-event gap. Payload rate is not network-wire throughput. Different product types are not equal-work speed comparisons.')
    (output/'acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(accepted=len(rows), expected=33, pending=len(pending))))
    if require_complete and not result['passed']:
        raise RuntimeError('Formal repetitions remain incomplete; see acceptance.json')
    return result


def source_key(name):
    return '_'.join(name.split('/')[-1].split('_')[:8])


def write_csv(path, rows):
    if rows:
        with path.open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader(); writer.writerows(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--coverage', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--require-complete', action='store_true')
    args = parser.parse_args()
    summarize(json.loads(Path(args.coverage).read_text()), Path(args.output), args.require_complete)
