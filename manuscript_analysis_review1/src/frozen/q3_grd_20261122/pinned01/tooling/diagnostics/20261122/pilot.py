"""Four native-window EE qualification checks against an accepted local reference."""

import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import time

import ee
import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.windows import Window

from s1_grits_grd.catalog import build_manifest, manifest_hash, validate_manifest
from s1_grits_grd.download import (
    code_hash, fetch_block, initialize, resource_usage, source_expression, utc_now,
)
from s1_grits_grd.storage import validate_partition, write_block, write_json
from s1_grits_grd.verify import _check_grid


def run(config):
    output = Path(config["output"])
    output.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    receipt = dict(passed=False, phase="preflight", started_utc=utc_now(),
                   scope="four native source windows; not a complete scene",
                   atol_db=1e-12, rtol=0, windows=[], reference_files={},
                   code_sha256=code_hash(),
                   pilot_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   dependencies={p: version(p) for p in ("earthengine-api", "numpy", "rasterio")})

    def event(item):
        with (output / "requests.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(utc=utc_now(), **item)) + "\n")

    try:
        manifest = validate_manifest(json.loads(Path(config["manifest"]).read_text(encoding="utf-8")))
        if len(manifest["assets"]) != 1:
            raise ValueError("Pilot manifest must contain exactly one full source asset")
        asset = manifest["assets"][0]
        reference = Path(config["reference"])
        accepted = json.loads((reference / "receipt.json").read_text(encoding="utf-8"))
        if accepted.get("passed") is not True or accepted.get("source_id") != asset["id"]:
            raise ValueError("Reference is unaccepted or belongs to another source")
        parts = []
        for record in accepted["files"]:
            name = Path(record["file"])
            if name.is_absolute() or ".." in name.parts:
                raise ValueError("Reference files must stay inside their receipt directory")
            left, top, right, bottom = record["native_window"]
            parts.append(dict(record, col=left, row=top, width=right - left, height=bottom - top))
        validate_partition(parts, asset["width"], asset["height"])
        width, height = asset["width"], asset["height"]
        windows = [
            ("east8_full_height", max(0, width - 8), 0, min(8, width), height),
            ("centre", max(0, (width - 1024) // 2), max(0, (height - 1024) // 2),
             min(1024, width), min(1024, height)),
            ("upper_left", 0, 0, min(256, width), min(256, height)),
            ("column1024_seam", min(max(0, width - 8), 1020), 0, min(8, width), min(1024, height)),
        ]
        receipt.update(asset_id=asset["id"], manifest_hash=manifest_hash(manifest),
                       endpoint="high-volume", workers=1)
        contract = hashlib.sha256(json.dumps(dict(manifest_hash=receipt["manifest_hash"],
                                                   windows=windows, atol_db=1e-12), sort_keys=True).encode()).hexdigest()
        write_json(output / "manifest.json", manifest)
        write_json(output / "progress.json", receipt)
        initialize(config["project"], "high-volume")
        current_metadata = ee.Image(asset["id"], asset["source_metadata"]["version"]).getInfo()
        current = build_manifest(dict(complete=True, raw_count=1, query=manifest["query"],
                                      features=[current_metadata]))["assets"][0]
        if any(current[key] != asset[key] for key in ("id", "crs", "transform", "width", "height", "dtype")):
            raise ValueError("Source grid or dtype differs from the frozen manifest")
        frozen_version = asset["source_metadata"].get("version")
        if frozen_version is None or current_metadata.get("version") != frozen_version:
            raise ValueError("Source asset version is unavailable or changed")
        receipt.update(source_version=frozen_version, phase="downloading")
        write_json(output / "current_source_metadata.json", current_metadata)
        expression = source_expression(asset)
        for label, col, row, block_width, block_height in windows:
            block = dict(key=f"{label}_r{row:06d}_c{col:06d}", col=col, row=row,
                         width=block_width, height=block_height)
            receipt["active_window"] = label
            write_json(output / "progress.json", receipt)
            fetching = time.perf_counter()
            values = fetch_block(asset, block, expression, event)
            fetch_seconds = time.perf_counter() - fetching
            writing = time.perf_counter()
            record = write_block(output, asset, block, values, contract)
            write_seconds = time.perf_counter() - writing
            comparison = compare_window(values, asset, block, parts, reference, receipt["reference_files"])
            receipt["windows"].append(dict(label=label, block=record, fetch_seconds=fetch_seconds,
                                           write_check_seconds=write_seconds, comparison=comparison))
            write_json(output / "progress.json", receipt)
        receipt.update(passed=True, phase="complete")
    except Exception as error:
        receipt.update(phase="failed", error_type=type(error).__name__)
        if error.__cause__ is not None:
            receipt["cause_type"] = type(error.__cause__).__name__
    finally:
        receipt.update(finished_utc=utc_now(), elapsed_seconds=time.perf_counter() - started,
                       resources=resource_usage())
        write_json(output / "receipt.json", receipt)
        write_json(output / "progress.json", receipt)
    print(json.dumps({key: receipt[key] for key in ("passed", "phase", "elapsed_seconds")}))
    return 0 if receipt["passed"] else 2


def compare_window(values, asset, block, parts, reference, verified):
    """Assemble only intersecting reference pixels, then compare the complete window."""
    started = time.perf_counter()
    expected = np.full(values.shape, np.nan, dtype=asset["dtype"])
    valid = np.zeros(values.shape, dtype=bool)
    native = Affine(*asset["transform"])
    hash_seconds = 0.0
    for part in parts:
        left, top = max(block["col"], part["col"]), max(block["row"], part["row"])
        right = min(block["col"] + block["width"], part["col"] + part["width"])
        bottom = min(block["row"] + block["height"], part["row"] + part["height"])
        if right <= left or bottom <= top:
            continue
        path = reference / part["file"]
        if part["file"] not in verified:
            hashing = time.perf_counter()
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            hash_seconds += time.perf_counter() - hashing
            if digest != part["sha256"]:
                raise ValueError(f"Reference hash mismatch: {part['file']}")
            verified[part["file"]] = dict(sha256=digest, size_bytes=path.stat().st_size)
        with rasterio.open(path) as source:
            _check_grid(source, asset, part["width"], part["height"],
                        native * Affine.translation(part["col"], part["row"]))
            window = Window(left - part["col"], top - part["row"], right - left, bottom - top)
            target = (slice(None), slice(top - block["row"], bottom - block["row"]),
                      slice(left - block["col"], right - block["col"]))
            expected[target] = source.read(window=window)
            valid[target] = source.read_masks(window=window) > 0
    if not np.array_equal(np.isfinite(values), valid):
        raise ValueError("Pilot window validity differs from the reference")
    if not np.isfinite(expected[valid]).all():
        raise ValueError("Reference contains nonfinite valid pixels")
    difference = float(np.max(np.abs(values[valid] - expected[valid]), initial=0))
    if difference > 1e-12:
        raise ValueError("Pilot window values exceed the frozen absolute tolerance")
    return dict(passed=True, all_window_pixels_compared=True, mask_equal=True,
                max_abs_difference_db=difference, valid_pixels=np.count_nonzero(valid, axis=(1, 2)).tolist(),
                reference_hash_seconds=hash_seconds, elapsed_seconds=time.perf_counter() - started)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    arguments = parser.parse_args()
    raise SystemExit(run(json.loads(Path(arguments.config).read_text(encoding="utf-8"))))
