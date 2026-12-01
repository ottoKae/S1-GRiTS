"""Exercise the public Table 2 entry against small archived-product inventories."""
import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture
def inventories(tmp_path):
    for folder in ('burst-zarr-q1q2-20261116', 'ecuador-complex-tile-20261117'):
        path = tmp_path / 'experiments' / folder / 'zarr/products.json'
        path.parent.mkdir(parents=True)
        records = [
            dict(product_id='p1', acquisition_utc='2020-01-01T00:00:00Z', track=18,
                 direction='ASCENDING', burst_id='b1', platform='Sentinel-1A'),
            dict(product_id='p2', acquisition_utc='2020-02-01T00:00:00Z', track=18,
                 direction='ASCENDING', burst_id='b1', platform='Sentinel-1B'),
            dict(product_id='p3', acquisition_utc='2020-03-01T00:00:00Z', track=40,
                 direction='DESCENDING', burst_id='b2', platform='Sentinel-1C'),
        ]
        path.write_text(json.dumps(records), encoding='utf8')
    return tmp_path


def test_counts_distinguish_products_from_burst_footprints(inventories):
    command = Path(__file__).resolve().parents[1] / 'tooling/reproduce_table2.py'
    result = subprocess.run([sys.executable, str(command), '--root', str(inventories),
                             '--out', str(inventories / 'output')], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    with (inventories / 'output/table2_counts.csv').open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 4
    asc = next(row for row in rows if row['tile'] == '17MPU' and row['track'] == '18')
    assert (asc['burst_footprints'], asc['S1A'], asc['S1B'], asc['S1C'], asc['S1D'], asc['total']) == ('1', '1', '1', '0', '0', '2')
    assert (asc['start'], asc['end']) == ('2020-01-01', '2020-03-01')
    source = inventories / 'experiments/burst-zarr-q1q2-20261116/zarr/products.json'
    records = json.loads(source.read_text())
    source.write_text(json.dumps(records + [records[0]]), encoding='utf8')
    result = subprocess.run([sys.executable, str(command), '--root', str(inventories),
                             '--out', str(inventories / 'duplicate')], capture_output=True, text=True)
    assert result.returncode != 0
    assert 'duplicate product identities' in result.stderr
