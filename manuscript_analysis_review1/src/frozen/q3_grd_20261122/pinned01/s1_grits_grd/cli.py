"""Small command line for planning, delivery and independent verification."""

import argparse
import json
from pathlib import Path
import sys
import time

from .catalog import blocks, build_manifest, discover, manifest_hash, validate_manifest
from .download import download, initialize
from .storage import write_json
from .verify import verify_run


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="Freeze a catalogue without downloading pixels")
    source = plan.add_mutually_exclusive_group(required=True)
    source.add_argument("--catalog", type=Path, help="Existing EE raw catalogue or normalized manifest")
    source.add_argument("--aoi", type=Path, help="WGS84 GeoJSON")
    plan.add_argument("--start")
    plan.add_argument("--end")
    plan.add_argument("--project")
    plan.add_argument("--asset-id", action="append", help="Freeze an explicitly selected asset subset")
    plan.add_argument("--output", required=True, type=Path)
    fetch = commands.add_parser("download", help="Deliver all native windows in a frozen manifest")
    fetch.add_argument("--manifest", required=True, type=Path)
    fetch.add_argument("--output", required=True, type=Path)
    fetch.add_argument("--workers", type=int, default=4)
    fetch.add_argument("--block-size", type=int, default=1024)
    fetch.add_argument("--endpoint", choices=("standard", "high-volume"), default="high-volume")
    fetch.add_argument("--project")
    fetch.add_argument("--resume", action="store_true")
    verify = commands.add_parser("verify", help="Read and verify the actual complete delivery")
    verify.add_argument("--run", required=True, type=Path)
    verify.add_argument("--reference", type=Path, help="Accepted Drive scene or explicit JSON reference index")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            started = time.perf_counter()
            if args.output.exists():
                raise ValueError("Manifest output already exists; use a new filename")
            if args.catalog:
                raw = json.loads(args.catalog.read_text(encoding="utf-8"))
                manifest = validate_manifest(raw) if "assets" in raw else build_manifest(raw)
            else:
                if not args.start or not args.end:
                    raise ValueError("AOI discovery requires --start and --end")
                initialize(args.project)
                manifest = discover(json.loads(args.aoi.read_text(encoding="utf-8")),
                                    args.start, args.end)
            if args.asset_id:
                selected = set(args.asset_id)
                if selected - {a["id"] for a in manifest["assets"]}:
                    raise ValueError("Selected asset is absent from the frozen catalogue")
                manifest["assets"] = [a for a in manifest["assets"] if a["id"] in selected]
                manifest["selection"] = {"asset_ids": sorted(selected)}
            write_json(args.output, manifest)
            result = dict(manifest=str(args.output), manifest_hash=manifest_hash(manifest),
                          assets=len(manifest["assets"]),
                          blocks_at_1024=sum(1 for a in manifest["assets"] for _ in blocks(a, 1024)),
                          catalog_seconds=time.perf_counter() - started)
        elif args.command == "download":
            result = download(json.loads(args.manifest.read_text(encoding="utf-8")), args.output,
                              block_size=args.block_size, workers=args.workers, endpoint=args.endpoint,
                              project=args.project, resume=args.resume)
        else:
            result = verify_run(args.run, args.reference)
            write_json(args.run / "verification.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except KeyboardInterrupt:
        print("Interrupted; committed blocks can be resumed.", file=sys.stderr)
        return 130
    except Exception as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 2
