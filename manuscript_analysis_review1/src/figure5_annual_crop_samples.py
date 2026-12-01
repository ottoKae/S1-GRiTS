"""Freeze maize and soybean Figure 5 samples from the 2021 crop inventory."""
import argparse
import hashlib
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer
import zarr

from figure5_monthly_samples import SCENES, VECTORS


ROOT = Path(__file__).resolve().parents[1]
MGRS = ROOT.parents[2] / 'archive/S1-GRiTS-core-portable-20260821/S1-GRiTS-core/src/s1grits/data/mgrs.parquet'
SOURCE = VECTORS / 'mag_estimacionessegundoperiodo_2021/FA_TIERRA_AGROPECUARIA/EA010_CULTIVO_PERIODO2_2021_A.shp'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    grid = zarr.open_group(str(SCENES), mode='r')
    tf = grid.attrs['transform']
    assert grid.attrs['crs'] == 'EPSG:32717'
    assert tf == [30., 0., 600000., 0., -30., 9900060.]
    x, y = grid['x'][:], grid['y'][:]
    tiles = gpd.read_parquet(MGRS).to_crs('EPSG:4326').set_index('mgrs_tile_id')
    tile = tiles.loc['17MPU', 'geometry']
    polygons = gpd.read_file(SOURCE, engine='pyogrio').to_crs('EPSG:4326')
    transform = Transformer.from_crs('EPSG:4326', grid.attrs['crs'], always_xy=True)
    points, counts = [], {}
    for crop, label in [('MAIZE', 'MAIZ AMARILLO DURO'), ('SOYBEAN', 'SOYA')]:
        frame = polygons[polygons.ncu.eq(label)].copy()
        frame['fid'] = np.arange(len(frame)).astype(str)
        frame['source_row'] = frame.index
        total = len(frame)
        frame = frame[frame.intersects(tile)]
        intersects = len(frame)
        locations = frame.geometry.representative_point()
        xx, yy = transform.transform(locations.x.to_numpy(), locations.y.to_numpy())
        # Match the original four classes' index rounding; reject out-of-grid points instead of clamping.
        cols = np.rint((xx-tf[2])/tf[0]).astype(int)
        rows = np.rint((yy-tf[5])/tf[4]).astype(int)
        keep = locations.covered_by(tile).to_numpy() & (cols >= 0) & (cols < len(x)) & (rows >= 0) & (rows < len(y))
        selected = frame.loc[keep]
        rows, cols = rows[keep], cols[keep]
        locations = locations.loc[keep]
        pixel_x, pixel_y = x[cols], y[rows]
        frame_points = pd.DataFrame(dict(crop=crop, fid=selected.fid.to_numpy(),
            source_row=selected.source_row.to_numpy(), source_class=label,
            longitude=locations.x.to_numpy(), latitude=locations.y.to_numpy(),
            old_row=rows, old_col=cols, pixel_x=pixel_x, pixel_y=pixel_y))
        centres = gpd.GeoSeries(gpd.points_from_xy(pixel_x, pixel_y), crs=grid.attrs['crs']).to_crs('EPSG:4326')
        centre_in_parcel = centres.within(selected.geometry.reset_index(drop=True))
        counts[crop] = dict(source_class=label, total_source_polygons=total,
            polygons_intersecting_tile=intersects, retained_samples=len(selected),
            excluded_representative_point_or_index_outside_tile=intersects-len(selected),
            unique_pixels=int(frame_points[['pixel_x','pixel_y']].drop_duplicates().shape[0]),
            rounded_pixel_centres_inside_labelled_parcel=int(centre_in_parcel.sum()))
        points.append(frame_points)
    samples = pd.concat(points, ignore_index=True)
    assert len(samples) > 0 and not samples.duplicated(['crop','fid']).any()
    target = args.out/'sample_pixels.csv'
    samples.to_csv(target, index=False)
    receipt = dict(tile='17MPU', crs=grid.attrs['crs'], transform=tf,
        source_inventory_year=2021, class_field='ncu', classes=counts,
        sampling='One representative point per labelled polygon; original Figure 5 pixel-index rounding; representative point and index must be within 17MPU. No boundary clamping.',
        temporal_interpretation='Fixed 2021 labelled parcels; trajectories do not establish unchanged crop identity throughout 2016–2026.',
        pixel_interpretation='30 m pixel samples, potentially mixed at parcel edges; parcel samples may share pixels.',
        source_sha256={str(p): sha(p) for p in [*sorted(SOURCE.parent.glob(SOURCE.stem+'.*')), MGRS, SCENES/'.zattrs', Path(__file__)]},
        samples_sha256=sha(target), total_samples=len(samples))
    (args.out/'sampling_receipt.json').write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(counts))


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


if __name__ == '__main__':
    main()
