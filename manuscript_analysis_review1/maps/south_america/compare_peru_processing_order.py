"""Real native-raster comparison: raw, TV before MGRS clip, TV after clip."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gc
import json
from pathlib import Path
import subprocess
import sys
import time
import cv2
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from osgeo import gdal
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import Window,from_bounds
from scipy.ndimage import distance_transform_edt
from shapely import wkt
from shapely.ops import transform as transform_geometry
from pyproj import Transformer
from s1grits.asf_array_processing import despeckle_2d,compute_glcm_texture_bands
from s1grits.asf_output_writing import _get_mgrs_tile_geometry_wkt
from peru_tv_contrast import STATE,OUT,TEXTURE
from preview_peru_stretch import render

CASES={'coast':'pilot_coast_32717_TK142','andes':'pilot_andes_32718_TK98','amazon':'pilot_amazon_32718_TK171'}
DEST=OUT/'processing_order_review_20261119'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--case',choices=list(CASES));parser.add_argument('--redraw',action='store_true');args=parser.parse_args()
    DEST.mkdir(exist_ok=True)
    if args.redraw:
        for label in CASES:redraw(label)
        return
    if args.case:
        compare(args.case)
        return
    def run(label):
        with (DEST/(label+'.log')).open('w') as log:
            subprocess.run([sys.executable,__file__,'--case',label],stdout=log,stderr=subprocess.STDOUT,check=True)
    with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(run,CASES))
    reports=[json.loads((DEST/label/'acceptance.json').read_text()) for label in CASES]
    (DEST/'acceptance.json').write_text(json.dumps(dict(passed=True,utc=utc(),cases=reports,
        scope='Three representative same-track two-tile pairs; cached native monthly arrays, no network-streaming benchmark'),indent=2)+'\n')


def compare(label):
    cv2.setNumThreads(1);gdal.UseExceptions();gdal.SetCacheMax(256*1024*1024)
    folder=DEST/label;folder.mkdir(exist_ok=True);started=time.monotonic()
    job=json.loads((STATE/'canonical_v2/jobs'/(CASES[label]+'.json')).read_text())
    recipe=json.loads((STATE/'national_display.json').read_text())['display_recipe']
    products={k:[] for k in ['A','B','C']};statistics=[];sources=[];support=[]
    for source in sorted(job['sources'],key=lambda a:a['tile']):
        tile=source['tile']
        with rasterio.open(source['baseline']) as base:
            a=base.read([base.descriptions.index(n)+1 for n in ['VV_dB','VH_dB']])
            profile=base.profile.copy();bounds=base.bounds
            geom=transform_geometry(Transformer.from_crs(4326,base.crs,always_xy=True).transform,wkt.loads(_get_mgrs_tile_geometry_wkt(tile)))
            inside=geometry_mask([geom],out_shape=base.shape,transform=base.transform,invert=True)
        joint=np.isfinite(a).all(axis=0);a[:,~joint]=np.nan
        with rasterio.open(source['raw']) as raw:
            window=from_bounds(*bounds,transform=raw.transform).round_offsets().round_lengths()
            control=raw.read([1,2],window=window);control[:,~joint]=np.nan
            np.testing.assert_allclose(control,a,rtol=0,atol=1e-5,equal_nan=True)
            full=raw.read([1,2]);full[:,~np.isfinite(full).all(axis=0)]=np.nan
        bfull=process(full);del full
        y,x=int(window.row_off),int(window.col_off);h,w=a.shape[1:]
        b=bfull[:,y:y+h,x:x+w].copy();del bfull
        c=process(a)
        for route,data in [('B',b),('C',c)]:
            assert np.isfinite(data[:2, joint]).all(),(tile,route,'TV support changed')
        b_valid=joint&np.isfinite(b).all(axis=0);c_valid=joint&np.isfinite(c).all(axis=0)
        common=b_valid&c_valid
        support.append(dict(tile=tile,raw_joint_pixels=int(joint.sum()),B_texture_missing=int((joint&~b_valid).sum()),
                            C_texture_missing=int((joint&~c_valid).sum()),common_pixels=int(common.sum())))
        gap=np.stack([joint&~b_valid,joint&~c_valid]).astype('float32')
        gap[:,~joint]=np.nan;save(folder/(tile+'_texture_support_loss.tif'),gap,profile)
        for route,data in [('A',a),('B',b),('C',c)]:
            data[:,~common]=np.nan
            assert np.array_equal(np.isfinite(data).all(axis=0),common)
            path=folder/(tile+'_'+route+'.tif');save(path,data,profile)
            products[route].append(str(path))
        # Padding includes a polygon boundary coincident with the raster edge.
        distance=distance_transform_edt(np.pad(inside,1))[1:-1,1:-1]*30
        for lower,upper in [(0,90),(90,300),(300,1500),(1500,float('inf'))]:
            mask=common&(distance>lower)&(distance<=upper)
            for band,name in enumerate(['VV_dB','VH_dB','contrast']):
                diff=c[band,mask]-b[band,mask]
                if diff.size:statistics.append(dict(tile=tile,zone_m=[lower,upper if np.isfinite(upper) else None],band=name,
                    count=int(diff.size),mean_signed=float(diff.mean()),mean_abs=float(np.abs(diff).mean()),
                    p99_abs=float(np.percentile(np.abs(diff),99)),max_abs=float(np.abs(diff).max())))
        sources.append(dict(tile=tile,baseline=source['baseline'],unclipped=source['raw'],joint_pixels=int(joint.sum()),raw_core_matches=True))
        del a,b,c,control,distance,joint;gc.collect()
    mosaics={}
    for route,paths in products.items():
        p=folder/(route+'.vrt');ds=gdal.BuildVRT(str(p),list(reversed(paths)),options=gdal.BuildVRTOptions(srcNodata='nan',VRTNodata='nan'));ds=None;mosaics[route]=p
    with rasterio.open(mosaics['A']) as src:
        factor=1000/max(src.shape);shape=(round(src.height*factor),round(src.width*factor));tf=src.transform
        aa=src.read(out_shape=(2,*shape));outline=np.zeros(shape,dtype='uint8')
        for i,p in enumerate(products['A'],1):
            with rasterio.open(p) as tile:
                from rasterio.warp import reproject,Resampling
                temp=np.full(shape,np.nan,'float32')
                reproject(rasterio.band(tile,1),temp,src_transform=tile.transform,src_crs=tile.crs,
                    dst_transform=tf*rasterio.Affine.scale(src.width/shape[1],src.height/shape[0]),dst_crs=src.crs,
                    src_nodata=np.nan,dst_nodata=np.nan,resampling=Resampling.nearest)
                outline[(outline==0)&np.isfinite(temp)]=i
        transitions=np.zeros(shape,bool)
        transitions[:,1:]|=(outline[:,1:]!=outline[:,:-1])&(outline[:,1:]>0)&(outline[:,:-1]>0)
        transitions[1:,:]|=(outline[1:,:]!=outline[:-1,:])&(outline[1:,:]>0)&(outline[:-1,:]>0)
        yy,xx=np.nonzero(transitions);assert len(yy)>0
        k=len(yy)//2;cy=round((yy[k]+.5)*src.height/shape[0]);cx=round((xx[k]+.5)*src.width/shape[1])
        detail=Window(max(0,min(src.width-512,cx-256)),max(0,min(src.height-512,cy-256)),512,512)
        detail_bounds=list(src.window_bounds(detail))
        overview={'A':aa};details={'A':src.read(window=detail)}
        for route in ['B','C']:
            with rasterio.open(mosaics[route]) as other:
                overview[route]=other.read(out_shape=(3,*shape));details[route]=other.read(window=detail)
    titles=['A | Raw monthly','B | TV + contrast BEFORE tile clip','C | TV + contrast AFTER tile clip']
    for mode in ['products','same_bands']:
        fig,axes=plt.subplots(2,3,figsize=(17,10))
        for row,collection in enumerate([overview,details]):
            for col,route in enumerate(['A','B','C']):
                data=collection[route]
                color=raw_rgb(data,recipe) if mode=='same_bands' or route=='A' else render(data,recipe,False)
                ax=axes[row,col];ax.set_facecolor('#dddddd');ax.imshow(np.dstack([color,np.isfinite(data).all(axis=0)]),interpolation='nearest')
                if row==0 and transitions.any():ax.contour(transitions.astype(float),levels=[.5],colors=['cyan'],linewidths=.35)
                ax.set_title(titles[col]+('\nPair overview' if row==0 else '\nSame 512 x 512 native-30m owner-transition window'),fontsize=10);ax.set_xticks([]);ax.set_yticks([])
        caption=('All columns: R=VV, G=VH, B=VV. Identical fixed display. Texture is excluded from this control view.' if mode=='same_bands' else
            'A: R=VV, G=VH, B=VV (no texture). B/C: R=VV-TV, G=VH-TV, B=VV contrast; identical stretch for B/C.\nA has a different blue-channel meaning: do not interpret its colour difference as a TV effect.')
        fig.suptitle(f'Peru {label} | January 2026 | DESC track {job["track"]}\nCommon valid support; fixed tile priority; cyan = sampled source-owner transition',fontsize=13)
        fig.text(.5,.015,caption,ha='center',fontsize=9);fig.tight_layout(rect=[0,.065,1,.93]);fig.savefig(folder/(label+'_'+mode+'.png'),dpi=140);plt.close(fig)
    diff=details['C']-details['B'];fig,axes=plt.subplots(1,3,figsize=(14,4.5))
    for i,(name,limit) in enumerate([('VV dB',.05),('VH dB',.05),('contrast',.3)]):
        im=axes[i].imshow(diff[i],vmin=-limit,vmax=limit,cmap='RdBu_r',interpolation='nearest');axes[i].set_title('C - B | '+name);axes[i].set_xticks([]);axes[i].set_yticks([]);fig.colorbar(im,ax=axes[i],shrink=.8)
    fig.suptitle(label+' | identical transition window | values beyond colour limits saturate')
    fig.tight_layout();fig.savefig(folder/(label+'_edge_difference.png'),dpi=140);plt.close(fig)
    overlap=overlap_metrics(products)
    report=dict(passed=True,utc=utc(),case=label,track=job['track'],sources=sources,elapsed_seconds=time.monotonic()-started,
        processing=dict(A='native clipped raw monthly VV/VH',B='each tile native unclipped monthly -> TV -> contrast -> clip',C='each tile clipped raw monthly -> TV -> contrast'),
        no_live_download=True,not_shared_domain_reference=True,texture=TEXTURE,tv_reg_param=5,display=recipe,
        detail_bounds=detail_bounds,edge_statistics_C_minus_B=statistics,overlap_statistics=overlap,support=support,
        caveat='Three representative pairs, not full Peru reproduction; before-clip processing replays cached monthly inputs, not a network streaming benchmark')
    (folder/'acceptance.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(case=label,passed=True,seconds=report['elapsed_seconds'])),flush=True)


def redraw(label):
    """Lay out existing numerical results without recomputing any scientific arrays."""
    from matplotlib.patches import Rectangle
    folder=DEST/label;report=json.loads((folder/'acceptance.json').read_text());recipe=report['display']
    overview={};details={}
    for route in ['A','B','C']:
        with rasterio.open(folder/(route+'.vrt')) as src:
            scale=1000/max(src.shape);shape=(round(src.height*scale),round(src.width*scale))
            overview[route]=src.read(out_shape=(src.count,*shape))
            window=from_bounds(*report['detail_bounds'],transform=src.transform).round_offsets().round_lengths()
            details[route]=src.read(window=window)
            rectangle=[window.col_off*shape[1]/src.width,window.row_off*shape[0]/src.height,
                       window.width*shape[1]/src.width,window.height*shape[0]/src.height]
    ratio=shape[0]/shape[1]
    titles=['A | Raw monthly','B | TV + contrast BEFORE clip','C | TV + contrast AFTER clip']
    for mode in ['products','same_bands']:
        fig,axes=plt.subplots(2,3,figsize=(17,5.2*(ratio+1)+1.7),gridspec_kw={'height_ratios':[ratio,1]})
        for row,collection in enumerate([overview,details]):
            for col,route in enumerate(['A','B','C']):
                data=collection[route];rgb=raw_rgb(data,recipe) if mode=='same_bands' or route=='A' else render(data,recipe,False)
                ax=axes[row,col];ax.set_facecolor('#dddddd');ax.imshow(np.dstack([rgb,np.isfinite(data).all(axis=0)]),interpolation='nearest')
                ax.set_title(titles[col]+('\nOverview; cyan box = detail below' if row==0 else '\n512 x 512 native 30 m pixels'),fontsize=11,pad=9)
                ax.set_xticks([]);ax.set_yticks([])
                if row==0:ax.add_patch(Rectangle(rectangle[:2],rectangle[2],rectangle[3],fill=False,edgecolor='cyan',linewidth=.9))
        caption=('All three columns use R=VV, G=VH, B=VV with identical fixed scaling.' if mode=='same_bands' else
            'A: R=VV, G=VH, B=VV (no texture). B/C: R=VV-TV, G=VH-TV, B=VV contrast.\nA uses a different blue channel; use the same-bands figure to compare smoothing alone.')
        fig.suptitle(f'Peru {label} | January 2026 | DESC track {report["track"]}\nSame inputs and source priority; common valid support; fixed display parameters',fontsize=14,y=.99)
        fig.text(.5,.015,caption,ha='center',fontsize=10)
        fig.tight_layout(rect=[0,.075,1,.93],h_pad=3,w_pad=1.2)
        fig.savefig(folder/(label+'_'+mode+'.png'),dpi=140);plt.close(fig)


def process(data):
    result=np.empty((3,*data.shape[1:]),dtype='float32')
    for i in range(2):
        linear=np.power(10.,data[i]/10.).astype('float32')
        filtered=despeckle_2d(linear,method='tv_bregman',tv_kwargs={'reg_param':5.});del linear
        np.log10(filtered,out=filtered);filtered*=10;result[i]=filtered;del filtered
    h,w=data.shape[1:]
    for y in range(0,h,1024):
        for x in range(0,w,1024):
            y0=max(0,y-8);x0=max(0,x-8);y1=min(h,y+1032);x1=min(w,x+1032)
            vv=result[0,y0:y1,x0:x1];texture,_=compute_glcm_texture_bands(vv,vv,TEXTURE)
            bh=min(1024,h-y);bw=min(1024,w-x)
            result[2,y:y+bh,x:x+bw]=texture[0][y-y0:y-y0+bh,x-x0:x-x0+bw]
    return result


def save(path,data,profile):
    profile=profile.copy();profile.update(driver='GTiff',count=data.shape[0],dtype='float32',nodata=np.nan,
        tiled=True,blockxsize=512,blockysize=512,compress='deflate',predictor=3,BIGTIFF='IF_SAFER')
    with rasterio.open(path,'w',**profile) as dst:
        dst.write(data);dst.descriptions=('VV_dB','VH_dB') if data.shape[0]==2 else ('VV_TV_dB','VH_TV_dB','VV_contrast')
        if path.name.endswith('_texture_support_loss.tif'):
            dst.descriptions=('B_texture_missing_with_raw_support','C_texture_missing_with_raw_support')
    with rasterio.open(path) as src:
        for _,window in src.block_windows(1):
            y,x=int(window.row_off),int(window.col_off);h,w=int(window.height),int(window.width)
            np.testing.assert_array_equal(src.read(window=window),data[:,y:y+h,x:x+w])


def raw_rgb(data,recipe):
    vv=np.clip((data[0]-recipe['vv_range'][0])/np.diff(recipe['vv_range'])[0],0,1)**recipe['vv_vh_exponent']
    vh=np.clip((data[1]-recipe['vh_range'][0])/np.diff(recipe['vh_range'])[0],0,1)**recipe['vv_vh_exponent']
    return np.nan_to_num(np.stack([vv,vh,vv],axis=-1))


def overlap_metrics(products):
    rows=[]
    for route,paths in products.items():
        with rasterio.open(paths[0]) as a,rasterio.open(paths[1]) as b:
            bounds=[max(a.bounds.left,b.bounds.left),max(a.bounds.bottom,b.bounds.bottom),min(a.bounds.right,b.bounds.right),min(a.bounds.top,b.bounds.top)]
            av=a.read(window=from_bounds(*bounds,transform=a.transform).round_offsets().round_lengths())
            bv=b.read(window=from_bounds(*bounds,transform=b.transform).round_offsets().round_lengths())
            mask=np.isfinite(av).all(axis=0)&np.isfinite(bv).all(axis=0)
            for i in range(a.count):
                diff=np.abs(av[i,mask]-bv[i,mask]);assert diff.size>0
                rows.append(dict(route=route,band=i+1,pixels=int(diff.size),mean_abs=float(diff.mean()),p99_abs=float(np.percentile(diff,99)),max_abs=float(diff.max())))
    return rows


def utc():return datetime.now(timezone.utc).isoformat()


if __name__=='__main__':main()
