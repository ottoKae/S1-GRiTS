from pathlib import Path
import sys

import numpy as np
import zarr

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from q2_track_organization_read import prepare_source_plan, read_monthly


def make_archive(root, observations):
    grid = dict(crs='EPSG:32717', transform=[30., 0., 600000., 0., -30., 9900060.],
                height=1, width=3)
    products = []
    for name, track, orbit, stamp, values, role, nodata in observations:
        partition = name+'.zarr'
        product = dict(selected=True, partition=partition, product_id=name, platform='Sentinel-1A',
                       burst_id=name.split('_')[0], absolute_orbit=orbit, processing_date=stamp,
                       acquisition_utc='2017-01-01T00:00:00Z', track=track,
                       direction='ASCENDING', grid=grid,
                       roles={role:dict(nodata=nodata, dtype='float32')})
        store = zarr.open_group(str(root/'burst_zarr'/partition), mode='w', zarr_format=2)
        store.attrs.update(crs=grid['crs'], transform=grid['transform'])
        store.create_array('product_id', data=np.array([name], dtype='U50'))
        store.create_array(role, data=np.array([[values]], dtype='float32'), chunks=(1, 1, 3))
        products.append(product)
    return products, dict(crs=grid['crs'], transform=grid['transform'], shape=[1, 3])


def test_bursts_pooled_before_median_and_nodata_excluded(tmp_path):
    observations = [
        ('b1_old', 18, 1, '2017-02-01', [100, 100, 100], 'vv', -9999),
        ('b1_new', 18, 1, '2017-03-01', [1, 9999, -1], 'vv', 9999),
        ('b2', 18, 1, '2017-02-01', [3, 9, np.nan], 'vv', -9999),
        ('b3', 18, 2, '2017-02-01', [5, 25, 0], 'vv', -9999),
        ('b4', 120, 3, '2017-02-01', [25, 49, 9], 'vv', -9999),
        ('b5', 120, 4, '2017-02-01', [49, 81, 25], 'vv', -9999),
        ('b6', 120, 5, '2017-02-01', [81, 121, 49], 'vh', -9999),
    ]
    products, grid = make_archive(tmp_path, observations)
    tracks = ['A18', 'A120']
    subsets = [('A18',), ('A120',), ('A18', 'A120')]
    plan = prepare_source_plan(products, tmp_path, tracks)
    ids = {entry['product_id'] for job in plan for entry in job['entries']}
    assert 'b1_old' not in ids and 'b1_new' in ids
    monthly, counts = read_monthly(plan, tmp_path, grid, (0, 0), np.arange(3), 'vv', subsets, tracks)
    expected_power = np.array([[3, 17, np.nan], [37, 65, 17], [5, 37, 17]], dtype='float32')
    np.testing.assert_allclose(monthly[:, 0], 10*np.log10(expected_power), rtol=0, atol=0, equal_nan=True)
    np.testing.assert_array_equal(counts[:, 0], [[3, 2, 0], [2, 2, 2]])
    assert np.isnan(monthly[:, 1:]).all() and not counts[:, 1:].any()
    assert monthly.dtype == np.float32 and counts.dtype == np.uint16
    assert monthly[2, 0, 0] != 10*np.log10(np.float32(20))


def test_exact_center_mapping_and_sparse_pixel_order(tmp_path):
    products, grid = make_archive(tmp_path, [
        ('b1', 18, 1, '2017-02-01', [1, 4, 9], 'vv', -9999),
    ])
    # A half-pixel displacement takes the containing source pixel, including the boundary.
    grid['transform'] = [30., 0., 600015., 0., -30., 9900060.]
    plan = prepare_source_plan(products, tmp_path, ['A18'])
    monthly, counts = read_monthly(plan, tmp_path, grid, (0, 0), np.array([2, 0, 1]),
                                  'vv', [('A18',)], ['A18'])
    expected_power = np.array([np.nan, 4, 9], dtype='float32')
    np.testing.assert_allclose(monthly[0, 0], 10*np.log10(expected_power), atol=0, rtol=0, equal_nan=True)
    np.testing.assert_array_equal(counts[0, 0], [0, 1, 1])
