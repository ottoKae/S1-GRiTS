"""Frozen full-SAFE monthly repetitions through four installed native S3 clients."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path
import subprocess
import time
import xml.etree.ElementTree as ET

from q3_cdse_product_pilot import validate_product

ROOT = Path('/srv/s1grits/analysis_runs/q3_17mpu_2026h1_20261120')


def run(config, client, output, reference=None):
    out = Path(output)
    out.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    receipt = dict(passed=False, client=client, phase='formal_monthly_repetition',
                   started_utc=datetime.now(timezone.utc).isoformat(), products=[],
                   runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   provider='CDSE eodata S3', T_fetch=0., T_validate=0.)
    logging.disable(logging.CRITICAL)
    try:
        manifest = Path(config['manifest'])
        if hashlib.sha256(manifest.read_bytes()).hexdigest() != config['manifest_sha256']:
            raise ValueError('Frozen S3 manifest changed')
        frozen = json.loads(manifest.read_text())['products']
        receipt.update(manifest_sha256=config['manifest_sha256'],
                       concurrency='product sequential; phidown/eodag/rclone 4 object workers; AWS CLI native default')
        baseline = json.loads(Path(reference).read_text()) if reference else None
        if baseline and not baseline['passed']:
            raise ValueError('Reference batch did not pass')
        credentials = json.loads(Path('/srv/s1grits/private/q3-downloads/cdse.json').read_text(encoding='utf-8-sig'))
        env = os.environ.copy()
        env['PATH'] = str(ROOT/'tools/s5cmd-2.3.0-linux-amd64')+os.pathsep+env['PATH']
        os.environ['PATH'] = env['PATH']
        dag = None
        if client == 'eodag_s3':
            from eodag import EODataAccessGateway
            dag = EODataAccessGateway()
            dag.update_providers_config(dict_conf={'cop_dataspace_s3': {'auth': {'credentials': {
                'aws_access_key_id': credentials['s3_access_key'],
                'aws_secret_access_key': credentials['s3_secret_key']}}}})
        receipt['software'] = (version('phidown') if client == 'phidown' else
                               version('eodag') if client == 'eodag_s3' else
                               version('awscli') if client == 'aws' else 'rclone 1.60.1-DEV')
        for item in frozen:
            record = item['product']
            destination = out / record['Id']
            destination.mkdir()
            fetching = time.perf_counter()
            product_dir = fetch_product(client, record, destination, credentials, env, dag)
            fetch_seconds = time.perf_counter()-fetching
            checking = time.perf_counter()
            files = validate_product(product_dir, item['objects'])
            md5_count = validate_safe_checksums(product_dir)
            if baseline:
                previous, = [p for p in baseline['products'] if p['id'] == record['Id']]
                if files != previous['files']:
                    raise ValueError('Full product differs from first independent S3 repetition')
            validation = time.perf_counter()-checking
            receipt['T_fetch'] += fetch_seconds
            receipt['T_validate'] += validation
            receipt['products'].append(dict(id=record['Id'], name=record['Name'], files=files,
                manifest_md5_files=md5_count, T_fetch=fetch_seconds, T_validate=validation))
            (out/'progress.json').write_text(json.dumps(receipt, indent=2)+'\n')
            print(json.dumps({'client':client, 'products_complete':len(receipt['products']),
                              'products_total':len(frozen)}), flush=True)
        receipt.update(passed=True, independent_reference_match=bool(reference),
                       files=sum(len(p['files']) for p in receipt['products']),
                       unique_bytes=sum(f['bytes'] for p in receipt['products'] for f in p['files']))
    except Exception as error:
        receipt['error_type'] = type(error).__name__
    receipt.update(T_acquire=time.perf_counter()-started,
                   completed_utc=datetime.now(timezone.utc).isoformat(),
                   T_download=receipt['T_fetch']+receipt['T_validate'])
    (out/'receipt.json').write_text(json.dumps(receipt, indent=2)+'\n')
    print(json.dumps({k:v for k,v in receipt.items() if k != 'products'}), flush=True)
    return 0 if receipt['passed'] else 2


def fetch_product(client, record, destination, credentials, env, dag):
    if client == 'phidown':
        from phidown.cli import download_by_s3path
        ok = download_by_s3path(record['S3Path'], str(destination),
            config_file='/srv/s1grits/private/q3-downloads/cdse.s5cfg', mode='fast', download_all=True,
            show_progress=False, max_workers=4, retry_count=1, s5cmd_retry_count=1)
        if not ok:
            raise RuntimeError('Phi-Down failed')
        return destination/record['Name']
    if client == 'eodag_s3':
        found = dag.search(provider='cop_dataspace_s3', collection='S1_SAR_GRD',
                           id=record['Name'].removesuffix('.SAFE'), raise_errors=True)
        if len(found) != 1 or found[0].remote_location.rstrip('/') != 's3:/'+record['S3Path'].rstrip('/'):
            raise ValueError('EODAG product differs from frozen identity')
        with ThreadPoolExecutor(max_workers=4) as executor:
            return Path(dag.download(found[0], output_dir=str(destination), extract=False,
                                     delete_archive=False, executor=executor))
    prefix = record['S3Path'].removeprefix('/eodata/').rstrip('/')
    if client == 'aws':
        env.update(AWS_ACCESS_KEY_ID=credentials['s3_access_key'],
                   AWS_SECRET_ACCESS_KEY=credentials['s3_secret_key'], AWS_DEFAULT_REGION='eu-central-1',
                   AWS_EC2_METADATA_DISABLED='true', AWS_MAX_ATTEMPTS='1')
        argv = [str(ROOT/'extra_clients_env/bin/aws'), '--endpoint-url',
                'https://eodata.dataspace.copernicus.eu', 's3','cp','s3://eodata/'+prefix+'/',
                str(destination), '--recursive','--only-show-errors']
    else:
        env.update(RCLONE_CONFIG_CDSE_TYPE='s3', RCLONE_CONFIG_CDSE_PROVIDER='Other',
            RCLONE_CONFIG_CDSE_ACCESS_KEY_ID=credentials['s3_access_key'],
            RCLONE_CONFIG_CDSE_SECRET_ACCESS_KEY=credentials['s3_secret_key'],
            RCLONE_CONFIG_CDSE_ENDPOINT='https://eodata.dataspace.copernicus.eu',
            RCLONE_CONFIG_CDSE_REGION='eu-central-1')
        argv = [str(ROOT/'tools/extra_clients_20261121/root/usr/bin/rclone'), 'copy',
            'cdse:eodata/'+prefix,str(destination),'--config=/dev/null','--transfers=4',
            '--checkers=4','--multi-thread-streams=0','--retries=1','--low-level-retries=1','--stats=0','-q']
    subprocess.run(argv,env=env,capture_output=True,timeout=3600,check=True)
    return destination


def validate_safe_checksums(directory):
    root = Path(directory).resolve()
    count = 0
    for stream in ET.parse(root/'manifest.safe').getroot().iter('byteStream'):
        checksum = stream.find('checksum')
        location = stream.find('fileLocation')
        if checksum is None or location is None or checksum.get('checksumName','').upper() != 'MD5':
            continue
        path = (root/location.attrib['href']).resolve()
        if not path.is_relative_to(root):
            raise ValueError('Manifest member outside SAFE')
        with path.open('rb') as f:
            actual = hashlib.file_digest(f,'md5').hexdigest()
        if actual != checksum.text.strip().lower():
            raise ValueError('SAFE provider MD5 mismatch')
        count += 1
    if count == 0:
        raise ValueError('No SAFE MD5 checksums verified')
    return count


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',required=True)
    parser.add_argument('--client',required=True,choices=['phidown','eodag_s3','aws','rclone'])
    parser.add_argument('--output',required=True)
    parser.add_argument('--reference')
    args=parser.parse_args()
    raise SystemExit(run(json.loads(Path(args.config).read_text()),args.client,args.output,args.reference))
