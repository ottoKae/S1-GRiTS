"""Verify complete native-grid deliveries and accepted pixel references."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.windows import Window

from .catalog import blocks, manifest_hash, validate_manifest
from .storage import inspect_block, validate_partition


def verify_run(root, reference=None):
    """Read every delivered block and VRT pixel; optionally compare references."""
    started = time.perf_counter()
    root = Path(root)
    manifest = validate_manifest(json.loads((root / "manifest.json").read_text(encoding="utf-8")))
    run = json.loads((root / "run.json").read_text(encoding="utf-8"))
    if run["manifest_hash"] != manifest_hash(manifest):
        raise ValueError("Run manifest hash mismatch")
    assets = manifest["assets"]
    if {p.name for p in root.iterdir() if p.is_dir()} != {a["key"] for a in assets}:
        raise ValueError("Delivered asset directories differ from the manifest")
    references = {}
    if reference is not None:
        reference = Path(reference)
        if reference.is_file():
            index = json.loads(reference.read_text(encoding="utf-8"))["references"]
            references = {key: reference.parent / path for key, path in index.items()}
        elif len(assets) == 1:
            references = {assets[0]["id"]: reference}
        else:
            raise ValueError("Multiple assets require an explicit reference index JSON")
        if set(references) != {a["id"] for a in assets}:
            raise ValueError("Reference index differs from the manifest asset set")

    reports = []
    for asset in assets:
        scene = root / asset["key"]
        ledger = json.loads((scene / "blocks.json").read_text(encoding="utf-8"))
        if ledger["contract_hash"] != run["contract_hash"]:
            raise ValueError(f"Block contract mismatch: {asset['id']}")
        expected = list(blocks(asset, run["block_size"]))
        if set(ledger["blocks"]) != {b["key"] for b in expected}:
            raise ValueError(f"Block ledger is incomplete or has extra blocks: {asset['id']}")
        files = {record["file"] for record in ledger["blocks"].values()}
        if {p.relative_to(scene).as_posix() for p in (scene / "blocks").glob("*.tif")} != files:
            raise ValueError(f"Block files differ from the ledger: {asset['id']}")
        counts = np.zeros(2, dtype=np.int64)
        with rasterio.open(scene / "image.vrt") as vrt:
            _check_grid(vrt, asset, asset["width"], asset["height"], Affine(*asset["transform"]))
            for block in expected:
                record = inspect_block(scene, asset, block, run["contract_hash"],
                                       expected=ledger["blocks"][block["key"]])
                counts += record["valid_pixels"]
                window = Window(block["col"], block["row"], block["width"], block["height"])
                with rasterio.open(scene / record["file"]) as source:
                    actual, truth = vrt.read(window=window), source.read()
                    if (not np.array_equal(vrt.read_masks(window=window), source.read_masks())
                            or not np.array_equal(actual, truth, equal_nan=True)):
                        raise ValueError(f"VRT differs from block {block['key']}")
        result = {"asset_id": asset["id"], "blocks": len(expected),
                  "valid_pixels": counts.tolist(), "all_pixels_read": True}
        if references:
            result["reference"] = compare_reference(scene / "image.vrt", references[asset["id"]], asset)
        reports.append(result)
    return {"passed": True, "manifest_hash": run["manifest_hash"], "contract_hash": run["contract_hash"],
            "checked_utc": datetime.now(timezone.utc).isoformat(),
            "assets": reports, "asset_count": len(reports),
            "block_count": sum(r["blocks"] for r in reports),
            "disk_bytes": sum(p.stat().st_size for p in root.rglob("*") if p.is_file()),
            "elapsed_seconds": time.perf_counter() - started}


def compare_reference(scene_vrt, reference_dir, asset, atol=1e-12):
    """Compare all valid values and masks with an accepted, partitioned Drive export."""
    if not np.isfinite(atol) or atol < 0:
        raise ValueError("Absolute tolerance must be finite and nonnegative")
    started = time.perf_counter()
    reference_dir = Path(reference_dir)
    receipt = json.loads((reference_dir / "receipt.json").read_text(encoding="utf-8"))
    if receipt.get("passed") is not True or receipt.get("source_id") != asset["id"]:
        raise ValueError("Reference is unaccepted or belongs to a different source")
    parts = []
    for record in receipt["files"]:
        relative = Path(record["file"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Reference files must remain inside their receipt directory")
        left, top, right, bottom = record["native_window"]
        parts.append({**record, "col": left, "row": top,
                      "width": right - left, "height": bottom - top})
    validate_partition(parts, asset["width"], asset["height"])
    native = Affine(*asset["transform"])
    maximum = 0.0
    counts = np.zeros(2, dtype=np.int64)
    with rasterio.open(scene_vrt) as actual:
        _check_grid(actual, asset, asset["width"], asset["height"], native)
        for part in parts:
            path = reference_dir / part["file"]
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != part["sha256"]:
                    raise ValueError(f"Reference hash mismatch: {part['file']}")
            with rasterio.open(path) as truth:
                transform = native * Affine.translation(part["col"], part["row"])
                _check_grid(truth, asset, part["width"], part["height"], transform)
                for row in range(0, truth.height, 1024):
                    for col in range(0, truth.width, 1024):
                        width, height = min(1024, truth.width - col), min(1024, truth.height - row)
                        source_window = Window(col, row, width, height)
                        output_window = Window(part["col"] + col, part["row"] + row, width, height)
                        values = actual.read(window=output_window)
                        expected = truth.read(window=source_window)
                        valid = truth.read_masks(window=source_window) > 0
                        if not np.array_equal(actual.read_masks(window=output_window) > 0, valid):
                            raise ValueError("Reference mask mismatch")
                        if not np.isfinite(values[valid]).all() or not np.isfinite(expected[valid]).all():
                            raise ValueError("Nonfinite valid reference or output values")
                        difference = float(np.max(np.abs(values[valid] - expected[valid]), initial=0))
                        if difference > atol:
                            raise ValueError(f"Reference value difference {difference} exceeds {atol} dB")
                        maximum = max(maximum, difference)
                        counts += np.count_nonzero(valid, axis=(1, 2))
    return {"passed": True, "all_pixels_compared": True, "mask_equal": True,
            "valid_pixels": counts.tolist(), "max_abs_difference_db": maximum,
            "atol_db": atol, "rtol": 0, "elapsed_seconds": time.perf_counter() - started}


def compare_rasters(actual_path, reference_path, asset, atol=1e-12):
    """Compare complete native rasters, allowing different nodata encodings."""
    started = time.perf_counter()
    maximum = 0.0
    counts = np.zeros(2, dtype=np.int64)
    with rasterio.open(actual_path) as actual, rasterio.open(reference_path) as reference:
        for dataset in (actual, reference):
            _check_grid(dataset, asset, asset["width"], asset["height"], Affine(*asset["transform"]))
        for block in blocks(asset, 1024):
            window = Window(block["col"], block["row"], block["width"], block["height"])
            values, truth = actual.read(window=window), reference.read(window=window)
            valid = reference.read_masks(window=window) > 0
            if not np.array_equal(actual.read_masks(window=window) > 0, valid):
                raise ValueError("Raster masks differ")
            if not np.isfinite(values[valid]).all() or not np.isfinite(truth[valid]).all():
                raise ValueError("Nonfinite valid raster values")
            difference = float(np.max(np.abs(values[valid] - truth[valid]), initial=0))
            if difference > atol:
                raise ValueError(f"Raster value difference {difference} exceeds {atol} dB")
            maximum = max(maximum, difference)
            counts += np.count_nonzero(valid, axis=(1, 2))
    return dict(passed=True, all_pixels_compared=True, mask_equal=True,
                max_abs_difference_db=maximum, valid_pixels=counts.tolist(),
                atol_db=atol, rtol=0, elapsed_seconds=time.perf_counter() - started)


def _check_grid(dataset, asset, width, height, transform):
    if (dataset.shape != (height, width) or dataset.count != 2
            or dataset.descriptions != ("VV", "VH")
            or dataset.dtypes != (asset["dtype"],) * 2
            or dataset.crs != rasterio.crs.CRS.from_string(asset["crs"])
            or not dataset.transform.almost_equals(transform, precision=1e-6)):
        raise ValueError(f"Native raster identity mismatch: {dataset.name}")
