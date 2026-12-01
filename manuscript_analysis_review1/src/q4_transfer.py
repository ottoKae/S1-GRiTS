"""Same-object Q4 downloads through the actual S1-GRiTS and ASF clients."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.metadata
import json
import logging
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit, urlunsplit


def run(config, output_dir):
    arm = config["arm"]
    if arm not in {"S1_download", "ASF"}:
        raise ValueError(f"Unsupported transfer arm: {arm}")
    workers = int(config.get("workers", 8))
    if workers < 1:
        raise ValueError("workers must be positive")
    assets = json.loads(Path(config["assets_path"]).read_text(encoding="utf-8-sig"))
    if not assets:
        raise ValueError("The frozen asset list is empty")
    names, urls = [], []
    for asset in assets:
        parsed = urlsplit(asset["url"])
        name = Path(parsed.path).name
        if parsed.scheme not in {"http", "https"} or not name or name in {".", ".."}:
            raise ValueError("Each asset needs an HTTP(S) URL with a filename")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", asset["sha256"]) or int(asset["bytes"]) <= 0:
            raise ValueError("Each asset needs a SHA256 and positive byte size")
        names.append(name)
        urls.append(asset["url"])
    if len(set(names)) != len(names) or len(set(urls)) != len(urls):
        raise ValueError("Frozen downloads must have unique URLs and filenames")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / "downloads"
    destination.mkdir(exist_ok=False)  # Both real clients must begin with no files to skip.
    handlers = list(logging.getLogger().handlers)
    for handler in handlers:
        handler.addFilter(redact_log)
    setup_started = time.perf_counter()
    try:
        if arm == "S1_download":
            core = Path(config["core_src"]).resolve()
            sys.path.insert(0, str(core))
            from s1grits import asf_io, burst_cache
            if not Path(asf_io.__file__).resolve().is_relative_to(core):
                raise ValueError("S1-GRiTS was imported from a different source tree")
            burst_cache.configure(None)
            version = {"module": str(Path(asf_io.__file__).resolve()),
                       "sha256": file_sha256(asf_io.__file__)}

            def download(asset):
                payload = asf_io._download_to_bytes(
                    asset["url"], retry_timeout_seconds=config.get("retry_timeout_seconds", 600)
                )
                name = Path(urlsplit(asset["url"]).path).name
                (destination / name).write_bytes(payload)

            started = time.perf_counter()
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(download, assets))
        else:
            import asf_search
            version = {"package": "asf_search", "version": importlib.metadata.version("asf_search")}
            started = time.perf_counter()
            asf_search.download_urls(urls=urls, path=str(destination), processes=workers)
    except Exception as exc:
        # Client exceptions may contain temporary signed URLs; do not publish their queries.
        raise RuntimeError(redact_text(str(exc))) from None
    finally:
        for handler in handlers:
            handler.removeFilter(redact_log)
    transfer_seconds = time.perf_counter() - started
    checked = time.perf_counter()
    rows = []
    for asset, name in zip(assets, names):
        path = destination / name
        size = path.stat().st_size
        digest = file_sha256(path)
        if size != int(asset["bytes"]) or digest.lower() != asset["sha256"].lower():
            raise ValueError(f"Downloaded object failed size/hash validation: {name}")
        rows.append({"file": str(path), "url": public_url(asset["url"]),
                     "url_sha256": hashlib.sha256(asset["url"].encode()).hexdigest(),
                     "bytes": size, "sha256": digest})
    validation_seconds = time.perf_counter() - checked
    (output_dir / "download_assets.json").write_text(
        json.dumps(rows, indent=2) + "\n", encoding="utf-8"
    )
    total_bytes = sum(row["bytes"] for row in rows)
    return {"passed": True, "arm": arm, "software": version, "workers": workers,
            "input_state": "fresh_client", "files": len(rows), "unique_bytes": total_bytes,
            "client_setup_seconds": started - setup_started,
            "transfer_and_write_seconds": transfer_seconds, "validation_seconds": validation_seconds,
            "delivery_mib_per_second": total_bytes / (1024 ** 2) / (transfer_seconds + validation_seconds),
            "network_wire_bytes": None, "retry_count": None,
            "scope": "Complete identical objects; retries are included in elapsed time, wire traffic is not observed.",
            "outputs": [str(output_dir / "download_assets.json")]}


def file_sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def public_url(url):
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def redact_text(message):
    return re.sub(r"https?://[^\s'\"<>]+", lambda match: public_url(match.group()), message)


def redact_log(record):
    record.msg = redact_text(record.getMessage())
    record.args = ()
    return True
