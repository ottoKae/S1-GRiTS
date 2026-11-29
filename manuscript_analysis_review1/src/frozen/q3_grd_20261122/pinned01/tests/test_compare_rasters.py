import numpy as np
import pytest
from rasterio.transform import Affine
from test_verify import scene, write_raster
from s1_grits_grd.verify import compare_rasters


def test_full_raster_comparison_accepts_nodata_encoding_but_rejects_changed_values(scene, tmp_path):
    manifest, values, actual, _ = scene
    asset = manifest["assets"][0]
    reference = tmp_path / "sentinel.tif"
    truth = np.nan_to_num(values, nan=-9999)
    write_raster(reference, truth, Affine(*asset["transform"]), -9999)
    assert compare_rasters(actual, reference, asset)["all_pixels_compared"]
    truth[1, 0, 0] += 0.01
    write_raster(reference, truth, Affine(*asset["transform"]), -9999)
    with pytest.raises(ValueError, match="difference"):
        compare_rasters(actual, reference, asset)
