"""Run the existing same-object downloader and summarize three paired RTC runs."""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import time

from q4_transfer import file_sha256, redact_text, run as download


def run(config, output):
    started = time.perf_counter()
    started_utc = datetime.now(timezone.utc).isoformat()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    try:
        manifest = Path(config['assets_path'])
        if file_sha256(manifest) != config['manifest_sha256']:
            raise ValueError('Frozen RTC manifest hash mismatch')
        assets = json.loads(manifest.read_text(encoding='utf-8-sig'))
        receipt = download(config, output)
        receipt.update(
            started_utc=started_utc,
            completed_utc=datetime.now(timezone.utc).isoformat(),
            total_acquisition_seconds=time.perf_counter() - started,
            manifest_sha256=config['manifest_sha256'],
            products=len({a['product_id'] for a in assets}),
            events=len({(a['platform'], a['direction'], a['track'], a['absolute_orbit'])
                        for a in assets}),
            runner_sha256=file_sha256(__file__),
        )
        (output / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    except Exception as error:
        (output / 'failure.json').write_text(json.dumps({
            'passed': False, 'error': redact_text(str(error)),
            'elapsed_seconds': time.perf_counter() - started,
        }, indent=2) + '\n')
        raise


def summarize(root):
    root = Path(root)
    rows = []
    identity = set()
    for arm in ('S1_download', 'ASF'):
        receipts = [json.loads((root / f'{arm}_{i:02d}' / 'receipt.json').read_text())
                    for i in range(1, 4)]
        for r in receipts:
            if not r['passed'] or r['arm'] != arm or r['input_state'] != 'fresh_client':
                raise ValueError('Incomplete or incorrect benchmark repetition')
            identity.add((r['manifest_sha256'], r['files'], r['unique_bytes'],
                          r['products'], r['events'], r['workers']))
        row = {'client': arm, 'products': receipts[0]['products'],
               'events': receipts[0]['events'], 'files': receipts[0]['files'],
               'volume_GB': receipts[0]['unique_bytes'] / 1e9}
        metrics = {
            'download_min': [r['transfer_and_write_seconds'] / 60 for r in receipts],
            'throughput_MB_s': [r['unique_bytes'] / 1e6 / r['transfer_and_write_seconds']
                                for r in receipts],
            'total_min': [r['total_acquisition_seconds'] / 60 for r in receipts],
        }
        for name, values in metrics.items():
            row[name + '_mean'] = statistics.mean(values)
            row[name + '_sd'] = statistics.stdev(values)
        rows.append(row)
    if len(identity) != 1:
        raise ValueError('Client repetitions did not use identical inputs and worker counts')
    with (root / 'summary.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (root / 'acceptance.json').write_text(json.dumps({
        'passed': True, 'repetitions': 6, 'same_inputs_and_workers': True,
        'per_file_size_and_sha256_verified': True,
        'completed_utc': datetime.now(timezone.utc).isoformat(),
    }, indent=2) + '\n')
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    if args.config:
        run(json.loads(Path(args.config).read_text()), args.output)
    else:
        print(json.dumps(summarize(args.output), indent=2))
