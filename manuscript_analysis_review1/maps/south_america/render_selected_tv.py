"""Month-priority Figure 5 overview from accepted native TV/contrast tiles."""
from collections import defaultdict
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import geopandas as gpd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from rasterio.features import geometry_mask

LIMITS=[[-22.96257972717285,-4.803164482116699],
        [-32.474056243896484,-11.75256061553955],[0.,0.4725119471549988]]


def main():
    from osgeo import gdal
    from peru_tv_contrast import ROOT, NAMES
    from run_selected_tv import STATE, OUT, BASE

    gdal.UseExceptions();gdal.SetCacheMax(512*1024**2)
    gdal.SetConfigOption('GDAL_MAX_DATASET_POOL_SIZE','128')
    acceptance=json.loads((STATE/'acceptance.json').read_text());assert acceptance['native_tiles_complete']
    contract=json.loads((STATE/'contract.json').read_text())
    folder=OUT/'map';folder.mkdir(exist_ok=True)
    vrt=folder/'vrt';vrt.mkdir(exist_ok=True);groups=defaultdict(list)
    for tile in sorted(contract['tiles']):
        receipt=json.loads((ROOT/'q1_coverage_20261119/receipts'/(tile+'.json')).read_text())
        assert json.loads((STATE/'tiles'/(tile+'.json')).read_text())['passed']
        for month in ['2026-01','2026-02','2026-03']:
            if not any(s['month']==month for s in receipt['sources']):continue
            view=vrt/(tile+'_'+month+'.vrt')
            month_view(OUT/'tiles'/(tile+'.tif'),BASE/'tiles'/(tile+'.tif'),receipt['sources'],month,view)
            groups[(month,receipt['epsg'])].append(str(view))
    global_sources=[]
    for (month,epsg),paths in sorted(groups.items()):
        mosaic=vrt/f'{month}_{epsg}.vrt';priority(paths,mosaic)
        projected=vrt/f'{month}_{epsg}_6933.vrt'
        ds=gdal.Warp(str(projected),str(mosaic),format='VRT',dstSRS='EPSG:6933',xRes=30,yRes=30,
            targetAlignedPixels=True,resampleAlg='near',srcNodata=float('nan'),dstNodata=float('nan'),warpMemoryLimit=512)
        ds=None;global_sources.append(str(projected))
    native=folder/'SouthAmerica_2026Q1_TVContrast_30m.vrt';priority(global_sources,native)
    boundary=ROOT/'planning/south_america.geojson'
    overview=folder/'SouthAmerica_2026Q1_TVContrast_300m.tif'
    ds=gdal.Warp(str(overview),str(native),format='GTiff',dstSRS='EPSG:6933',xRes=300,yRes=300,
        targetAlignedPixels=True,resampleAlg='average',srcNodata=float('nan'),dstNodata=float('nan'),
        cutlineDSName=str(boundary),cropToCutline=True,warpMemoryLimit=512,
        creationOptions=['TILED=YES','COMPRESS=DEFLATE','BIGTIFF=IF_SAFER'])
    for band,name in enumerate(NAMES,1):ds.GetRasterBand(band).SetDescription(name)
    ds=None
    finish(overview,native)


def finish(overview,native):
    from peru_tv_contrast import ROOT, write
    from run_selected_tv import STATE

    folder=overview.parent;boundary=ROOT/'planning/south_america.geojson'
    acceptance=json.loads((STATE/'acceptance.json').read_text())
    write(STATE/'map_progress.json',dict(stage='coverage_and_plot',fraction=1))
    image=folder/'SouthAmerica_2026Q1_TVContrast.png'
    rendered=render_overview(overview,boundary,image)
    write(folder/'acceptance.json',dict(passed=True,overview=str(overview),image=str(image),native_vrt=str(native),**rendered))
    acceptance['map_complete']=True;acceptance['visual_inspection_pending']=True;write(STATE/'acceptance.json',acceptance)
    progress=json.loads((STATE/'progress.json').read_text());progress['stage']='map_written_visual_review_pending'
    write(STATE/'progress.json',progress)
    write(STATE/'map_progress.json',dict(stage='visual_review_pending',fraction=1))


