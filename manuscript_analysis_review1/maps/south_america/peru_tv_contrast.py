"""Native full-support TV/contrast, followed by the original MGRS output clip."""
import argparse
from datetime import datetime, timezone
import gc
import hashlib
import json
from pathlib import Path
import resource
import time
import cv2
import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.shutil import copy as raster_copy
from rasterio.windows import from_bounds
from shapely import wkt
from shapely.ops import transform as transform_geometry
from pyproj import Transformer
from s1grits.asf_array_processing import despeckle_2d, compute_glcm_texture_bands
from s1grits.asf_output_writing import _get_mgrs_tile_geometry_wkt

ROOT = Path('/srv/s1grits/analysis_runs/south_america_monthly_20261118')
STATE = ROOT/'peru_tv_contrast'
OUT = Path('/srv/s1grits/volumes/hdd16/S1-GRiTS_Peru_202601_TVContrast_20261118')
TEXTURE = dict(inputs=['VV_dB'],metrics=['contrast'],window_size=5,distance=1,angles=[0,90],
               average_angles=True,levels=16,vv_db_range=[-25.,5.])
NAMES = ('VV_TV_dB','VH_TV_dB','VV_TV_glcm_CONTR')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tile',required=True)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    tile = args.tile
    receipt = STATE/'processed_receipts'/(tile+'.json')
    receipt.parent.mkdir(exist_ok=True)
    if receipt.exists() and json.loads(receipt.read_text()).get('passed'):
        return
    prepared = json.loads((STATE/'raw_receipts'/(tile+'.json')).read_text())
    assert prepared['passed']
    old = json.loads((ROOT/'map_light/receipts'/(tile+'.json')).read_text())
    assert old['passed'], 'Original monthly acceptance is required before TV comparison'
    groups = json.loads(Path(old['acceptance']).read_text())['groups']
    baseline = {x['product_group']:x['cog'] for x in groups}
    records = []
    started = time.monotonic()
    for source in prepared['cogs']:
        group = Path(source).stem.removeprefix('s1grits_smonthly_').removesuffix('_2026-01')
        assert group in baseline, f'Unclipped group {group} lacks an accepted raw baseline'
        records.append(process(tile,group,Path(source),Path(baseline[group])))
        write(receipt,dict(tile=tile,passed=False,stage='processing',groups=records))
    assert set(x['group'] for x in records)==set(baseline)
    write(receipt,dict(tile=tile,passed=True,stage='filtered_written_seam_gate_pending',groups=records,
        elapsed_seconds=time.monotonic()-started,peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,
        source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),texture=TEXTURE,
        tv=dict(method='tv_bregman',reg_param=5.,domain='dB within native linear-input function'),
        processing_order=['native_unclipped_power_nanmedian','VV_VH_TV_full_support','VV_contrast_full_support','MGRS_clip']))


