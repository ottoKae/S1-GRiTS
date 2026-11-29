from copy import deepcopy

import numpy as np
import pytest

from s1_grits_grd.catalog import build_manifest, blocks, manifest_hash, pixel_grid, validate_manifest


def catalogue():
    identifier = "S1C_IW_TEST"
    image = {
        "type": "Image", "id": "COPERNICUS/S1_GRD/" + identifier,
        "properties": {
            "system:index": identifier, "system:time_start": 1767225600000,
            "instrumentMode": "IW", "transmitterReceiverPolarisation": ["VV", "VH"],
            "platform_number": "C", "orbitProperties_pass": "ASCENDING",
        },
        "bands": [{"id": band, "dimensions": [7, 5], "crs": "EPSG:32717",
                   "crs_transform": [10, 2, 100, 3, -10, 200],
                   "data_type": {"type": "PixelType", "precision": "double"}}
                  for band in ("VV", "VH")],
    }
    return {
        "query": {"collection": "COPERNICUS/S1_GRD", "start": "2026-01-01",
                  "end_exclusive": "2026-02-01", "geometry": {"type": "Polygon", "coordinates": []}},
        "complete": True, "raw_count": 1, "features": [image],
    }


def test_native_partition_and_rotated_pixel_grid():
    raw = catalogue()
    manifest = build_manifest(raw)
    assert validate_manifest(manifest) is manifest
    asset = manifest["assets"][0]
    assert asset["properties"]["platform_number"] == "C"
    assert asset["source_metadata"] == raw["features"][0]
    assert asset["dtype"] == "float64"
    windows = list(blocks(asset, 3))
    covered = np.zeros((5, 7), dtype=np.uint8)
    for window in windows:
        col, row = window["col"], window["row"]
        covered[row:row + window["height"], col:col + window["width"]] += 1
    np.testing.assert_array_equal(covered, 1)
    assert windows[-1] == dict(key="r000003_c000006", col=6, row=3, width=1, height=2)
    grid = pixel_grid(asset, windows[-1])
    assert grid["affineTransform"] == dict(scaleX=10, shearX=2, translateX=166,
                                            shearY=3, scaleY=-10, translateY=188)
    assert grid["dimensions"] == {"width": 1, "height": 2}


def test_manifest_hash_and_tamper_detection():
    manifest = build_manifest(catalogue())
    assert manifest_hash(manifest) == manifest_hash(dict(reversed(list(manifest.items()))))
    changed = deepcopy(manifest)
    changed["assets"][0]["width"] -= 1
    assert manifest_hash(changed) != manifest_hash(manifest)
    with pytest.raises(ValueError, match="native source metadata"):
        validate_manifest(changed)


@pytest.mark.parametrize("failure", ["incomplete", "count", "duplicate", "band_grid", "precision",
                                     "path", "singular", "end_exclusive"])
def test_invalid_catalogues_rejected(failure):
    raw = catalogue()
    image = raw["features"][0]
    if failure == "incomplete":
        raw["complete"] = False
    elif failure == "count":
        raw["raw_count"] = 2
    elif failure == "duplicate":
        raw["features"].append(deepcopy(image))
        raw["raw_count"] = 2
    elif failure == "band_grid":
        image["bands"][1]["crs_transform"][2] += 5
    elif failure == "precision":
        for band in image["bands"]:
            band["data_type"]["precision"] = "int"
    elif failure == "path":
        image["id"] = "COPERNICUS/S1_GRD/../unsafe"
    elif failure == "singular":
        for band in image["bands"]:
            band["crs_transform"] = [0, 0, 100, 0, 0, 200]
    elif failure == "end_exclusive":
        image["properties"]["system:time_start"] = 1769904000000
    with pytest.raises(ValueError):
        build_manifest(raw)


def test_bad_block_size_rejected():
    with pytest.raises(ValueError, match="block_size"):
        list(blocks(build_manifest(catalogue())["assets"][0], 0))
