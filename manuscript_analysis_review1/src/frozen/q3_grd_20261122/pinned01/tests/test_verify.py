import hashlib
import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import Affine

from s1_grits_grd.catalog import blocks, build_manifest, manifest_hash
from s1_grits_grd.storage import publish_vrt, write_block, write_json
from s1_grits_grd.verify import compare_reference, verify_run


@pytest.fixture
def scene(tmp_path):
    transform = [10, 0, 500000, 0, -10, 9900000]
    bands = [{"id": band, "data_type": {"type": "PixelType", "precision": "double"},
              "dimensions": [7, 5], "crs": "EPSG:32717", "crs_transform": transform}
             for band in ("VV", "VH")]
    raw = {"query": {"collection": "COPERNICUS/S1_GRD", "start": "2026-01-01T00:00:00Z",
                     "end_exclusive": "2026-02-01T00:00:00Z",
                     "geometry": {"type": "Point", "coordinates": [-81, -1]}},
           "complete": True, "raw_count": 1,
           "features": [{"type": "Image", "id": "COPERNICUS/S1_GRD/S1A_TEST", "bands": bands,
                         "properties": {"system:index": "S1A_TEST", "instrumentMode": "IW",
                                        "transmitterReceiverPolarisation": ["VV", "VH"],
                                        "platform_number": "A", "orbitProperties_pass": "ASCENDING",
                                        "relativeOrbitNumber_start": 18, "system:time_start": 1767319200000}}]}
    manifest = build_manifest(raw)
    values = np.arange(70, dtype=np.float64).reshape(2, 5, 7) - 40
    values[0, 0, 0] = 0  # A valid zero must remain distinct from nodata.
    values[0, 1, 2] = np.nan
    values[1, 4, 6] = np.nan
    reference = tmp_path / "reference"
    reference.mkdir()
    files = []
    for number, (left, right) in enumerate(((0, 3), (3, 7))):
        name = f"part{number}.tif"
        data = np.nan_to_num(values[:, :, left:right], nan=-9999)
        write_raster(reference / name, data, Affine(*transform) * Affine.translation(left, 0), -9999)
        files.append({"file": name, "sha256": hashlib.sha256((reference / name).read_bytes()).hexdigest(),
                      "native_window": [left, 0, right, 5]})
    write_json(reference / "receipt.json", {"passed": True, "source_id": manifest["assets"][0]["id"],
                                            "native_bands": bands, "files": files})
    output = tmp_path / "actual.tif"
    write_raster(output, values, Affine(*transform), np.nan)
    return manifest, values, output, reference


def write_raster(path, values, transform, nodata):
    with rasterio.open(path, "w", driver="GTiff", width=values.shape[2], height=values.shape[1],
                       count=2, dtype="float64", crs="EPSG:32717", transform=transform, nodata=nodata) as ds:
        ds.write(values)
        ds.descriptions = ("VV", "VH")


def test_complete_reference_accepts_independent_masks_and_valid_zero(scene):
    manifest, _, output, reference = scene
    result = compare_reference(output, reference, manifest["assets"][0])
    assert result["all_pixels_compared"] and result["mask_equal"]
    assert result["valid_pixels"] == [34, 34]
    assert result["max_abs_difference_db"] == 0


@pytest.mark.parametrize("fault", ["mask", "value", "shift", "crop"])
def test_reference_rejects_pixel_and_grid_differences(scene, fault):
    manifest, values, output, reference = scene
    transform = Affine(*manifest["assets"][0]["transform"])
    if fault == "mask":
        values[1, 0, 0] = np.nan
    elif fault == "value":
        values[0, 0, 1] += 1e-8
    elif fault == "shift":
        transform *= Affine.translation(0.5, 0)
    else:
        values = values[:, :, :-1]
    write_raster(output, values, transform, np.nan)
    with pytest.raises(ValueError, match="mask mismatch|value difference|identity mismatch"):
        compare_reference(output, reference, manifest["assets"][0])


def test_reference_rejects_incomplete_partition_and_changed_file(scene):
    manifest, _, output, reference = scene
    receipt = json.loads((reference / "receipt.json").read_text())
    incomplete = {**receipt, "files": receipt["files"][:1]}
    write_json(reference / "receipt.json", incomplete)
    with pytest.raises(ValueError):
        compare_reference(output, reference, manifest["assets"][0])
    write_json(reference / "receipt.json", receipt)
    with (reference / receipt["files"][0]["file"]).open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        compare_reference(output, reference, manifest["assets"][0])


def test_run_verifies_real_blocks_vrt_and_explicit_reference_index(scene, tmp_path):
    manifest, values, _, reference = scene
    asset = manifest["assets"][0]
    root = tmp_path / "run"
    scene_dir = root / asset["key"]
    scene_dir.mkdir(parents=True)
    write_json(root / "manifest.json", manifest)
    write_json(root / "run.json", {"manifest_hash": manifest_hash(manifest),
                                   "contract_hash": "test-contract", "block_size": 4})
    records = {}
    for block in blocks(asset, 4):
        row, col, height, width = (block[k] for k in ("row", "col", "height", "width"))
        records[block["key"]] = write_block(scene_dir, asset, block,
                                            values[:, row:row + height, col:col + width], "test-contract")
    write_json(scene_dir / "blocks.json", {"contract_hash": "test-contract", "blocks": records})
    publish_vrt(scene_dir, asset, list(records.values()))
    index = tmp_path / "references.json"
    write_json(index, {"references": {asset["id"]: "reference"}})
    result = verify_run(root, index)
    assert result["passed"] and result["block_count"] == 4
    assert result["assets"][0]["reference"]["valid_pixels"] == [34, 34]
    first = next(iter(records.values()))
    (scene_dir / first["file"]).unlink()
    with pytest.raises(ValueError, match="files differ"):
        verify_run(root)