def process(tile,group,source,baseline):
    output = OUT/'products'/tile
    output.mkdir(parents=True,exist_ok=True)
    support_dir = OUT/'support'/tile
    support_dir.mkdir(parents=True,exist_ok=True)
    support = support_dir/(group+'_TVContrast_unclipped.tif')
    target = output/(group+'_TVContrast_202601.tif')
    started = time.monotonic()
    with rasterio.open(source) as src, rasterio.open(baseline) as ref:
        assert src.crs == ref.crs and abs(src.transform.a-30)<1e-6
        profile = src.profile.copy()
        ref_profile = ref.profile.copy()
        offsets = from_bounds(*ref.bounds,transform=src.transform)
        assert abs(offsets.col_off-round(offsets.col_off))<1e-4 and abs(offsets.row_off-round(offsets.row_off))<1e-4
        x,y=round(offsets.col_off),round(offsets.row_off)
        h,w=ref.height,ref.width
        assert x>=0 and y>=0 and x+w<=src.width and y+h<=src.height
        bands=[src.descriptions.index(n)+1 for n in ['VV_dB','VH_dB']]
        values=src.read(bands,masked=True).filled(np.nan)
        expected=ref.read([ref.descriptions.index(n)+1 for n in ['VV_dB','VH_dB']],masked=True).filled(np.nan)
        geometry=transform_geometry(Transformer.from_crs(4326,src.crs,always_xy=True).transform,
                                    wkt.loads(_get_mgrs_tile_geometry_wkt(tile)))
        inside=geometry_mask([geometry],out_shape=(h,w),transform=ref.transform,invert=True)
        actual=values[:,y:y+h,x:x+w].copy()
        actual[:,~inside]=np.nan
        assert np.array_equal(np.isfinite(actual),np.isfinite(expected)), f'{group}: raw mask changed'
        valid=np.isfinite(expected)
        difference=float(np.max(np.abs(actual[valid]-expected[valid]))) if valid.any() else 0.
        assert difference<=1e-5, f'{group}: raw month changed by {difference} dB'
        nobs=src.read(src.descriptions.index('n_obs')+1) if 'n_obs' in src.descriptions else None
        full_inside=geometry_mask([geometry],out_shape=(src.height,src.width),transform=src.transform,invert=True)
        outside_valid=int((np.isfinite(values).all(axis=0)&~full_inside).sum())
        assert outside_valid>0, f'{group}: no real outside-tile support'
        full_transform=src.transform
        full_shape=[src.height,src.width]
        del expected,actual,valid,full_inside
    filtered=[]
    timings=dict(raw_read_compare_s=time.monotonic()-started)
    for name,db in zip(['VV','VH'],values):
        begin=time.monotonic()
        linear=np.power(10.,db/10.).astype('float32')
        result=despeckle_2d(linear,method='tv_bregman',tv_kwargs={'reg_param':5.})
        assert np.array_equal(np.isfinite(result),np.isfinite(db))
        filtered.append((10*np.log10(result)).astype('float32'))
        timings[name+'_tv_s']=time.monotonic()-begin
        del linear,result
    begin=time.monotonic()
    textures,names=compute_glcm_texture_bands(filtered[0],filtered[1],TEXTURE)
    assert names==['VV_glcm_CONTR']
    timings['contrast_s']=time.monotonic()-begin
    arrays=filtered+textures
    joint=np.isfinite(values).all(axis=0)
    for a in arrays:
        a[~joint]=np.nan
    profile.update(driver='GTiff',count=3,dtype='float32',nodata=np.nan,compress='deflate',predictor=3,
                   tiled=True,blockxsize=512,blockysize=512,BIGTIFF='IF_SAFER')
    with rasterio.open(support,'w',**profile) as dst:
        for i,a in enumerate(arrays,1):dst.write(a,i)
        dst.descriptions=NAMES
        dst.update_tags(processing_order='monthly_nanmedian -> TV -> VV_contrast; no MGRS clip',source=str(source))
    ref_profile.update(driver='GTiff',count=3,dtype='float32',nodata=np.nan,compress='deflate',predictor=3,
                       tiled=True,blockxsize=512,blockysize=512,BIGTIFF='IF_SAFER')
    temporary=target.with_suffix('.stage.tif')
    with rasterio.open(temporary,'w',**ref_profile) as dst:
        for i,a in enumerate(arrays,1):
            clipped=a[y:y+h,x:x+w].copy()
            clipped[~inside]=np.nan
            dst.write(clipped,i)
        dst.descriptions=NAMES
        dst.update_tags(month='2026-01',platform='Sentinel-1A',direction='DESCENDING',
            product_group=group,processing_order='power_nanmedian -> TV -> VV_contrast -> MGRS_clip',
            tv_reg_param='5',texture=json.dumps(TEXTURE,sort_keys=True),source=str(source),static='not_requested')
    raster_copy(temporary,target,driver='COG',COMPRESS='DEFLATE',PREDICTOR='FLOATING_POINT',BLOCKSIZE=512,OVERVIEWS='NONE')
    with rasterio.open(target) as dst:
        assert dst.descriptions==NAMES and dst.transform==ref_profile['transform']
        for i,a in enumerate(arrays,1):
            expected=a[y:y+h,x:x+w].copy();expected[~inside]=np.nan
            np.testing.assert_array_equal(dst.read(i),expected)
    temporary.unlink()  # Task-owned staging copy, after full destination readback.
    if nobs is not None:
        support_profile=ref_profile.copy();support_profile.update(count=1,dtype='uint8',nodata=0,predictor=1)
        count=nobs[y:y+h,x:x+w].copy();count[~inside]=0
        with rasterio.open(output/(group+'_n_obs.tif'),'w',**support_profile) as dst:
            dst.write(count.astype('uint8'),1);dst.set_band_description(1,'n_obs_unfiltered')
    delta=filtered[0]-values[0]
    delta=delta[np.isfinite(delta)]
    record=dict(group=group,source=str(source),raw_baseline=str(baseline),cog=str(target),support=str(support),
        support_shape=full_shape,support_transform=list(full_transform)[:6],target_shape=[h,w],
        raw_max_abs_difference_db=difference,outside_tile_valid_pixels=outside_valid,
        tv_VV_abs_change_median_db=float(np.median(np.abs(delta))),
        elapsed_seconds=time.monotonic()-started,timings=timings,write_readback_exact=True)
    del arrays,filtered,textures,values,joint,delta,nobs
    gc.collect()
    return record


def write(path,value):
    value['utc']=datetime.now(timezone.utc).isoformat()
    tmp=path.with_suffix('.writing');tmp.write_text(json.dumps(value,indent=2)+'\n');tmp.replace(path)


if __name__=='__main__':
    main()
