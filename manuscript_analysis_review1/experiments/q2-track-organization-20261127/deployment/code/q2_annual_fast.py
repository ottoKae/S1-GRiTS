"""Vectorized linear quantiles for the fixed twelve-month annual comparison."""
import numpy as np


def month_quantiles(values, probabilities):
    ordered=np.sort(values,axis=1)
    count=np.isfinite(ordered).sum(axis=1)
    output=[]
    for q in probabilities:
        position=np.maximum(count-1,0)*q
        low=np.floor(position).astype(int)
        high=np.ceil(position).astype(int)
        a=np.take_along_axis(ordered,low[:,None,:],axis=1)[:,0,:]
        b=np.take_along_axis(ordered,high[:,None,:],axis=1)[:,0,:]
        weight=position-low
        result=np.where(weight<.5,a+(b-a)*weight,b-(b-a)*(1-weight))
        output.append(np.where(count>0,result,np.nan))
    return output


def annual_arrays(g,b):
    g=np.asarray(g,dtype=float).reshape(9,12,-1)
    b=np.asarray(b,dtype=float).reshape(9,12,-1)
    common=np.isfinite(g)&np.isfinite(b)
    previous=np.zeros_like(common)
    previous[1:]=common[1:]&common[:-1]
    n=common.sum(axis=1)
    nd=previous.sum(axis=1)
    quarters=common.reshape(9,4,3,-1).any(axis=2).sum(axis=1)
    qd=previous.reshape(9,4,3,-1).any(axis=2).sum(axis=1)
    lr=(n>=9)&(quarters==4)
    dd=(nd>=9)&(qd==4)
    result=dict(n_common=n.astype('uint8'),n_D_common=nd.astype('uint8'),
        quarters_common=quarters.astype('uint8'),quarters_D_common=qd.astype('uint8'),eligible_LR=lr,eligible_D=dd)
    for name,array in [('G',g),('B',b)]:
        lo,mid,hi=month_quantiles(np.where(common,array,np.nan),[.1,.5,.9])
        result['R_'+name]=np.where(lr,hi-lo,np.nan)
        result['L_'+name]=np.where(lr,mid,np.nan)
        differences=np.full_like(array,np.nan)
        differences[1:]=array[1:]-array[:-1]
        median,=month_quantiles(np.where(previous,differences,np.nan),[.5])
        result['D_'+name]=np.where(dd,median,np.nan)
    result['delta_R']=result['R_G']-result['R_B']
    result['delta_D']=result['D_G']-result['D_B']
    return result
