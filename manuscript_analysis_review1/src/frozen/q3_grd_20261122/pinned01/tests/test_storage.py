import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import Affine

from s1_grits_grd.storage import (
    inspect_block, publish_vrt, validate_partition, write_block, write_json,
)


def asset(dtype="float64", rotated=False):
    return {
        "id": "COPERNICUS/S1_GRD/example", "key": "example", "width": 7, "height": 5,
        "crs": "EPSG:32717", "transform": [10, 0.5 if rotated else 0, 500000,
                                              0.25 if rotated else 0, -10, 9900000],
        "dtype": dtype,
    }


def parts():
    return [
        dict(key=f"r{row:06d}_c{col:06d}", col=col, row=row,
             width=min(4, 7 - col), height=min(3, 5 - row))
        for row in (0, 3) for col in (0, 4)
    ]


@pytest.mark.parametrize("dtype,rotated", [("float64", False), ("float32", True)])
def test_real_blocks_and_vrt_preserve_pixels_and_independent_masks(tmp_path, dtype, rotated):
    source = asset(dtype, rotated)
    values = np.arange(70, dtype=dtype).reshape(2, 5, 7) / 3
    values[0, 0, 1] = np.nan
    values[1, 4, 6] = np.nan
    records = []
    for block in parts():
        col, row, w, h = (block[k] for k in ("col", "row", "width", "height"))
        record = write_block(tmp_path, source, block, values[:, row:row+h, col:col+w], "contract")
        assert inspect_block(tmp_path, source, block, "contract", record) == record
        records.append(record)
    vrt = publish_vrt(tmp_path, source, records)
    with rasterio.open(vrt) as dataset:
        assert dataset.transform == Affine(*source["transform"])
        assert np.array_equal(dataset.read(), values, equal_nan=True)
        assert np.array_equal(dataset.read_masks() != 0, np.isfinite(values))
        assert dataset.read(1)[0, 0] == 0
    assert sum(r["valid_pixels"][0] for r in records) == 34
    assert sum(r["valid_pixels"][1] for r in records) == 34
    assert 'relativeToVRT="1"' in vrt.read_text()
    assert not list(tmp_path.rglob("*.partial.*"))


def test_complete_unrecorded_file_can_be_adopted_but_corruption_is_rejected(tmp_path):
    source, block = asset(), parts()[0]
    values = np.zeros((2, block["height"], block["width"]), dtype="float64")
    record = write_block(tmp_path, source, block, values, "contract")
    assert inspect_block(tmp_path, source, block, "contract") == record
    with pytest.raises(ValueError, match="source identity"):
        inspect_block(tmp_path, source, block, "different-contract")
    with rasterio.open(tmp_path / record["file"], "r+") as dataset:
        values[0, 0, 0] = 1
        dataset.write(values)
    with pytest.raises(ValueError, match="differs from receipt"):
        inspect_block(tmp_path, source, block, "contract", record)


def test_partial_and_missing_blocks_cannot_publish_vrt(tmp_path):
    source, block = asset(), parts()[0]
    values = np.full((2, block["height"], block["width"]), np.nan, dtype="float64")
    record = write_block(tmp_path, source, block, values, "contract")
    assert record["valid_pixels"] == [0, 0]
    with pytest.raises(ValueError):
        publish_vrt(tmp_path, source, [record])
    assert not (tmp_path / "image.vrt").exists()
    complete = [dict(part, file=f"blocks/{part['key']}.tif") for part in parts()]
    with pytest.raises(FileNotFoundError):
        publish_vrt(tmp_path, source, complete)


def test_partition_checks_gaps_overlaps_and_different_row_heights():
    split = [
        dict(col=0, row=0, width=3, height=5),
        dict(col=3, row=0, width=4, height=2),
        dict(col=3, row=2, width=4, height=3),
    ]
    validate_partition(split, 7, 5)
    for broken in [split[:-1], split + [split[0]], [dict(col=0, row=0, width=8, height=5)]]:
        with pytest.raises(ValueError):
            validate_partition(broken, 7, 5)


def test_json_replacement_leaves_only_complete_document(tmp_path):
    path = tmp_path / "ledger.json"
    write_json(path, {"blocks": []})
    write_json(path, {"blocks": ["one"]})
    assert json.loads(path.read_text()) == {"blocks": ["one"]}
    assert not Path(str(path) + ".tmp").exists()
