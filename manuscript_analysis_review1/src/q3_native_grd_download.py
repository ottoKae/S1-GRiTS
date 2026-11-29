"""Fresh GRD download repetitions using curl or aria2 and the frozen ASF manifest."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit
import zipfile

ROOT = Path('/srv/s1grits/analysis_runs/q3_17mpu_2026h1_20261120')


def run(config, output, client):
    started = time.perf_counter()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    receipt = dict(passed=False, arm=client, tile='17MPU',
                   started_utc=datetime.now(timezone.utc).isoformat(),
                   runner_sha256=sha256(Path(__file__)),
                   scope='Complete fresh native GRD ZIPs; no processing or grid construction.')
    try:
        manifest = Path(config['assets_path'])
        if sha256(manifest) != config['manifest_sha256']:
            raise ValueError('Frozen manifest hash mismatch')
        assets = json.loads(manifest.read_text(encoding='utf-8-sig'))
        interval = ['2026-01-01T00:00:00Z', '2026-02-01T00:00:00Z']
        workers = int(config['workers'])
        if not assets or workers < 1 or client not in {'curl', 'aria2'}:
            raise ValueError('Invalid client, worker count or empty manifest')
        for asset in assets:
            url = urlsplit(asset['url'])
            if (url.scheme not in {'http', 'https'} or Path(url.path).name != asset['filename']
                    or not asset['filename'].endswith('.zip')
                    or not interval[0] <= asset['start'] < interval[1]):
                raise ValueError('Expected January 2026 HTTP ZIP assets')
        if len({a['filename'] for a in assets}) != len(assets):
            raise ValueError('Duplicate filenames')
        destination = output / 'downloads'
        destination.mkdir()
        binaries = ROOT / 'tools/extra_clients_20261121/root/usr/bin'
        executable = '/usr/bin/curl' if client == 'curl' else str(binaries / 'aria2c')
        env = os.environ.copy()
        env['LD_LIBRARY_PATH'] = str(binaries.parent / 'lib/x86_64-linux-gnu')
        software = subprocess.run([executable, '--version'], env=env, capture_output=True,
                                  text=True, check=True).stdout.splitlines()[0]
        receipt.update(manifest_sha256=config['manifest_sha256'], interval=interval,
                       workers=workers, connections_per_file=1, input_state='fresh_client',
                       software=software, maximum_attempts=1, files=len(assets))
        fetching = time.perf_counter()
        download_native(client, executable, assets, destination, workers, env)
        receipt['T_fetch'] = time.perf_counter()-fetching
        checking = time.perf_counter()
        rows = []
        for asset in assets:
            path = destination / asset['filename']
            if path.stat().st_size != asset['bytes']:
                raise ValueError('ZIP size mismatch')
            with path.open('rb') as stream:
                md5 = hashlib.file_digest(stream, 'md5').hexdigest()
            if md5.lower() != asset['md5'].lower():
                raise ValueError('Provider MD5 mismatch')
            with zipfile.ZipFile(path) as archive:
                if archive.testzip() is not None:
                    raise ValueError('ZIP CRC mismatch')
            rows.append(dict(file=asset['filename'], bytes=path.stat().st_size, md5=md5,
                             sha256=sha256(path), product_id=asset['product_id']))
        receipt['T_validate'] = time.perf_counter()-checking
        (output / 'download_assets.json').write_text(json.dumps(rows, indent=2)+'\n')
        receipt.update(passed=True, unique_bytes=sum(row['bytes'] for row in rows),
                       validation='Provider size/MD5 and ZIP CRC; SHA256 recorded for every ZIP',
                       T_source_prepare=0.0, T_download=receipt['T_fetch']+receipt['T_validate'])
    except Exception as error:
        # Native stderr and exceptions can contain authenticated redirects.
        receipt['error_type'] = type(error).__name__
    receipt.update(T_acquire=time.perf_counter()-started,
                   completed_utc=datetime.now(timezone.utc).isoformat())
    if receipt['passed']:
        for phase in ('fetch', 'download', 'acquire'):
            receipt[phase+'_mib_s'] = receipt['unique_bytes']/2**20/receipt['T_'+phase]
    (output / 'receipt.json').write_text(json.dumps(receipt, indent=2)+'\n')
    print(json.dumps(receipt), flush=True)
    return receipt


def download_native(client, executable, assets, destination, workers, env):
    netrc = str(Path.home() / '.netrc')
    if client == 'aria2':
        source_list = destination.parent / 'aria2_inputs.txt'
        source_list.write_text(''.join(a['url']+'\n  out='+a['filename']+'\n' for a in assets))
        argv = [executable, '--quiet=true', '--max-tries=1', '--connect-timeout=30', '--timeout=120',
                '--file-allocation=none', '--netrc-path='+netrc, '--max-connection-per-server=1',
                '--split=1', '--max-concurrent-downloads='+str(workers), '--auto-file-renaming=false',
                '--allow-overwrite=false', '--dir='+str(destination), '--input-file='+str(source_list)]
        subprocess.run(argv, env=env, capture_output=True, timeout=3600, check=True)
    else:
        cookies = destination.parent / 'private_cookies'
        cookies.mkdir(mode=0o700)

        def fetch(asset):
            cookie = cookies / (asset['filename']+'.cookies')
            with open(cookie, 'x', opener=lambda p, f: os.open(p, f, 0o600)):
                pass
            argv = [executable, '--fail', '--silent', '--show-error', '--location',
                    '--netrc-file', netrc, '--cookie', str(cookie), '--cookie-jar', str(cookie),
                    '--connect-timeout', '30', '--max-time', '1800',
                    '--output', str(destination / asset['filename']), asset['url']]
            subprocess.run(argv, env=env, capture_output=True, timeout=1810, check=True)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(fetch, assets))


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--client', choices=['aria2', 'curl'], required=True)
    args = parser.parse_args()
    result = run(json.loads(Path(args.config).read_text(encoding='utf-8-sig')), args.output, args.client)
    raise SystemExit(0 if result['passed'] else 2)
