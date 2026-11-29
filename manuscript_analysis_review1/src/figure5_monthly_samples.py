"""Extract the original Figure 5 sample pixels from the complete monthly cube."""
from pathlib import Path
import hashlib
import json
import time

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer
import zarr


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'experiments/figure5-layout-20261123/monthly_samples'
OLD = Path('D:/QGIS/S1-GRiTS-Figures/Figure2-Ecuador')
SCENES = Path('/srv/s1grits/releases/s1-grits/output_ablation_ascending_speckle0/17MPU_ASCENDING/scenes/zarr/S1_scenes.zarr')
CUBE = Path('D:/QGIS/s1grits-dataset/Ecuador_Datasets/S1-GRiTS_Ecuador_40tiles_201601_202606_v3/17MPU/smonthly_ASCENDING/zarr/s1grits_smonthly_17MPU_ASCENDING_TK18.zarr')
VECTORS = Path('D:/QGIS/dataset/Ecuador')
SAMPLES = [
    ('PALM', 'shp_estimacion_cultivo_palma_aceitera_2020/FA_TIERRA_AGROPECUARIA/EA010_CULTIVO_PALMA_ACEITERA_2020_A.shp', 'ncu', 'PALMA ACEITERA', None),
    ('ANNUAL_CROPS', 'mag_estimacionessegundoperiodo_2021/FA_TIERRA_AGROPECUARIA/EA010_CULTIVO_PERIODO2_2021_A.shp', 'ncu', 'ARROZ', None),
    ('TECA', 'shp_plantacion_forestal_2025/FC001_PLANTACION_FORESTAL_2025_A.shp', 'nco', 'TECA', None),
    ('Banana', 'catastro_bananero_v2/L_REGISTROS_ADMINISTRATIVOS.gdb', None, None, 'CATASTRO_BANANERO_A'),
]


