"""Q3 geedim delivery against an accepted direct-download native reference."""
import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import time

import ee
import geedim

from s1_grits_grd.catalog import build_manifest, manifest_hash, validate_manifest
from s1_grits_grd.download import initialize, resource_usage, utc_now
from s1_grits_grd.storage import write_json
from s1_grits_grd.verify import compare_rasters


def run(manifest_path, reference, output, phase):
    output, reference = Path(output), Path(reference)
    output.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    receipt = dict(passed=False, client="geedim", phase=phase, started_utc=utc_now(), images=[],
                   runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   versions={p: version(p) for p in ("geedim", "earthengine-api", "numpy", "rasterio")},
                   max_requests=4, max_cpus=2, max_tile_size_mb=4, ee_max_retries=5)
    try:
        manifest = validate_manifest(json.loads(Path(manifest_path).read_text()))
        frozen = manifest_hash(manifest)
        checking = time.perf_counter()
        verification_bytes = (reference / "verification.json").read_bytes()
        accepted = json.loads(verification_bytes)
        reference_manifest = validate_manifest(json.loads((reference / "manifest.json").read_text()))
        reference_run = json.loads((reference / "run.json").read_text())
        if not accepted["passed"] or accepted["manifest_hash"] != frozen:
            raise ValueError("Reference not accepted for this manifest")
        if (manifest_hash(reference_manifest) != frozen or not reference_run["completed"]
                or reference_run["manifest_hash"] != frozen
                or reference_run["contract_hash"] != accepted["contract_hash"]):
            raise ValueError("Reference identity differs from its accepted verification")
        receipt.update(manifest_hash=frozen, reference=str(reference),
                       reference_verification_sha256=hashlib.sha256(verification_bytes).hexdigest(),
                       reference_check="accepted receipt and manifest/run identity; full pixel comparison follows",
                       reference_precheck_seconds=time.perf_counter() - checking)
        initialize(endpoint="standard")
        # Direct supplies its own retries; geedim relies on the EE SDK default.
        ee.data.setMaxRetries(5)
        for asset in manifest["assets"]:
            current = build_manifest(dict(complete=True, raw_count=1, query=manifest["query"],
                                          features=[ee.Image(asset["id"], asset["source_metadata"]["version"]).getInfo()]))["assets"][0]
            if any(current[k] != asset[k] for k in ("id", "crs", "transform", "width", "height", "dtype")):
                raise ValueError("Source grid changed")
            if current["source_metadata"].get("version") != asset["source_metadata"].get("version"):
                raise ValueError("Source version changed")
            receipt["active_asset"] = asset["id"]
            write_json(output / "progress.json", receipt)
            destination = output / (asset["key"] + ".tif")
            acquiring = time.perf_counter()
            image = ee.Image(asset["id"], asset["source_metadata"]["version"]).select(["VV", "VH"]).unmask(-9999, sameFootprint=False)
            prepared = image.gd.prepareForExport(crs=asset["crs"], crs_transform=asset["transform"],
                shape=(asset["height"], asset["width"]), dtype=asset["dtype"], scale_offset=False)
            prepared.gd.toGeoTIFF(destination, nodata=-9999, max_requests=4, max_cpus=2,
                                  max_tile_size=4, max_tile_dim=8192)
            acquire_seconds = time.perf_counter() - acquiring
            checking = time.perf_counter()
            comparison = compare_rasters(destination, reference / asset["key"] / "image.vrt", asset)
            with destination.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            receipt["images"].append(dict(source_id=asset["id"], file=destination.name,
                sha256=digest, bytes=destination.stat().st_size, acquire_seconds=acquire_seconds,
                validate_seconds=time.perf_counter() - checking, comparison=comparison))
            write_json(output / "progress.json", receipt)
        receipt.update(passed=True, acquire_seconds=sum(r["acquire_seconds"] for r in receipt["images"]),
                       validate_seconds=sum(r["validate_seconds"] for r in receipt["images"]),
                       disk_bytes=sum(r["bytes"] for r in receipt["images"]))
    except Exception as error:
        receipt.update(error_type=type(error).__name__)
        raise
    finally:
        receipt.update(finished_utc=utc_now(), elapsed_seconds=time.perf_counter()-started,
                       resources=resource_usage())
        write_json(output / "receipt.json", receipt)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "reference", "output", "phase"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    result = run(args.manifest, args.reference, args.output, args.phase)
    print(json.dumps({k: result[k] for k in ("passed", "elapsed_seconds", "acquire_seconds")}))
