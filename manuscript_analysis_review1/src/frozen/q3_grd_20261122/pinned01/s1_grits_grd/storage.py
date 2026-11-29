"""Atomic raster blocks, recovery checks, and native-grid VRT delivery."""

from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.windows import Window


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def write_block(scene_dir, asset, block, values, contract_hash):
    scene_dir = Path(scene_dir)
    target = scene_dir / "blocks" / f"{block['key']}.tif"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".partial.tif")
    transform = Affine(*asset["transform"]) * Affine.translation(block["col"], block["row"])
    with rasterio.open(
        temporary, "w", driver="GTiff", width=block["width"], height=block["height"],
        count=2, dtype=asset["dtype"], crs=asset["crs"], transform=transform,
        nodata=float("nan"), tiled=True, blockxsize=256, blockysize=256,
        compress="DEFLATE", predictor=3,
    ) as dataset:
        dataset.write(values)
        dataset.descriptions = ("VV", "VH")
        dataset.update_tags(
            asset_id=asset["id"], contract_hash=contract_hash,
            window=json.dumps([block[k] for k in ("col", "row", "width", "height")]),
        )
    record, actual = _inspect(temporary, asset, block, contract_hash)
    if not np.array_equal(actual, values, equal_nan=True):
        raise ValueError(f"Block write changed values: {block['key']}")
    os.replace(temporary, target)
    return record


def inspect_block(scene_dir, asset, block, contract_hash, expected=None):
    path = Path(scene_dir) / "blocks" / f"{block['key']}.tif"
    record, _ = _inspect(path, asset, block, contract_hash)
    if expected is not None:
        for name, value in record.items():
            if expected.get(name) != value:
                raise ValueError(f"Block {block['key']} differs from receipt: {name}")
    return record


def validate_partition(records, width, height):
    """Check a rectangle partition without allocating a full-image bitmap."""
    events = defaultdict(list)
    for record in records:
        left, top, w, h = (record[k] for k in ("col", "row", "width", "height"))
        if (any(type(v) is not int for v in (left, top, w, h))
                or left < 0 or top < 0 or w <= 0 or h <= 0
                or left + w > width or top + h > height):
            raise ValueError("Invalid block rectangle")
        events[top].append((1, left, left + w))
        events[top + h].append((-1, left, left + w))
    if not events or min(events) != 0 or max(events) != height:
        raise ValueError("Blocks do not cover the image height")
    active = Counter()
    previous = 0
    for row in sorted(events):
        if row > previous:
            cursor = 0
            for (left, right), count in sorted(active.items()):
                if count != 1 or left != cursor:
                    raise ValueError("Block partition has a gap or overlap")
                cursor = right
            if cursor != width:
                raise ValueError("Blocks do not cover the image width")
        for change, left, right in events[row]:
            interval = (left, right)
            active[interval] += change
            if active[interval] == 0:
                del active[interval]
        previous = row
    if active:
        raise ValueError("Block partition extends beyond the image")


def publish_vrt(scene_dir, asset, records):
    scene_dir = Path(scene_dir)
    records = sorted(records, key=lambda r: (r["row"], r["col"]))
    validate_partition(records, asset["width"], asset["height"])
    for record in records:
        if not (scene_dir / record["file"]).is_file():
            raise FileNotFoundError(scene_dir / record["file"])
    transform = Affine(*asset["transform"])
    root = ET.Element("VRTDataset", rasterXSize=str(asset["width"]), rasterYSize=str(asset["height"]))
    ET.SubElement(root, "SRS").text = rasterio.crs.CRS.from_user_input(asset["crs"]).to_wkt()
    ET.SubElement(root, "GeoTransform").text = ", ".join(map(str, transform.to_gdal()))
    vrt_dtype = {"float64": "Float64", "float32": "Float32"}[asset["dtype"]]
    for number, name in enumerate(("VV", "VH"), 1):
        band = ET.SubElement(root, "VRTRasterBand", dataType=vrt_dtype, band=str(number))
        ET.SubElement(band, "Description").text = name
        ET.SubElement(band, "NoDataValue").text = "nan"
        for record in records:
            source = ET.SubElement(band, "ComplexSource")
            ET.SubElement(source, "SourceFilename", relativeToVRT="1").text = record["file"]
            ET.SubElement(source, "SourceBand").text = str(number)
            ET.SubElement(source, "SrcRect", xOff="0", yOff="0",
                          xSize=str(record["width"]), ySize=str(record["height"]))
            ET.SubElement(source, "DstRect", xOff=str(record["col"]), yOff=str(record["row"]),
                          xSize=str(record["width"]), ySize=str(record["height"]))
            ET.SubElement(source, "NODATA").text = "nan"
    target = scene_dir / "image.vrt"
    temporary = scene_dir / "image.partial.vrt"
    ET.ElementTree(root).write(temporary, encoding="utf-8", xml_declaration=True)
    with rasterio.open(temporary) as dataset:
        if (dataset.shape != (asset["height"], asset["width"])
                or dataset.transform != transform
                or dataset.crs != rasterio.crs.CRS.from_user_input(asset["crs"])
                or dataset.dtypes != (asset["dtype"],) * 2
                or dataset.descriptions != ("VV", "VH")):
            raise ValueError("VRT identity differs from source grid")
        # Read every tile's corners through the VRT to exercise edge and seam mappings.
        for record in records:
            with rasterio.open(scene_dir / record["file"]) as source:
                for col, row in {(0, 0), (record["width"] - 1, record["height"] - 1)}:
                    expected = source.read(window=Window(col, row, 1, 1), masked=True)
                    actual = dataset.read(window=Window(record["col"] + col,
                                                       record["row"] + row, 1, 1), masked=True)
                    if (not np.array_equal(np.ma.getmaskarray(actual), np.ma.getmaskarray(expected))
                            or not np.array_equal(actual.filled(np.nan), expected.filled(np.nan),
                                                  equal_nan=True)):
                        raise ValueError(f"VRT mapping changed block {record['key']}")
    os.replace(temporary, target)
    return target


def _inspect(path, asset, block, contract_hash):
    transform = Affine(*asset["transform"]) * Affine.translation(block["col"], block["row"])
    with rasterio.open(path) as dataset:
        if (dataset.count != 2 or dataset.shape != (block["height"], block["width"])
                or dataset.dtypes != (asset["dtype"],) * 2
                or dataset.crs != rasterio.crs.CRS.from_user_input(asset["crs"])
                or dataset.transform != transform or dataset.descriptions != ("VV", "VH")
                or dataset.nodata is None or not math.isnan(dataset.nodata)):
            raise ValueError(f"Block raster identity mismatch: {block['key']}")
        tags = dataset.tags()
        if (tags.get("asset_id") != asset["id"] or tags.get("contract_hash") != contract_hash
                or tags.get("window") != json.dumps([block[k] for k in ("col", "row", "width", "height")])):
            raise ValueError(f"Block source identity mismatch: {block['key']}")
        values = dataset.read()
        valid = np.isfinite(values)
        if np.isinf(values).any() or not np.array_equal(dataset.read_masks() != 0, valid):
            raise ValueError(f"Block values or masks are invalid: {block['key']}")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    record = {
        "key": block["key"], "file": f"blocks/{block['key']}.tif",
        "size_bytes": path.stat().st_size, "sha256": digest,
        "valid_pixels": [int(mask.sum()) for mask in valid],
        **{key: block[key] for key in ("col", "row", "width", "height")},
    }
    return record, values
