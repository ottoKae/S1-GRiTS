"""Prepare Figure 5 or Figure 6 display inputs from the retained map overview bundle."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOUTH = 'experiments/south-america-monthly-20261118/continental_tv_map_20261124'


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--overviews', type=Path, required=True,
                        help='Directory containing overview_inventory.csv, map_source_data.zip and overview TIFFs')
    parser.add_argument('--figure', choices=['5', '6'], required=True)
    parser.add_argument('--out', type=Path, default=ROOT, help='Analysis replay root containing experiments/')
    args = parser.parse_args()
    with (args.overviews / 'overview_inventory.csv').open(encoding='utf-8-sig', newline='') as stream:
        inventory = list(csv.DictReader(stream))
    selected = [r for r in inventory if (r['figure'] == '5') == (args.figure == '5')]
    assert len(selected) == (1 if args.figure == '5' else 7)
    for row in selected:
        source = args.overviews / row['filename']
        assert source.stat().st_size == int(row['bytes']) and sha(source) == row['sha256'], source
    outputs = []
    with zipfile.ZipFile(args.overviews / 'map_source_data.zip') as archive:
        if args.figure == '5':
            paths = {
                'boundaries/south_america.geojson':
                    'experiments/south-america-monthly-20261118/catalogue_deployment/planning/south_america.geojson',
                'evidence/south_america/map_acceptance.json': SOUTH + '/map_acceptance.json',
            }
        else:
            paths = {
                'boundaries/nass_watershed.geojson':
                    'experiments/figure9-five-sites-20261126/inputs/nass/nass_watershed.geojson',
                'boundaries/terneysky_boundary.geojson':
                    'experiments/figure9-seven-regions-20261126/inputs/terneysky_boundary.geojson',
                'evidence/nass/panel_receipt.json':
                    'experiments/figure9-five-sites-20261126/inputs/nass/panel_receipt.json',
            }
        for member, relative in paths.items():
            target = args.out / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(member))
            outputs.append(relative)
    if args.figure == '5':
        output = args.out / SOUTH / 'SouthAmerica_2026Q1_TVContrast.png'
        subprocess.run([sys.executable, str(ROOT / 'maps/south_america/render_selected_tv.py'),
                        '--overview', str(args.overviews / selected[0]['filename']),
                        '--boundary', str(args.out / paths['boundaries/south_america.geojson']),
                        '--out', str(output)], check=True)
        reference = json.loads((ROOT / 'maps/figure5_reference.json').read_text())
        assert sha(output) == reference['image_sha256'], 'Adopted PNG differs; use the documented Matplotlib 3.11.0 environment'
        outputs.append(output.relative_to(args.out).as_posix())
    else:
        panels = json.loads((ROOT / 'maps/adopted_regional_panels.json').read_text())
        by_panel = {row['panel']: row for row in selected}
        for panel in panels:
            row = by_panel[panel['panel']]
            output = args.out / panel['source_image']
            output.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([sys.executable, str(ROOT / 'maps/render_overview.py'),
                            str(args.overviews / row['filename']), str(output), '--max-size',
                            str(max(int(row['width']), int(row['height'])))], check=True)
            outputs.append(panel['source_image'])
    receipt = {
        'figure': args.figure,
        'scope': 'Input preparation from retained overviews; no SAR production or publication',
        'inventory_sha256': sha(args.overviews / 'overview_inventory.csv'),
        'map_source_archive_sha256': sha(args.overviews / 'map_source_data.zip'),
        'input_rasters': {row['filename']: row['sha256'] for row in selected},
        'outputs': {name: sha(args.out / name) for name in outputs},
    }
    (args.out / f'map_preparation_figure{args.figure}.json').write_text(
        json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print(f'Prepared {len(outputs)} inputs for Figure {args.figure}')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


if __name__ == '__main__':
    main()
