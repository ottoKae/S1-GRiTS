"""Freeze polygon representative pixels for the two natural-vegetation preview classes."""
from pathlib import Path
import hashlib
import json

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'experiments/figure5-eight-classes-20261125'
FRAMES = {
    '17MPU': ROOT/'experiments/burst-zarr-q1q2-20261116/tile_inference',
    '17MQV': ROOT/'experiments/17mqv-science-20261118/planning/tile_inference',
}


def main():
    for tile, crop, category, code in [('17MPU','FOREST','BOSQUE NATIVO',7),('17MQV','PARAMO','PARAMO',8)]:
        target = OUT/tile/'inputs'
        target.mkdir(parents=True,exist_ok=True)
        source = FRAMES[tile]/'source_landcover_clipped.parquet'
        mask_path = ROOT/'experiments/q2-eight-classes-20261125'/tile/'class_mask.tif'
        frame = gpd.read_parquet(source)
        frame = frame[frame.niv2.eq(category)].copy()
        points = frame.geometry.representative_point()
        with rasterio.open(mask_path) as ds:
            assert frame.crs == ds.crs
            mask, tf = ds.read(1), ds.transform
            rows, cols = rasterio.transform.rowcol(tf,points.x,points.y)
            rows, cols = np.array(rows),np.array(cols)
            inside = (rows>=0)&(rows<ds.height)&(cols>=0)&(cols<ds.width)
            keep = inside.copy()
            keep[inside] &= mask[rows[inside],cols[inside]] == code
            pixel_x,pixel_y = rasterio.transform.xy(tf,rows[keep],cols[keep])
        selected = frame.loc[keep]
        centres = gpd.GeoSeries(gpd.points_from_xy(pixel_x,pixel_y),crs=frame.crs,index=selected.index)
        interior = centres.covered_by(selected.geometry).to_numpy()
        selected = selected.iloc[np.flatnonzero(interior)]
        locations = points.loc[selected.index].to_crs('EPSG:4326')
        samples = pd.DataFrame(dict(crop=crop, fid=selected.index.astype(str),tile=tile,
            longitude=locations.x.to_numpy(),latitude=locations.y.to_numpy(),
            row=rows[keep][interior],col=cols[keep][interior],
            pixel_x=np.asarray(pixel_x)[interior],pixel_y=np.asarray(pixel_y)[interior]))
        assert len(samples)>0 and not samples.duplicated(['crop','fid']).any()
        samples.to_csv(target/'sample_pixels.csv',index=False)
        receipt = dict(tile=tile,crop=crop,reference_year=2020,source_class=category,
            source_polygons=len(frame),retained_samples=len(samples),
            outside_or_class_conflict=int((~keep).sum()),pixel_centre_outside_own_polygon=int((~interior).sum()),
            unique_pixels=len(samples[['row','col']].drop_duplicates()),
            selection='All clipped MAG polygons: representative point, containing 30 m pixel; centre must lie in its polygon and frozen class mask. No SAR-response filtering.',
            interpretation='Fixed reference patches; no claim of unchanged class identity or causal elevation effects.',
            source_sha256={str(p):sha(p) for p in [source,mask_path,Path(__file__)]},
            sample_pixels_sha256=sha(target/'sample_pixels.csv'))
        (target/'sampling_receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({k:receipt[k] for k in ['tile','crop','source_polygons','retained_samples','unique_pixels']}))


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


if __name__ == '__main__':
    main()
