"""One fresh January 2026 download batch through the existing S1 or ASF client."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import logging
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
import zipfile

from q4_transfer import file_sha256, public_url, redact_log, redact_text
from q4_transfer import run as s1_download


def run(config, output):
    started = time.perf_counter()
    started_utc = datetime.now(timezone.utc).isoformat()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    try:
        arm = config['arm']
        if arm not in {'ASF', 'S1_download'}:
            raise ValueError('Expected ASF or S1_download')
        workers = int(config['workers'])
        if workers < 1:
            raise ValueError('workers must be positive')
        manifest = Path(config['assets_path'])
        digest = file_sha256(manifest)
        if digest.lower() != config['manifest_sha256'].lower():
            raise ValueError('Frozen manifest hash mismatch')
        assets = json.loads(manifest.read_text(encoding='utf-8-sig'))
        interval = config.get('interval', ['2026-01-01T00:00:00Z', '2026-02-01T00:00:00Z'])
        if interval != ['2026-01-01T00:00:00Z', '2026-02-01T00:00:00Z']:
            raise ValueError('This experiment is frozen to January 2026')
        if not assets or any(not interval[0] <= a['start'] < interval[1] for a in assets):
            raise ValueError('Empty manifest or acquisition outside January 2026')

        if arm == 'S1_download':
            measured = s1_download(config, output)
            transfer = measured['transfer_and_write_seconds']
            validation = measured['validation_seconds']
            total_bytes = measured['unique_bytes']
            software = measured['software']
            checks = 'known source size and SHA256 for every complete file'
        else:
            import asf_search
            names, urls = [], []
            for asset in assets:
                parsed = urlsplit(asset['url'])
                name = Path(parsed.path).name
                if parsed.scheme not in {'http', 'https'} or name != asset['filename'] or not name.endswith('.zip'):
                    raise ValueError('ASF assets require a matching ZIP filename and HTTP(S) URL')
                if int(asset['bytes']) <= 0 or not re.fullmatch('[0-9a-fA-F]{32}', asset['md5']):
                    raise ValueError('ASF assets require a positive size and provider MD5')
                names.append(name)
                urls.append(asset['url'])
            if len(set(names)) != len(names) or len(set(urls)) != len(urls):
                raise ValueError('Duplicate source filename or URL')
            destination = output / 'downloads'
            destination.mkdir()
            handlers = list(logging.getLogger().handlers)
            for handler in handlers:
                handler.addFilter(redact_log)
            fetch_started = time.perf_counter()
            try:
                asf_search.download_urls(urls=urls, path=str(destination), processes=workers)
            finally:
                for handler in handlers:
                    handler.removeFilter(redact_log)
            transfer = time.perf_counter() - fetch_started
            checked = time.perf_counter()
            rows = []
            for asset, name in zip(assets, names):
                path = destination / name
                if path.stat().st_size != int(asset['bytes']):
                    raise ValueError('GRD size mismatch: ' + name)
                with path.open('rb') as stream:
                    md5 = hashlib.file_digest(stream, 'md5').hexdigest()
                if md5.lower() != asset['md5'].lower():
                    raise ValueError('GRD provider MD5 mismatch: ' + name)
                with zipfile.ZipFile(path) as archive:
                    if archive.testzip() is not None:
                        raise ValueError('GRD ZIP member CRC mismatch: ' + name)
                rows.append({'file': str(path), 'url': public_url(asset['url']),
                             'bytes': path.stat().st_size, 'md5': md5, 'sha256': file_sha256(path)})
            validation = time.perf_counter() - checked
            (output / 'download_assets.json').write_text(json.dumps(rows, indent=2) + '\n', encoding='utf-8')
            total_bytes = sum(row['bytes'] for row in rows)
            software = {'package': 'asf_search', 'version': importlib.metadata.version('asf_search')}
            checks = 'provider size and MD5, ZIP member CRC, recorded SHA256 for every ZIP'

        acquire = time.perf_counter() - started
        download = transfer + validation
        receipt = {'passed': True, 'arm': arm, 'tile': config.get('tile', '17MPU'), 'interval': interval,
                   'started_utc': started_utc, 'completed_utc': datetime.now(timezone.utc).isoformat(),
                   'workers': workers, 'input_state': 'fresh_client', 'files': len(assets),
                   'unique_bytes': total_bytes, 'manifest_sha256': digest,
                   'runner_sha256': file_sha256(__file__), 'software': software,
                   'T_source_prepare': 0.0, 'T_fetch': transfer, 'T_validate': validation,
                   'T_download': download, 'T_acquire': acquire,
                   'fetch_mib_s': total_bytes / 2**20 / transfer,
                   'download_mib_s': total_bytes / 2**20 / download,
                   'acquire_mib_s': total_bytes / 2**20 / acquire,
                   'validation': checks, 'network_wire_bytes': None, 'retry_count': None,
                   'scope': 'Complete native source files; no grid construction; retries remain in elapsed time.'}
        (output / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
        return receipt
    except Exception as error:
        failure = {'passed': False, 'arm': config.get('arm'), 'started_utc': started_utc,
                   'failed_utc': datetime.now(timezone.utc).isoformat(),
                   'elapsed_seconds': time.perf_counter() - started,
                   'error_type': type(error).__name__, 'error': redact_text(str(error))}
        (output / 'failure.json').write_text(json.dumps(failure, indent=2) + '\n', encoding='utf-8')
        raise RuntimeError(failure['error']) from None


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = run(json.loads(Path(args.config).read_text(encoding='utf-8-sig')), args.output)
    print(json.dumps(result), flush=True)
