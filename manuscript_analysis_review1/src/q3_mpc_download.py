"""Download complete MPC VV/VH assets from a frozen January 2026 STAC manifest."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import time
from urllib.parse import urlsplit

import rasterio
import requests

from q4_transfer import file_sha256


def run(manifest, output, workers=4):
    started = time.perf_counter()
    started_utc = datetime.now(timezone.utc).isoformat()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    try:
        manifest = Path(manifest)
        source = json.loads(manifest.read_text(encoding='utf-8-sig'))
        if workers < 1 or source.get('type') != 'FeatureCollection' or not source.get('features'):
            raise ValueError('Require positive workers and a nonempty STAC FeatureCollection')
        items = source['features']
        identifiers, assets = [], []
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        end = datetime(2026, 2, 1, tzinfo=timezone.utc)
        for item in items:
            identity = item['id']
            if not identity or Path(identity).name != identity or identity in {'.', '..'}:
                raise ValueError('Invalid source item ID')
            if item['collection'] != 'sentinel-1-rtc':
                raise ValueError('Unexpected STAC collection')
            stamp = datetime.fromisoformat(item['properties']['datetime'].replace('Z', '+00:00'))
            if not start <= stamp < end:
                raise ValueError('Source acquisition lies outside January 2026')
            identifiers.append(identity)
            for polarization in ('vv', 'vh'):
                url = item['assets'][polarization]['href']
                parsed = urlsplit(url)
                if parsed.scheme != 'https' or parsed.query:
                    raise ValueError('The frozen STAC assets must contain unsigned HTTPS URLs')
                assets.append({'source_id': identity, 'polarization': polarization,
                               'url': url, 'filename': identity + '_' + polarization + '.tif'})
        if len(set(identifiers)) != len(identifiers) or len({a['url'] for a in assets}) != len(assets):
            raise ValueError('Duplicate source item or asset URL')
        (output / 'source_stac.json').write_bytes(manifest.read_bytes())
        destination = output / 'downloads'
        destination.mkdir()

        fetch_started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(lambda asset: download_asset(asset, destination), assets))
        transfer = time.perf_counter() - fetch_started
        checked = time.perf_counter()
        for row in rows:
            row.update(validate_tiff(row['file']))
        validation = time.perf_counter() - checked
        (output / 'download_assets.json').write_text(json.dumps(rows, indent=2) + '\n', encoding='utf-8')
        total_bytes = sum(row['bytes'] for row in rows)
        acquire = time.perf_counter() - started
        receipt = {'passed': True, 'arm': 'MPC_dpixel_full_assets', 'tile': '17MPU',
                   'interval': [start.isoformat(), end.isoformat()],
                   'started_utc': started_utc, 'completed_utc': datetime.now(timezone.utc).isoformat(),
                   'input_state': 'fresh_client', 'products': len(items), 'files': len(rows),
                   'source_ids': identifiers, 'unique_bytes': total_bytes, 'workers': workers,
                   'manifest_sha256': file_sha256(manifest), 'runner_sha256': file_sha256(__file__),
                   'software': {package: importlib.metadata.version(package) for package in
                                ('planetary-computer', 'requests', 'rasterio')},
                   'T_source_prepare': 0.0, 'T_fetch': transfer, 'T_validate': validation,
                   'T_download': transfer + validation, 'T_acquire': acquire,
                   'fetch_mib_s': total_bytes / 2**20 / transfer,
                   'download_mib_s': total_bytes / 2**20 / (transfer + validation),
                   'acquire_mib_s': total_bytes / 2**20 / acquire,
                   'network_wire_bytes': None, 'retry_count': None,
                   'scope': 'Full native VV/VH COG downloads; T_fetch includes per-asset SAS refresh; no range sampling.'}
        (output / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
        return receipt
    except Exception as error:
        failure = {'passed': False, 'arm': 'MPC_dpixel_full_assets', 'started_utc': started_utc,
                   'failed_utc': datetime.now(timezone.utc).isoformat(),
                   'elapsed_seconds': time.perf_counter() - started,
                   'error_type': type(error).__name__,
                   'error': 'MPC source validation, full-file transfer, or TIFF validation failed; partial files preserved.'}
        (output / 'failure.json').write_text(json.dumps(failure, indent=2) + '\n', encoding='utf-8')
        raise RuntimeError(f"{failure['error']} ({failure['error_type']})") from None


def download_asset(asset, destination):
    import planetary_computer

    path = destination / asset['filename']
    size = fetch_file(planetary_computer.sign(asset['url']), path)
    return {'source_id': asset['source_id'], 'polarization': asset['polarization'],
            'url': asset['url'], 'file': str(path), 'bytes': size}


def fetch_file(url, path):
    with requests.get(url, stream=True, timeout=(30, 120), headers={'Accept-Encoding': 'identity'}) as response:
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError('Expected a full HTTP 200 response')
        with Path(path).open('xb') as stream:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                stream.write(chunk)
        size = Path(path).stat().st_size
        if size == 0 or (response.headers.get('Content-Length') is not None
                         and size != int(response.headers['Content-Length'])):
            raise ValueError('Downloaded file size differs from Content-Length or is empty')
    return size


def validate_tiff(path):
    with rasterio.open(path) as image:
        if image.count != 1:
            raise ValueError('Expected one polarization per native COG')
        for _, window in image.block_windows(1):
            image.read(1, window=window)
        metadata = {'shape': [image.height, image.width], 'crs': str(image.crs),
                    'transform': list(image.transform)[:6], 'dtype': image.dtypes[0]}
    return {**metadata, 'sha256': file_sha256(path)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    print(json.dumps(run(args.manifest, args.output, args.workers)), flush=True)
