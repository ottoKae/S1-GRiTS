"""Real GeoTIFF/ODC/production-writer acceptance for the Q3 scene adapter."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import Affine
import zarr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from q3_rtc_cube import run


@pytest.fixture
def inputs(tmp_path):
    rows, assets = [], []
    for number, (stamp, power, orbit) in enumerate([
        ('2026-01-01T00:00:00Z', 1., 100), ('2026-01-01T00:00:01Z', 9., 100),
        ('2026-01-13T00:00:00Z', 4., 101), ('2026-06-01T00:00:00Z', 16., 102),
    ]):
        row = {'opera_id': f'product_{number}', 'jpl_burst_id': f'T018-03864{number % 2 + 7}-IW1',
               'platform': 'S1A', 'orbit_pass': 'ASCENDING', 'track_number': 18,
               'acquisition_id': f'event_{orbit}', 'acq_dt': stamp, 'pass_id': orbit,
               'acq_group_id_within_mgrs_tile': 1}
        for band, column in [('VV', 'url_copol'), ('VH', 'url_crosspol')]:
            path = tmp_path / f'{number}_{band}.tif'
            values = np.full((4, 4), power if band == 'VV' else power/2, dtype='float32')
            if number == 0:
                values[:, 1] = [np.nan, 0, -1, -9999]
                values[0, 2] = np.inf
            transform = Affine(30, 0, 600030 if number == 1 else 600000, 0, -30, 9900060)
            with rasterio.open(path, 'w', driver='GTiff', height=4, width=4, count=1,
                               dtype='float32', crs='EPSG:32717', transform=transform, nodata=-9999) as dataset:
                dataset.write(values, 1)
            url = f'https://example.invalid/{path.name}'
            row[column] = url
            assets.append({'url': url, 'native_path': str(path), 'bytes': path.stat().st_size,
                           'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        rows.append(row)
    pd.DataFrame(rows).to_csv(tmp_path / 'rows.csv', index=False)
    (tmp_path / 'assets.json').write_text(json.dumps(assets))
    return {'rows_path': str(tmp_path / 'rows.csv'), 'assets_path': str(tmp_path / 'assets.json'),
            'core_src': str(ROOT.parent / 'src'), 'input_state': 'source_ready', 'operation': 'build',
            'grid': {'crs': 'EPSG:32717', 'transform': [30, 0, 600000, 0, -30, 9900060],
                     'width': 260, 'height': 4}, 'tile': '17MPU', 'direction': 'ASCENDING',
            'platform': 'S1A', 'track': 18, 'start': '2026-01-01', 'end': '2026-07-01',
            'workers': 1, 'compute_workers': 2}


def execute(config, destination):
    if config['arm'] == 'S1_scenes':
        return run(config, destination)
    # Keep odc's affine>=3 separate from production's affine2 process.
    destination.mkdir(parents=True, exist_ok=True)
    config_path = destination / 'config.json'
    receipt_path = destination / 'receipt.json'
    config_path.write_text(json.dumps(config))
    script = ("import json,sys; from pathlib import Path; sys.path[:0]=sys.argv[1:3]; "
              "from q3_rtc_cube import run; r=run(json.loads(Path(sys.argv[3]).read_text()),Path(sys.argv[4])); "
              "Path(sys.argv[5]).write_text(json.dumps(r,default=str))")
    subprocess.run([sys.executable, '-c', script, str(ROOT / 'experiments/s5b/deps'), str(ROOT / 'src'),
                    str(config_path), str(destination), str(receipt_path)], check=True)
    return json.loads(receipt_path.read_text())


def read(result):
    group = zarr.open_group(result['stores'][0], mode='r')
    data = {name: group[name][...] for name in ('VV_dB', 'VH_dB', 'time', 'x', 'y', 'spatial_ref')}
    encoding = {name: (group[name].dtype, group[name].chunks, group[name].compressors)
                for name in ('VV_dB', 'VH_dB')}
    group.store.close()
    return data, encoding, pd.read_parquet(result['source_index'])


def test_real_odc_and_production_match_overlaps_invalid_values_and_multiple_events(inputs, tmp_path):
    s1 = execute({**inputs, 'arm': 'S1_scenes'}, tmp_path / 's1')
    odc = execute({**inputs, 'arm': 'ODC_scenes'}, tmp_path / 'odc')
    expected, encoding, source_index = read(s1)
    actual, other_encoding, other_index = read(odc)
    assert s1['events_total'] == odc['events_total'] == 3
    assert expected['VV_dB'][0, 0, 1] == pytest.approx(10*np.log10(9), abs=1e-5)
    assert expected['VV_dB'][0, 0, 2] == pytest.approx(10*np.log10(9), abs=1e-5)
    assert expected['VV_dB'][0, 3, 1] == pytest.approx(10*np.log10(9), abs=1e-5)
    assert np.isnan(expected['VV_dB'][0, 1:3, 1]).all()
    for name in expected:
        if name.endswith('_dB'):
            np.testing.assert_allclose(actual[name], expected[name], rtol=0, atol=1e-5, equal_nan=True)
        else:
            np.testing.assert_array_equal(actual[name], expected[name])
    assert encoding == other_encoding
    pd.testing.assert_frame_equal(source_index, other_index)


@pytest.mark.parametrize('arm', ['S1_scenes', 'ODC_scenes'])
def test_append_matches_rebuild_and_preserves_seed_and_old_source_entries(inputs, tmp_path, arm):
    seed = execute({**inputs, 'arm': arm, 'end': '2026-06-01'}, tmp_path / 'seed')
    before, _, old_index = read(seed)
    independent = tmp_path / 'independent_seed'
    shutil.copytree(seed['output_root'], independent)
    updated = execute({**inputs, 'arm': arm, 'operation': 'update', 'start': '2026-06-01',
                       'existing_output_root': str(independent)}, tmp_path / 'update')
    rebuilt = execute({**inputs, 'arm': arm}, tmp_path / 'rebuild')
    after, _, index = read(updated)
    fresh, _, fresh_index = read(rebuilt)
    for name in fresh:
        np.testing.assert_array_equal(after[name], fresh[name])
        np.testing.assert_array_equal(read(seed)[0][name], before[name])
        np.testing.assert_array_equal(after[name][:2] if name in ('time', 'VV_dB', 'VH_dB') else after[name], before[name])
    pd.testing.assert_frame_equal(index.iloc[:2].reset_index(drop=True), old_index)
    pd.testing.assert_frame_equal(index, fresh_index)
    assert updated['events_before'] == 2 and updated['events_added'] == 1


@pytest.mark.parametrize('arm', ['S1_scenes', 'ODC_scenes'])
def test_update_can_create_new_satellite_group(inputs, tmp_path, arm):
    frame = pd.read_csv(inputs['rows_path'])
    frame['platform'] = 'S1D'
    rows_path = tmp_path / 'new_satellite.csv'
    frame.to_csv(rows_path, index=False)
    result = execute({**inputs, 'rows_path': str(rows_path), 'platform': 'S1D', 'arm': arm,
                      'operation': 'update', 'start': '2026-06-01',
                      'existing_output_root': str(tmp_path / 'new_group')}, tmp_path / 'update')
    assert result['events_before'] == 0 and result['events_total'] == 1
    assert read(result)[2].platform.tolist() == ['S1D']


def test_build_refuses_overwrite_and_input_corruption_before_writing(inputs, tmp_path):
    config = {**inputs, 'arm': 'S1_scenes'}
    run(config, tmp_path / 'accepted')
    with pytest.raises(FileExistsError):
        run(config, tmp_path / 'accepted')
    asset = json.loads(Path(inputs['assets_path']).read_text())[0]
    with Path(asset['native_path']).open('ab') as stream:
        stream.write(b'changed')
    with pytest.raises(ValueError, match='Frozen source differs'):
        run(config, tmp_path / 'corrupted')
    assert not (tmp_path / 'corrupted/product').exists()
