from pathlib import Path
import sys
import numpy as np
import zarr
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from q1_native_block_pilot import read_block


def test_shifted_native_grids_first_valid_and_missing_role(tmp_path):
    for name,values in [('a',[[1,np.nan],[0,4]]),('b',[[20,30],[50,60]])]:
        g=zarr.open_group(str(tmp_path/'burst_zarr'/name),mode='w',zarr_format=2)
        g.create_array('vv',data=np.array([values],dtype='float32'),chunks=(1,2,2))
    target=dict(crs='EPSG:32717',shape=[2,3],transform=[30,0,600000,0,-30,9900000])
    native=dict(crs=target['crs'],height=2,width=2,transform=target['transform'])
    jobs=[dict(partition='a',grid=native,entries=[(0,0,{'vv':{}})]),
          dict(partition='b',grid={**native,'transform':[30,0,600030,0,-30,9900000]},entries=[(0,0,{'vv':{}})])]
    values,receipt=read_block(tmp_path,jobs,target,(0,0),1)
    np.testing.assert_array_equal(values['vv'].reshape(2,3),[[1,20,30],[np.nan,4,60]])
    assert np.isnan(values['vh']).all()
    assert receipt['source_slices']==2 and receipt['shape']==[2,3]