def main():
    started = time.monotonic()
    OUT.mkdir(parents=True, exist_ok=True)
    old = zarr.open_group(str(SCENES), mode='r')
    cube = zarr.open_group(str(CUBE), mode='r')
    times = pd.DatetimeIndex(cube['time'][:])
    months = times.to_period('M')
    assert months.equals(pd.period_range('2016-10', '2026-06', freq='M'))
    assert cube.attrs['geometry_group_id'] == '17MPU_ASCENDING_TK18'
    assert cube.attrs['product_variant'] == 'smonthly_raw_nanmedian'
    assert cube.attrs['crs'] == old.attrs['crs']
    transform = Transformer.from_crs('EPSG:4326', cube.attrs['crs'], always_xy=True)
    original_transform = old.attrs['transform']
    old_dates = pd.DatetimeIndex(old['time'][:]).normalize()
    points, sources, checks = [], [], []
    for crop, vector_path, class_col, class_name, layer in SAMPLES:
        feather = OLD / f'data_{crop}_feather/df_ablation_ASCENDING_{crop}_scenes.feather'
        original = pd.read_feather(feather)
        ids = set(original.fid.astype(str))
        polygons = gpd.read_file(VECTORS / vector_path, layer=layer, engine='pyogrio').to_crs('EPSG:4326')
        if class_name:
            polygons = polygons[polygons[class_col].eq(class_name)].copy()
        # The original teak notebook deduplicated OBJECTID; the other three assigned sequential IDs.
        if crop != 'TECA':
            polygons['OBJECTID'] = range(len(polygons))
        polygons = polygons.sort_values('OBJECTID').groupby('OBJECTID', as_index=False).first()
        polygons['fid'] = polygons.OBJECTID.astype(str)
        polygons = polygons[polygons.fid.isin(ids)].copy()
        assert set(polygons.fid) == ids, crop
        locations = polygons.geometry.representative_point()
        xx, yy = transform.transform(locations.x.to_numpy(), locations.y.to_numpy())
        # Retain the exact original sample pixels, including the original index rounding.
        cols = np.rint((xx-original_transform[2])/original_transform[0]).astype(int).clip(0, old['x'].size-1)
        rows = np.rint((yy-original_transform[5])/original_transform[4]).astype(int).clip(0, old['y'].size-1)
        pixel_x, pixel_y = old['x'][:][cols], old['y'][:][rows]
        new_cols = np.rint((pixel_x-cube['x'][0])/30).astype(int)
        new_rows = np.rint((pixel_y-cube['y'][0])/-30).astype(int)
        assert ((new_cols >= 0) & (new_cols < cube['x'].size)).all()
        assert ((new_rows >= 0) & (new_rows < cube['y'].size)).all()
        np.testing.assert_allclose(cube['x'][:][new_cols], pixel_x, rtol=0, atol=1e-6)
        np.testing.assert_allclose(cube['y'][:][new_rows], pixel_y, rtol=0, atol=1e-6)
        frame = pd.DataFrame(dict(crop=crop, fid=polygons.fid.to_numpy(), longitude=locations.x.to_numpy(),
                                 latitude=locations.y.to_numpy(), old_row=rows, old_col=cols,
                                 row=new_rows, col=new_cols, pixel_x=pixel_x, pixel_y=pixel_y))
        for pos in np.linspace(0, len(frame)-1, 8, dtype=int):
            point = frame.iloc[pos]
            record = original[original.fid.astype(str).eq(point.fid)].iloc[0]
            indices = np.flatnonzero(old_dates == pd.Timestamp(record.date).normalize())
            actual = np.array([[old[band][int(t), int(point.old_row), int(point.old_col)]
                                for band in ['VV_dB', 'VH_dB']] for t in indices])
            difference = np.nanmax(np.abs(actual-record[['VV_dB','VH_dB']].to_numpy(dtype=float)), axis=1)
            assert difference.min() < 1e-5, (crop, point.fid, difference)
            checks.append(dict(crop=crop, fid=point.fid, max_abs_difference=float(difference.min())))
        points.append(frame)
        sources.append(dict(crop=crop, vector=str(VECTORS/vector_path), layer=layer,
                            original_feather=str(feather), original_feather_sha256=sha(feather),
                            retained_sample_count=len(frame)))
        print(json.dumps(dict(stage='samples_verified', crop=crop, samples=len(frame))), flush=True)
    points = pd.concat(points, ignore_index=True)
    points.to_csv(OUT/'sample_pixels.csv', index=False)
    rows, cols = points.row.to_numpy(), points.col.to_numpy()
    values = {band: np.full((len(times), len(points)), np.nan, dtype='float32') for band in ['VV_dB','VH_dB']}
    for i, date in enumerate(times):
        support = cube['n_obs'].vindex[i, rows, cols] > 0
        for band in values:
            sample = cube[band].vindex[i, rows, cols]
            values[band][i] = np.where(support & np.isfinite(sample), sample, np.nan)
        if i % 12 == 0 or i == len(times)-1:
            print(json.dumps(dict(stage='monthly_read', completed=i+1, total=len(times),
                                  month=str(months[i]), elapsed_seconds=round(time.monotonic()-started,1))), flush=True)
    outputs = {}
    for crop, frame in points.groupby('crop', sort=False):
        selected = frame.index.to_numpy()
        result = pd.DataFrame(dict(date=np.repeat(months.to_timestamp(), len(frame)),
                                   source_time=np.repeat(times, len(frame)), fid=np.tile(frame.fid, len(times)),
                                   VV_dB=values['VV_dB'][:,selected].ravel(),
                                   VH_dB=values['VH_dB'][:,selected].ravel()))
        target = OUT/f'df_monthly_ASCENDING_{crop}.feather'
        result.to_feather(target)
        outputs[crop] = dict(path=str(target), sha256=sha(target), rows=len(result),
                             valid=result[['VV_dB','VH_dB']].count().to_dict(),
                             first_valid=str(result.dropna(subset=['VV_dB','VH_dB'],how='all').date.min()),
                             last_valid=str(result.dropna(subset=['VV_dB','VH_dB'],how='all').date.max()))
    receipt = dict(source_cube=str(CUBE), source_attrs=dict(cube.attrs), source_time_first=str(times.min()),
                   source_time_last=str(times.max()), months=len(times), first_month=str(months[0]),
                   last_month=str(months[-1]), dates='Calendar-month start, with the stored source timestamp retained separately',
                   sampling='Same sample IDs and 30 m pixel centres as the original per-acquisition figure',
                   total_samples=len(points), sources=sources, original_pixel_checks=checks,
                   support='Finite monthly VV/VH values with n_obs > 0; missing values remain missing',
                   metadata_sha256={p.name:sha(p) for p in CUBE.iterdir() if p.name.startswith('.z')},
                   sample_pixels_sha256=sha(OUT/'sample_pixels.csv'), outputs=outputs,
                   script_sha256=sha(Path(__file__)), elapsed_seconds=time.monotonic()-started)
    (OUT/'extraction_receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(stage='complete', samples=len(points), months=len(times), seconds=receipt['elapsed_seconds'])),flush=True)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


if __name__ == '__main__':
    main()
