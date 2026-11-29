"""Recalculate delivery totals without the separately timed research verification."""
import csv
import hashlib
import json
from pathlib import Path
import statistics


ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "experiments/q3-17mpu-2026h1-20261120/download_2026jan/closeout_20261122/final_sdk5/repetitions.csv"
OUTPUT = ROOT / "experiments/q3-delivery-total-20261127"


def main():
    rows = list(csv.DictReader(SOURCE.open(encoding="utf-8")))
    assert len(rows) == 33
    derived = []
    for row in rows:
        total = float(row["acquire_seconds"])
        verification = float(row["validate_seconds"])
        delivery = total - verification
        assert float(row["fetch_seconds"]) <= delivery <= total
        derived.append(dict(route=row["route"], repeat=int(row["repeat"]),
                            original_total_seconds=total, verification_seconds=verification,
                            delivery_seconds=delivery))
    summary = []
    for route in dict.fromkeys(row["route"] for row in derived):
        values = [row["delivery_seconds"] / 60 for row in derived if row["route"] == route]
        assert len(values) == 3
        summary.append(dict(route=route, repetitions=3,
                            mean_minutes=statistics.mean(values),
                            sample_sd_minutes=statistics.stdev(values)))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for filename, records in [("repetitions.csv", derived), ("summary.csv", summary)]:
        with (OUTPUT / filename).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
    provenance = dict(
        source=str(SOURCE.relative_to(ROOT)),
        source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        calculation="Subtract validate_seconds from acquire_seconds for each repetition, then compute the mean and sample SD.",
        timing_scope="Execution from frozen product manifests to local delivery; separately timed experimental verification excluded.",
        initial_catalog_query="Not included in the original repetitions; no query duration has been imputed.",
        summary=summary,
    )
    (OUTPUT / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    for row in summary:
        print(f"{row['route']}: {row['mean_minutes']:.2f} +/- {row['sample_sd_minutes']:.2f} min")


if __name__ == "__main__":
    main()
