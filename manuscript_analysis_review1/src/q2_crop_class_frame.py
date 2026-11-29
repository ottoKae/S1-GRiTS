"""Audit the Materials eight-class masks against the existing Q2 vegetation frames."""
from pathlib import Path
import hashlib
import json

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from shapely.geometry import box

from figure5_monthly_samples import SAMPLES, VECTORS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'experiments/q2-eight-classes-20261125'
FRAMES = {
    '17MPU': ROOT/'experiments/burst-zarr-q1q2-20261116/tile_inference',
    '17MQV': ROOT/'experiments/17mqv-science-20261118/deployment/planning/tile_inference',
}
CLASSES = ['Oil Palm', 'Banana', 'Paddy', 'Maize', 'Soybean', 'Teak', 'Native forest', 'Paramo']


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    crops = {}
    source_records = []
    for key, relative, field, value, layer in SAMPLES:
        source = VECTORS/relative
        frame = gpd.read_file(source, layer=layer, engine='pyogrio').to_crs('EPSG:32717')
        if key == 'ANNUAL_CROPS':
            for label, code in [('Paddy', 'ARROZ'), ('Maize', 'MAIZ AMARILLO DURO'), ('Soybean', 'SOYA')]:
                crops[label] = frame[frame.ncu.eq(code)].copy()
        else:
            label = {'PALM':'Oil Palm', 'Banana':'Banana', 'TECA':'Teak'}[key]
            crops[label] = frame[frame[field].eq(value)].copy() if field else frame
        source_records.append(dict(source=str(source), field=field, layer=layer))
    counts, overlaps, crosswalk, receipts = [], [], [], {}
    for tile, folder in FRAMES.items():
        target = OUT/tile
        target.mkdir(exist_ok=True)
        with rasterio.open(folder/'landcover_class.tif') as ds:
            land, profile, tf, extent = ds.read(1), ds.profile, ds.transform, box(*ds.bounds)
        with rasterio.open(folder/'vegetation_mask.tif') as ds:
            old = ds.read(1).astype(bool)
        with rasterio.open(folder/'roi_mask.tif') as ds:
            roi = ds.read(1).astype(bool)
        classes = pd.read_csv(folder/'landcover_classes.csv')
        labels = classes.set_index('category').code.to_dict()
        code_map = np.zeros(land.shape, dtype='uint8')
        crop_count = np.zeros_like(code_map)
        bits = np.zeros_like(code_map)
        for label, category in [('Native forest','BOSQUE NATIVO'), ('Paramo','PARAMO')]:
            if category in labels:
                code_map[land == labels[category]] = CLASSES.index(label)+1
        for i, label in enumerate(CLASSES[:6], 1):
            frame = crops[label]
            selected = frame[frame.intersects(extent)].copy()
            selected.geometry = selected.geometry.make_valid().intersection(extent)
            selected = selected[~selected.geometry.is_empty]
            selected.to_parquet(target/(label.replace(' ', '_')+'_source.parquet'))
            mask = rasterize([(geom,1) for geom in selected.geometry], out_shape=land.shape,
                transform=tf, fill=0, dtype='uint8', all_touched=False).astype(bool) if len(selected) else np.zeros_like(roi)
            mask &= roi
            crop_count += mask
            bits[mask] |= 1 << (i-1)
            code_map[mask] = i
        conflict = crop_count > 1
        code_map[conflict] = 255
        code_map[~roi] = 0
        selected_mask = (code_map > 0) & (code_map < 255)
        for i, label in enumerate(CLASSES, 1):
            mask = code_map == i
            counts.append(dict(tile=tile, class_code=i, class_name=label, pixels=int(mask.sum()),
                area_km2=float(mask.sum()*.0009), common_old_pixels=int((mask&old).sum()),
                outside_old_pixels=int((mask&~old).sum())))
            for row in classes.itertuples():
                n = int((mask & (land == row.code)).sum())
                if n:
                    crosswalk.append(dict(tile=tile, new_class=label, old_class=row.category, pixels=n))
        for value, n in zip(*np.unique(bits[conflict], return_counts=True)):
            overlaps.append(dict(tile=tile, classes=' | '.join(CLASSES[i] for i in range(6) if value & (1<<i)), pixels=int(n)))
        for name, array in [('class_mask',code_map), ('crop_conflict',conflict.astype('uint8'))]:
            profile.update(dtype='uint8', count=1, nodata=None, compress='deflate')
            with rasterio.open(target/(name+'.tif'), 'w', **profile) as ds:
                ds.write(array,1)
                ds.update_tags(pixel_rule='center', unassigned_code='0', conflicting_crop_code='255',
                    purpose='fixed reference classes; not annual crop truth')
        receipts[tile] = dict(old_pixels=int(old.sum()), new_pixels=int(selected_mask.sum()),
            common_pixels=int((old&selected_mask).sum()), added_pixels=int((~old&selected_mask).sum()),
            old_only_pixels=int((old&~selected_mask).sum()), conflicting_crop_pixels=int(conflict.sum()),
            old_inputs={str(p):sha(p) for p in [folder/'vegetation_mask.tif', folder/'landcover_class.tif', folder/'landcover_classes.csv']},
            outputs={p.name:sha(p) for p in target.iterdir() if p.is_file()})
    pd.DataFrame(counts).to_csv(OUT/'class_counts.csv',index=False)
    pd.DataFrame(crosswalk).to_csv(OUT/'old_new_crosswalk.csv',index=False)
    pd.DataFrame(overlaps,columns=['tile','classes','pixels']).to_csv(OUT/'crop_overlap_counts.csv',index=False)
    receipt = dict(stage='spatial_frame_audit', scientific_metrics_started=False, classes=CLASSES,
        sources=source_records, tiles=receipts, source_script_sha256=sha(Path(__file__)),
        overlap_policy='Crop polygons override MAG forest/paramo; same-crop union; conflicting crop classes excluded (255), with counts retained.',
        temporal_scope='Fixed reference labels (2020/2021/2025 and banana cadastral inventory), not year-specific crop identity.')
    (OUT/'frame_audit.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(pd.DataFrame(counts).to_string(index=False))
    print(json.dumps({tile:{k:v for k,v in data.items() if isinstance(v,int)} for tile,data in receipts.items()}))


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


if __name__ == '__main__':
    main()
