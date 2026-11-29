"""Compare display-only stretches on the same accepted coastal raster."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from rasterio.windows import Window
from peru_tv_contrast import OUT

OLD=[[-20.2904338837,-5.338262558],[-29.3176174164,-12.120349884],[0,.2800000012]]


def main():
    root=OUT/'canonical_v2/pilot_coast_32717_TK142/review'
    with rasterio.open(root/'coast.vrt') as src:
        scale=1800/max(src.height,src.width)
        data=src.read(out_shape=(3,round(src.height*scale),round(src.width*scale)))
        window=Window(round(src.width*.75)-256,round(src.height*.5)-256,512,512)
        detail=src.read(window=window)
        bounds=list(src.window_bounds(window));epsg=src.crs.to_epsg()
    valid=np.isfinite(data).all(axis=0)
    quantiles=[np.percentile(b[valid],[.5,2,50,95,99,99.5,99.9]).tolist() for b in data]
    upper=[q[5] for q in quantiles]
    recipe=dict(vv_range=[OLD[0][0],upper[0]],vh_range=[OLD[1][0],upper[1]],
                vv_vh_exponent=2.6,contrast_range=[0,upper[2]],contrast_log_scale=.05,
                contrast_exponent=1.6,contrast_gain=.65,saturation=.70)
    metrics=[]
    for name,b,old,hi in zip(['VV_TV_dB','VH_TV_dB','VV_contrast'],data,OLD,upper):
        a=b[valid];metrics.append(dict(band=name,old_upper_clip_fraction=float((a>=old[1]).mean()),
                                      new_upper_clip_fraction=float((a>=hi).mean())))
    for comparison in [True,False]:
        fig,axes=plt.subplots(2,2 if comparison else 1,figsize=(13,9) if comparison else (9,11),squeeze=False)
        for row,(a,label) in enumerate([(data,'Coastal mosaic'),(detail,'Same land window | 512 x 512 native 30 m pixels')]):
            for col in range(axes.shape[1]):
                old=comparison and col==0
                color=render(a,recipe,old)
                ax=axes[row,col];ax.set_facecolor('#eeeeee')
                ax.imshow(np.dstack([color,np.isfinite(a).all(axis=0)]),interpolation='nearest')
                ax.set_title(('Original Ecuador stretch' if old else 'Revised Peru pilot stretch')+'\n'+label,fontsize=10)
                ax.set_xticks([]);ax.set_yticks([])
        fig.suptitle('Peru | January 2026 | VV TV / VH TV / VV contrast',fontsize=14)
        fig.text(.5,.025,'Identical scientific pixels; display only. One fixed stretch across both tiles. Grey = missing data.\n'
                 'Revised: wider highlights, compressed texture highlights, reduced saturation; no local histogram equalization.',
                 ha='center',fontsize=9)
        fig.tight_layout(rect=[0,.06,1,.96])
        fig.subplots_adjust(hspace=.22)
        name='Peru_coast_stretch_comparison.png' if comparison else 'Peru_coast_TVContrast_revised.png'
        fig.savefig(root/name,dpi=150);plt.close(fig)
    report=dict(source=str(root/'coast.vrt'),recipe=recipe,old_ranges=OLD,old_exponent=3,
                statistics_scope='nearest sampled overview with longest side 1800; joint-valid pixels; not full pixel census',
                sample_pixels=int(valid.sum()),percentiles=[.5,2,50,95,99,99.5,99.9],quantiles=quantiles,
                clipping=metrics,detail_bounds=bounds,epsg=epsg,
                scientific_data_changed=False,country_renderer_changed=False)
    (root/'revised_stretch.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))


def render(data,recipe,old):
    if old:
        return np.stack([np.nan_to_num(np.clip((b-lo)/(hi-lo),0,1))**3 for b,(lo,hi) in zip(data,OLD)],axis=-1)
    channels=[]
    for b,(lo,hi) in zip(data[:2],[recipe['vv_range'],recipe['vh_range']]):
        channels.append(np.clip((b-lo)/(hi-lo),0,1)**recipe['vv_vh_exponent'])
    texture=np.log1p(np.clip(data[2],0,recipe['contrast_range'][1])/recipe['contrast_log_scale'])
    texture/=np.log1p(recipe['contrast_range'][1]/recipe['contrast_log_scale'])
    channels.append(texture**recipe['contrast_exponent']*recipe['contrast_gain'])
    rgb=np.nan_to_num(np.stack(channels,axis=-1))
    luminance=rgb @ np.array([.2126,.7152,.0722])
    return np.clip(luminance[...,None]+recipe['saturation']*(rgb-luminance[...,None]),0,1)


if __name__=='__main__':main()
