"""Bounded computePixels requests and resumable native scene delivery."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import random
import shutil
import socket
import threading
import time

import numpy as np

from . import __version__
from .catalog import BANDS, blocks, build_manifest, manifest_hash, pixel_grid, validate_manifest
from .storage import inspect_block, publish_vrt, write_block, write_json


def initialize(project=None, endpoint="high-volume"):
    import ee

    ee.Initialize(
        project=project or os.environ.get("EE_PROJECT"),
        opt_url=("https://earthengine-highvolume.googleapis.com" if endpoint == "high-volume"
                 else "https://earthengine.googleapis.com"),
    )
    ee.data.setDeadline(120_000)
    ee.data.setMaxRetries(0)


def source_expression(asset):
    import ee

    source = ee.Image(asset["id"], asset["source_metadata"]["version"]).select(list(BANDS))
    validity = source.mask().gt(0).unmask(0, sameFootprint=False).toUint8()
    validity = validity.rename([f"{band}_valid" for band in BANDS])
    return source.unmask(0, sameFootprint=False).addBands(validity)


def decode_response(response, asset, block):
    expected = (*BANDS, *(f"{band}_valid" for band in BANDS))
    if not isinstance(response, np.ndarray) or response.dtype.names != expected:
        raise ValueError("computePixels returned unexpected fields")
    if response.shape != (block["height"], block["width"]):
        raise ValueError("computePixels returned an unexpected window shape")
    arrays = []
    for band in BANDS:
        data, valid = response[band], response[f"{band}_valid"]
        if data.dtype != np.dtype(asset["dtype"]) or valid.dtype != np.dtype("uint8"):
            raise ValueError("computePixels changed the frozen band dtype")
        if not np.isin(valid, (0, 1)).all() or not np.isfinite(data[valid != 0]).all():
            raise ValueError("Invalid source validity or nonfinite valid backscatter")
        arrays.append(np.where(valid != 0, data, np.nan))
    return np.stack(arrays)


def fetch_block(asset, block, expression, event):
    import ee

    request = dict(expression=expression, fileFormat="NUMPY_NDARRAY",
                   bandIds=[*BANDS, *(f"{b}_valid" for b in BANDS)],
                   grid=pixel_grid(asset, block), workloadTag="s1_grits_grd")
    for attempt in range(1, 5):
        started = time.perf_counter()
        try:
            response = ee.data.computePixels(request)
            values = decode_response(response, asset, block)
        except Exception as error:
            retryable, status = classify_error(error)
            delay = 2 ** (attempt - 1) + random.uniform(0, 0.25) if retryable and attempt < 4 else 0
            event(dict(asset_id=asset["id"], block=block["key"], attempt=attempt,
                       status="retry" if delay else "failed", error_type=type(error).__name__,
                       http_status=status, seconds=time.perf_counter() - started,
                       backoff_seconds=delay))
            if not delay:
                raise RuntimeError(f"Pixel request failed: {type(error).__name__}, HTTP {status}") from error
            time.sleep(delay)
        else:
            event(dict(asset_id=asset["id"], block=block["key"], attempt=attempt,
                       status="complete", seconds=time.perf_counter() - started,
                       decoded_response_bytes=response.nbytes))
            return values


def classify_error(error):
    retryable = False
    while error is not None:
        response = getattr(error, "resp", None) or getattr(error, "response", None)
        status = getattr(response, "status", None) or getattr(response, "status_code", None)
        if status is not None:
            return status in (408, 429, 500, 502, 503, 504), status
        retryable |= isinstance(error, (TimeoutError, socket.timeout, ConnectionError))
        retryable |= type(error).__name__ in {"ReadTimeout", "ConnectTimeout", "SSLEOFError",
                                            "IncompleteRead", "RemoteDisconnected"}
        # EE translates HttpError without `raise ... from`, retaining __context__.
        error = error.__cause__ or error.__context__
    return retryable, None


def download(manifest, output, *, block_size=1024, workers=4, endpoint="high-volume",
             project=None, resume=False, fetch=None):
    validate_manifest(manifest)
    if not 1 <= workers <= 40 or not 1 <= block_size <= 32768:
        raise ValueError("Use 1..40 workers and a positive block size <=32768")
    if endpoint not in ("standard", "high-volume"):
        raise ValueError("Unknown EE endpoint")
    largest_pixel = max(2 * np.dtype(a["dtype"]).itemsize + 2 for a in manifest["assets"])
    if block_size ** 2 * largest_pixel > 48_000_000:
        raise ValueError("Request exceeds the 48 MB uncompressed limit including validity bands")
    root = Path(output)
    settings = dict(manifest_hash=manifest_hash(manifest), block_size=block_size,
                    workers=workers, endpoint=endpoint, protocol="native-grd-v1")
    contract = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
    started = time.perf_counter()
    if resume:
        run = json.loads((root / "run.json").read_text())
        saved = json.loads((root / "manifest.json").read_text())
        if run["contract_hash"] != contract or manifest_hash(saved) != settings["manifest_hash"]:
            raise ValueError("Resume settings or manifest differ from the existing run")
        for name in ("coverage", "verification"):
            report = root / f"{name}.json"
            if report.exists():
                report.rename(root / f"{name}.attempt{len(run['attempts']):03d}.json")
    else:
        root.mkdir(parents=True, exist_ok=False)
        write_json(root / "manifest.json", manifest)
        run = dict(**settings, contract_hash=contract, attempts=[])
    attempt = dict(started_utc=utc_now(), resume=resume, passed=False,
                   version=__version__, code_sha256=code_hash(),
                   dependencies={p: version(p) for p in ("earthengine-api", "numpy", "rasterio")})
    run["attempts"].append(attempt)
    run.update(completed=False, phase="starting")
    write_json(root / "run.json", run)
    lock = threading.Lock()
    event_path = root / "requests.jsonl"
    counters = dict(request_attempts=0, retries=0, decoded_response_bytes=0)

    def event(item):
        with lock:
            with event_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(dict(utc=utc_now(), **item)) + "\n")
            counters["request_attempts"] += 1
            counters["retries"] += item["status"] == "retry"
            counters["decoded_response_bytes"] += item.get("decoded_response_bytes", 0)

    acquisition_started = None
    try:
        if fetch is None:
            initialize(project, endpoint)
        scenes = []
        for asset in manifest["assets"]:
            scene = root / asset["key"]
            scene.mkdir(exist_ok=True)
            write_json(scene / "metadata.json", asset)
            ledger_path = scene / "blocks.json"
            ledger = json.loads(ledger_path.read_text()) if ledger_path.exists() else {
                "contract_hash": contract, "blocks": {}}
            if ledger["contract_hash"] != contract:
                raise ValueError("Scene ledger contract mismatch")
            pending = []
            for block in blocks(asset, block_size):
                try:
                    record = inspect_block(scene, asset, block, contract, ledger["blocks"].get(block["key"]))
                except PermissionError:
                    raise
                except (OSError, ValueError):
                    pending.append(block)
                    ledger["blocks"].pop(block["key"], None)
                else:
                    ledger["blocks"][block["key"]] = record
            if pending:
                # A previous VRT is not a complete delivery while a corrupt block is being replaced.
                (scene / "image.vrt").unlink(missing_ok=True)
                (scene / "receipt.json").unlink(missing_ok=True)
            write_json(ledger_path, ledger)
            raw_needed = sum(((b["width"] + 255) // 256) * ((b["height"] + 255) // 256)
                             * 256 ** 2 * 2 * np.dtype(asset["dtype"]).itemsize
                             for b in pending)
            if shutil.disk_usage(root).free < raw_needed * 1.1 + 256 * 1024 ** 2:
                raise OSError("Insufficient disk space for this scene's remaining uncompressed values")
            if fetch is None and pending:
                import ee
                current = build_manifest({"complete": True, "raw_count": 1,
                                          "features": [ee.Image(asset["id"], asset["source_metadata"]["version"]).getInfo()],
                                          "query": manifest["query"]})["assets"][0]
                if any(current[k] != asset[k] for k in ("id", "crs", "transform", "width", "height", "dtype")):
                    raise ValueError("Source native grid or dtype changed since manifest freeze")
                if current["source_metadata"].get("version") != asset["source_metadata"].get("version"):
                    raise ValueError("Source asset version changed since manifest freeze")
                expression = source_expression(asset)
            else:
                expression = None
            run.update(phase="downloading", active_asset=asset["id"],
                       asset_completed_blocks=len(ledger["blocks"]),
                       asset_total_blocks=len(ledger["blocks"]) + len(pending))
            write_json(root / "run.json", run)
            if acquisition_started is None:
                acquisition_started = time.perf_counter()
            executor = ThreadPoolExecutor(max_workers=workers)
            futures = {}
            iterator = iter(pending)
            write_seconds = 0.0

            def submit_next():
                block = next(iterator, None)
                if block is not None:
                    future = executor.submit(fetch, asset, block) if fetch is not None else executor.submit(
                        fetch_block, asset, block, expression, event)
                    futures[future] = block

            try:
                for _ in range(workers):
                    submit_next()
                while futures:
                    future = next(iter(wait(futures, return_when=FIRST_COMPLETED)[0]))
                    block = futures.pop(future)
                    values = future.result()
                    writing = time.perf_counter()
                    ledger["blocks"][block["key"]] = write_block(scene, asset, block, values, contract)
                    write_json(ledger_path, ledger)
                    write_seconds += time.perf_counter() - writing
                    run["asset_completed_blocks"] = len(ledger["blocks"])
                    write_json(root / "run.json", run)
                    del values, future
                    submit_next()
            finally:
                for future in futures:
                    future.cancel()
                executor.shutdown(wait=True, cancel_futures=True)
            records = list(ledger["blocks"].values())
            publish_vrt(scene, asset, records)
            receipt = dict(passed=True, asset_id=asset["id"], contract_hash=contract,
                           completed_blocks=len(records), fetched_blocks=len(pending),
                           reused_blocks=len(records) - len(pending), write_check_seconds=write_seconds,
                           valid_pixels=[sum(r["valid_pixels"][i] for r in records) for i in range(2)],
                           disk_bytes=sum(r["size_bytes"] for r in records))
            write_json(scene / "receipt.json", receipt)
            scenes.append(receipt)
        logical = sum(a["width"] * a["height"] * 2 * np.dtype(a["dtype"]).itemsize for a in manifest["assets"])
        elapsed = time.perf_counter() - acquisition_started
        coverage = dict(passed=True, contract_hash=contract, finished_utc=utc_now(),
                        expected_assets=len(manifest["assets"]),
                        completed_assets=len(scenes), scenes=scenes, logical_value_bytes=logical)
        write_json(root / "coverage.json", coverage)
        attempt.update(passed=True, acquire_seconds=elapsed, logical_value_bytes=logical,
                       fresh_effective_bytes_per_second=logical / elapsed if not resume else None)
        run.update(completed=True, phase="complete")
    except BaseException as error:
        run.update(phase="interrupted" if isinstance(error, KeyboardInterrupt) else "failed")
        attempt.update(error_type=type(error).__name__)
        raise
    finally:
        attempt.update(finished_utc=utc_now(), elapsed_seconds=time.perf_counter() - started,
                       **counters, resources=resource_usage())
        if acquisition_started is not None:
            attempt.setdefault("acquire_seconds", time.perf_counter() - acquisition_started)
        run["cumulative_attempt_seconds"] = sum(a["elapsed_seconds"] for a in run["attempts"])
        write_json(root / "run.json", run)
    return run


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def code_hash():
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def resource_usage():
    try:
        import resource
    except ImportError:
        return {"peak_rss_bytes": None, "note": "resource.getrusage is unavailable on this platform"}
    import sys
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return dict(peak_rss_bytes=usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
                user_cpu_seconds=usage.ru_utime, system_cpu_seconds=usage.ru_stime)
