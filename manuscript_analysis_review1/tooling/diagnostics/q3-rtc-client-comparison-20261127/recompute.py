"""Verify the six same-source RTC runs and summarize delivery without extra validation."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import statistics


ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / "experiments/q3-rtc-client-comparison-20261127"
MANIFEST = OUTPUT / "deployment/RTC_assets.json"
ARMS = ("S1_download", "ASF")


def main(output=OUTPUT):
    evidence = output / "evidence"
    runs = [f"{arm}_{repeat:02d}" for arm in ARMS for repeat in range(1, 4)]
    sources = [evidence / "acceptance.json"] + [
        evidence / run / name for run in runs
        for name in ("receipt.json", "download_assets.json")
    ]
    missing = [str(path.relative_to(output)) for path in sources if not path.is_file()]
    if missing:
        result = {"passed": False, "state": "incomplete", "missing": missing}
        (output / "validation.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
        raise SystemExit(2)

    manifest = MANIFEST
    manifest_hash = hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert manifest_hash == "5ea4742916acc6a23499a3f911342f45737ea5956193f6c6c1555a27f000763a"
    assets = json.loads(manifest.read_text(encoding="utf-8-sig"))
    expected = {a["filename"]: (a["bytes"], a["sha256"],
                hashlib.sha256(a["url"].encode()).hexdigest()) for a in assets}
    assert len(assets) == len(expected) == 740
    assert sum(a["bytes"] for a in assets) == 2150391803
    assert len({a["product_id"] for a in assets}) == 148
    assert len({(a["platform"], a["direction"], a["track"], a["absolute_orbit"])
                for a in assets}) == 9
    acceptance = json.loads((evidence / "acceptance.json").read_text())
    assert acceptance["passed"] is True and acceptance["repetitions"] == 6
    assert acceptance["same_inputs_and_workers"] is True
    assert acceptance["per_file_size_and_sha256_verified"] is True

    derived, summary, software = [], [], {}
    for arm in ARMS:
        for repeat in range(1, 4):
            run = f"{arm}_{repeat:02d}"
            receipt = json.loads((evidence / run / "receipt.json").read_text())
            files = json.loads((evidence / run / "download_assets.json").read_text())
            assert receipt["passed"] is True and receipt["arm"] == arm
            assert receipt["input_state"] == "fresh_client" and receipt["workers"] == 4
            assert receipt["manifest_sha256"] == manifest_hash
            assert (receipt["files"], receipt["products"], receipt["events"],
                    receipt["unique_bytes"]) == (740, 148, 9, 2150391803)
            actual = {Path(a["file"]).name: (a["bytes"], a["sha256"], a["url_sha256"])
                      for a in files}
            assert len(files) == 740 and actual == expected
            software.setdefault(arm, receipt["software"])
            assert receipt["software"] == software[arm]
            transfer = receipt["transfer_and_write_seconds"]
            total, validation = receipt["total_acquisition_seconds"], receipt["validation_seconds"]
            delivery = total - validation
            assert 0 < transfer <= delivery <= total
            derived.append(dict(client=arm, repeat=repeat, products=148, events=9, files=740,
                bytes=receipt["unique_bytes"], original_total_seconds=total,
                validation_seconds=validation, transfer_and_write_seconds=transfer,
                delivery_seconds=delivery, download_min=transfer / 60,
                throughput_MB_s=receipt["unique_bytes"] / 1e6 / transfer,
                total_min=delivery / 60))
        row = dict(client=arm, repetitions=3, products=148, events=9, files=740,
                   volume_GB=2150391803 / 1e9)
        for metric in ("download_min", "throughput_MB_s", "total_min"):
            values = [r[metric] for r in derived if r["client"] == arm]
            assert len(values) == 3
            row[metric + "_mean"] = statistics.mean(values)
            row[metric + "_sd"] = statistics.stdev(values)
        summary.append(row)
    assert software["ASF"]["version"] == "12.2.2"
    assert software["S1_download"]["sha256"] == "2053e2c3d25b0e28db82ad7409e72302241362ebe8c83d7d401bacfef93b46c8"

    for filename, records in (("repetitions.csv", derived), ("summary_delivery.csv", summary)):
        with (output / filename).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
    result = dict(passed=True, repetitions=6, same_inputs_and_workers=True,
        per_file_receipts_match_manifest=True, software=software, manifest_sha256=manifest_hash,
        timing_scope="Frozen manifest to local delivery, minus separately timed experimental validation; initial catalog query excluded.",
        calculation="Calculate each repetition first, then arithmetic mean and sample standard deviation; decimal GB and MB/s.",
        failure_scope="Only the six successful formal run directories are summarized; failed attempts remain separate.",
        validation_scope="Local verification of remote receipts and recorded per-file hashes; remote data files are not rehashed here.",
        source_sha256={str(path.relative_to(output)): hashlib.sha256(path.read_bytes()).hexdigest()
                       for path in sources})
    (output / "validation.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    main(parser.parse_args().output)
