"""Qualify one frozen SAFE with native CDSE clients; not a formal timing repeat."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import time
import xml.etree.ElementTree as ET


def run(args):
    frozen = json.loads(Path(args.manifest).read_text())
    record = frozen['product']
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=False)
    receipt = {'phase': 'full_product_qualification', 'client': args.client,
               'product_id': record['Id'], 'passed': False,
               'started_utc': datetime.now(timezone.utc).isoformat()}
    logging.disable(logging.CRITICAL)
    try:
        started = time.perf_counter()
        if args.client == 'phidown':
            from phidown.cli import download_by_s3path
            ok = download_by_s3path(
                record['S3Path'], str(output / 'download'),
                config_file='/srv/s1grits/private/q3-downloads/cdse.s5cfg',
                mode='fast', download_all=True, show_progress=False,
                max_workers=4, retry_count=1, s5cmd_retry_count=1)
            if not ok:
                raise RuntimeError('Native client reported failure')
            product_dir = output / 'download' / record['Name']
        else:
            from eodag import EODataAccessGateway
            credentials = json.loads(Path('/srv/s1grits/private/q3-downloads/cdse.json').read_text(encoding='utf-8-sig'))
            dag = EODataAccessGateway()
            dag.update_providers_config(dict_conf={'cop_dataspace_s3': {'auth': {'credentials': {
                'aws_access_key_id': credentials['s3_access_key'],
                'aws_secret_access_key': credentials['s3_secret_key']}}}})
            found = dag.search(provider='cop_dataspace_s3', collection='S1_SAR_GRD',
                               id=record['Name'].removesuffix('.SAFE'), raise_errors=True)
            if len(found) != 1 or found[0].remote_location.rstrip('/') != 's3:/' + record['S3Path'].rstrip('/'):
                raise ValueError('Native search differs from frozen product')
            with ThreadPoolExecutor(max_workers=4) as executor:
                product_dir = Path(dag.download(found[0], output_dir=str(output / 'download'),
                                               extract=False, delete_archive=False, executor=executor))
        receipt['native_acquire_seconds'] = time.perf_counter() - started
        validation_started = time.perf_counter()
        files = validate_product(product_dir, frozen['objects'])
        ET.parse(product_dir / 'manifest.safe')
        if args.reference:
            previous = json.loads(Path(args.reference).read_text())
            if not previous['passed'] or previous['files'] != files:
                raise ValueError('Independent client product contents differ')
        receipt.update(passed=True, files=files, file_count=len(files),
                       bytes=sum(row['bytes'] for row in files),
                       validate_seconds=time.perf_counter()-validation_started,
                       independent_client_match=bool(args.reference))
    except Exception as error:
        # Client exceptions may contain authenticated requests; record only their type.
        receipt['error_type'] = type(error).__name__
    receipt['finished_utc'] = datetime.now(timezone.utc).isoformat()
    (output / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps({k: v for k, v in receipt.items() if k != 'files'}), flush=True)
    return 0 if receipt['passed'] else 2


def validate_product(directory, objects):
    expected = {row['relative_path']: row['bytes'] for row in objects}
    actual = {p.relative_to(directory).as_posix(): p for p in directory.rglob('*') if p.is_file()}
    if set(actual) != set(expected):
        raise ValueError('Downloaded object names differ from frozen S3 inventory')
    rows = []
    for name, size in sorted(expected.items()):
        path = actual[name]
        if path.stat().st_size != size:
            raise ValueError('Downloaded object size mismatch')
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        rows.append({'relative_path': name, 'bytes': size, 'sha256': digest.hexdigest()})
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', choices=['phidown', 'eodag_s3'], required=True)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--reference')
    raise SystemExit(run(parser.parse_args()))