def render_overview(overview,boundary,image):
    land=gpd.read_file(boundary).to_crs(6933);counts=dict(land=0,vv_vh=0,texture=0)
    with rasterio.open(overview) as src:
        land_mask=geometry_mask(land.geometry,out_shape=src.shape,transform=src.transform,invert=True)
        for _,window in src.block_windows(1):
            data=src.read(window=window)
            inside=land_mask[window.toslices()]
            counts['land']+=int(inside.sum());counts['vv_vh']+=int((inside&np.isfinite(data[:2]).all(axis=0)).sum())
            counts['texture']+=int((inside&np.isfinite(data).all(axis=0)).sum())
        scale=min(1,3600/max(src.shape));shape=(round(src.height*scale),round(src.width*scale))
        data=src.read(out_shape=(3,*shape));bounds=src.bounds
    rgb=np.stack([np.nan_to_num(np.clip((band-lo)/(hi-lo),0,1))**3 for band,(lo,hi) in zip(data,LIMITS)],axis=-1)
    alpha=np.isfinite(data).all(axis=0)
    fig,ax=plt.subplots(figsize=(11,14));land.plot(ax=ax,color='#dadada',edgecolor='#555555',linewidth=.3,zorder=-1)
    extent=[bounds.left,bounds.right,bounds.bottom,bounds.top]
    ax.imshow(np.dstack([rgb,alpha]),extent=extent,interpolation='nearest')
    ax.set_xlim(extent[:2]);ax.set_ylim(extent[2:]);ax.set_aspect('equal');ax.set_axis_off()
    ax.set_title('South America | 2026 Q1 month-priority mosaic\nNative 30 m TV + VV contrast; 300 m overview',fontsize=13)
    fig.text(.5,.025,'R: VV-TV   G: VH-TV   B: VV contrast | Fixed C4-B stretch, exponent 3\n'
        'January first; February/March fill missing. Grey = missing support. No interpolation.',ha='center',fontsize=9)
    fig.savefig(image,dpi=180,bbox_inches='tight');plt.close(fig)
    return dict(counts_300m_land_centers=counts,stretch_limits=LIMITS,direct_exponent=3,interpolation=False,
        scope='Month priority before spatial aggregation; 300 m land-center counts, not exact 30 m area. PNG still requires visual inspection.',
        clipping_sample=dict(sample_pixels=int(alpha.sum()),fraction_at_or_above_upper=[float((a[alpha]>=hi).mean()) for a,(_,hi) in zip(data,LIMITS)]))


def priority(paths,path):
    from osgeo import gdal

    ds=gdal.BuildVRT(str(path),list(reversed(paths)),options=gdal.BuildVRTOptions(
        resolution='user',xRes=30,yRes=30,srcNodata='nan',VRTNodata='nan'));ds=None
    # Explicit source nodata otherwise takes precedence over the source-ID month mask.
    tree=ET.parse(path)
    for node in tree.getroot().findall('./VRTRasterBand/ComplexSource'):
        nodata=node.find('NODATA')
        if nodata is not None:node.remove(nodata)
        mask=node.find('UseMaskBand')
        if mask is None:mask=ET.SubElement(node,'UseMaskBand')
        mask.text='true'
    tree.write(path,encoding='utf-8',xml_declaration=True)


def month_view(product,source_ids,sources,month,output):
    from osgeo import gdal

    ds=gdal.Translate(str(output),str(product),format='VRT');width,height=ds.RasterXSize,ds.RasterYSize;ds=None
    tree=ET.parse(output);root=tree.getroot()
    mask=ET.SubElement(root,'MaskBand');band=ET.SubElement(mask,'VRTRasterBand',dataType='Byte')
    node=ET.SubElement(band,'ComplexSource')
    ET.SubElement(node,'SourceFilename',relativeToVRT='0').text=str(source_ids)
    ET.SubElement(node,'SourceBand').text='3'
    for name in ['SrcRect','DstRect']:ET.SubElement(node,name,xOff='0',yOff='0',xSize=str(width),ySize=str(height))
    ET.SubElement(node,'NODATA').text='nan'
    ET.SubElement(node,'LUT').text=','.join(f'{i}:{255 if s["month"]==month else 0}' for i,s in enumerate(sources,1))
    tree.write(output,encoding='utf-8',xml_declaration=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--overview',type=Path,help='Existing 300 m numerical overview for offline display replay')
    parser.add_argument('--boundary',type=Path,help='Frozen South America boundary')
    parser.add_argument('--out',type=Path,help='Output PNG; a JSON rendering receipt is written beside it')
    args=parser.parse_args()
    if args.overview is None:
        if args.boundary is not None or args.out is not None:
            parser.error('--boundary and --out require --overview')
        main()
    else:
        if args.boundary is None or args.out is None:
            parser.error('--overview requires --boundary and --out')
        args.out.parent.mkdir(parents=True,exist_ok=True)
        rendered=render_overview(args.overview,args.boundary,args.out)
        receipt=dict(route='existing_numerical_overview',overview=str(args.overview),
                     boundary=str(args.boundary),image=str(args.out),**rendered)
        args.out.with_suffix('.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
        print(args.out)
