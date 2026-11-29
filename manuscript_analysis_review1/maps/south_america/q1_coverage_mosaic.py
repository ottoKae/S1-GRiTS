"""Native-grid, January-first joint VV/VH selection for the Q1 coverage demo."""
import json
from pathlib import Path

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import Window
from shapely import wkt
from shapely.geometry import shape
from shapely.ops import transform as project
from s1grits.asf_output_writing import _build_grid_from_mgrs_tile, _get_mgrs_tile_geometry_wkt


def build_tile(tile, epsg, sources, outputpath, landgeometry4326):
    """Sources are already ranked by month, then frozen direction/platform/track priority."""
    outputpath = Path(outputpath)
    transform, width, height, _, _ = _build_grid_from_mgrs_tile(tile, f'EPSG:{epsg}', 30)
    values = fill_sources(transform, width, height, epsg, sources)
    projector = Transformer.from_crs(4326, epsg, always_xy=True).transform
    tile_geom = project(projector, wkt.loads(_get_mgrs_tile_geometry_wkt(tile)))
    inside = geometry_mask([tile_geom], (height, width), transform, invert=True)
    values[:, ~inside] = np.nan
    land = geometry_mask([project(projector, shape(landgeometry4326))], (height, width), transform, invert=True) & inside
    valid = np.isfinite(values[:2]).all(axis=0)
    profile = dict(driver='GTiff',height=height,width=width,count=3,crs=f'EPSG:{epsg}',transform=transform,
                   dtype='float32',nodata=np.nan,tiled=True,blockxsize=512,blockysize=512,
                   compress='deflate',predictor=3,BIGTIFF='IF_SAFER')
    save(outputpath, values, profile)
    report = dict(tile=tile,epsg=epsg,shape=[height,width],path=str(outputpath),sources=[dict(s,source_id=i) for i,s in enumerate(sources,1)],
                  land_pixels=int(land.sum()),valid_land_pixels=int((land & valid).sum()),
                  missing_land_pixels=int((land & ~valid).sum()),joint_valid_pixels=int(valid.sum()),write_readback_exact=True,
                  policy='first jointly finite VV/VH source; months 2026-01 then 02 then 03; native aligned copy without resampling')
    outputpath.with_suffix('.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def fill_sources(transform, width, height, epsg, sources):
    months = [s['month'] for s in sources]
    if any(m not in ['2026-01','2026-02','2026-03'] for m in months) or months != sorted(months):
        raise ValueError('Sources must be ordered January, February, March 2026')
    result = np.full((3,height,width),np.nan,'float32')
    for index,source in enumerate(sources,1):
        with rasterio.open(source['path']) as src:
            tf=src.transform
            offsets=((tf.c-transform.c)/30,(transform.f-tf.f)/30)
            if src.crs.to_epsg()!=epsg or not np.allclose([tf.a,tf.b,tf.d,tf.e],[30,0,0,-30],rtol=0,atol=1e-9) or not np.allclose(offsets,np.round(offsets),rtol=0,atol=1e-6):
                raise ValueError(f'Unaligned native source: {source["path"]}')
            bands=[src.descriptions.index(b)+1 for b in ['VV_dB','VH_dB']]
            col,row=map(lambda v:int(round(v)),offsets)
            x0,y0=max(0,col),max(0,row);x1,y1=min(width,col+src.width),min(height,row+src.height)
            if x1<=x0 or y1<=y0:
                continue
            data=src.read(bands,window=Window(x0-col,y0-row,x1-x0,y1-y0),masked=True).filled(np.nan)
            target=result[:,y0:y1,x0:x1]
            use=np.isfinite(data).all(axis=0)&~np.isfinite(target[2])
            target[:2,use]=data[:,use];target[2,use]=index
    return result


def could_fill(outputpath, footprints4326, landgeometry4326):
    outputpath=Path(outputpath)
    if not outputpath.exists():
        return True
    with rasterio.open(outputpath) as src:
        valid=np.isfinite(src.read([1,2])).all(axis=0)
        projector=Transformer.from_crs(4326,src.crs,always_xy=True).transform
        land=geometry_mask([project(projector,shape(landgeometry4326))],src.shape,src.transform,invert=True)
        footprints=[project(projector,shape(g)) for g in footprints4326]
        if not footprints:
            return False
        candidate=geometry_mask(footprints,src.shape,src.transform,invert=True)
        return bool((land & ~valid & candidate).any())


def split_months(outputpath):
    """Keep months separate so neighbouring tiles cannot overwrite January with February."""
    outputpath=Path(outputpath)
    record=json.loads(outputpath.with_suffix('.json').read_text())
    with rasterio.open(outputpath) as src:
        values=src.read();profile=src.profile.copy()
    outputs=[]
    for month in ['2026-01','2026-02','2026-03']:
        ids=[s['source_id'] for s in record['sources'] if s['month']==month]
        mask=np.isin(values[2],ids)
        if not mask.any():
            continue
        data=values.copy();data[:,~mask]=np.nan
        path=outputpath.with_name(outputpath.stem+'_'+month.replace('-','')+'.tif')
        save(path,data,profile)
        outputs.append(dict(month=month,path=str(path),source_manifest=str(outputpath.with_suffix('.json')),joint_valid_pixels=int(mask.sum())))
    return outputs


def save(path, values, profile):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    partial=path.with_suffix('.writing.tif')
    with rasterio.open(partial,'w',**profile) as dst:
        dst.write(values);dst.descriptions=('VV_dB','VH_dB','source_id')
    with rasterio.open(partial) as src:
        for _,window in src.block_windows(1):
            y,x,h,w=map(int,[window.row_off,window.col_off,window.height,window.width])
            np.testing.assert_array_equal(src.read(window=window),values[:,y:y+h,x:x+w])
    partial.replace(path)
