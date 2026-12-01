"""Count Table 2 from released product identities, without downloading imagery."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    inputs = {'17MPU': 'burst-zarr-q1q2-20261116', '17MQV': 'ecuador-complex-tile-20261117'}
    rows, sources = [], []
    for tile, folder in inputs.items():
        path = args.root / 'experiments' / folder / 'zarr/products.json'
        payload = path.read_bytes()
        products = json.loads(payload)
        if len({p['product_id'] for p in products}) != len(products):
            raise ValueError(f'{tile}: duplicate product identities')
        dates = [p['acquisition_utc'] for p in products]
        for track in sorted({p['track'] for p in products}):
            group = [p for p in products if p['track'] == track]
            platforms = Counter(p['platform'] for p in group)
            directions = {p['direction'] for p in group}
            if len(directions) != 1:
                raise ValueError(f'{tile}, track {track}: mixed directions')
            rows.append(dict(tile=tile, start=min(dates)[:10], end=max(dates)[:10],
                             track=track, direction=directions.pop(),
                             burst_footprints=len({p['burst_id'] for p in group}),
                             **{f'S1{letter}': platforms[f'Sentinel-1{letter}'] for letter in 'ABCD'},
                             total=len(group)))
        sources.append(dict(path=path.relative_to(args.root).as_posix(), products=len(products),
                            sha256=hashlib.sha256(payload).hexdigest()))
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / 'table2_counts.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (args.out / 'receipt.json').write_text(json.dumps(dict(
        scope='Unique archived product IDs and burst footprints; not polarization assets or a live catalog query',
        sources=sources, rows=len(rows)), indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
