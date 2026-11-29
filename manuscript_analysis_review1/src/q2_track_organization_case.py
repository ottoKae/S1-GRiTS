"""Reproduce the native-forest VV example from frozen Q2 summary tables."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--support", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    selection = "tile == '17MQV' and role == 'vv' and combination == 'A18+A120' and class_name == 'Native forest'"
    reference = pd.read_csv(args.reference).query(selection)
    support = pd.read_csv(args.support).query(selection)
    assert len(reference) == 4 and set(reference.metric) == {"D", "R"}
    assert len(support) == 18 and set(support.year) == set(range(2017, 2026))
    assert support.reference_pixels.nunique() == 1
    pixels = int(support.reference_pixels.iloc[0])
    rows = []
    for name in ["A18", "A120", "A18+A120"]:
        mixed = name == "A18+A120"
        member = "A18" if mixed else name
        values = reference[reference.member == member].set_index("metric")
        counts = support[support.member == member]
        # Mixed rows are repeated for each member; use the A18 copy once.
        prefix = "mixed" if mixed else "single"
        month_column = "mixed_native_n" if mixed else "native_n"
        eligible_column = "mixed_native_eligible_R" if mixed else "native_eligible_R"
        rows.append({
            "series": name,
            "series_kind": "mixed" if mixed else "single_track",
            "mean_abs_D_db_common_months": values.loc["D", prefix + "_abs_mean"],
            "mean_R_db_common_months": values.loc["R", prefix + "_abs_mean"],
            "mean_valid_months_per_year_own_months": counts[month_column].sum() / (9 * pixels),
            "mean_R_eligible_years_out_of_9_own_months": counts[eligible_column].sum() / pixels,
            "spatial_support_pixels": pixels,
        })
    args.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(args.out / "case_summary.csv", index=False)
    receipt = {
        "input_sha256": {name: hashlib.sha256(path.read_bytes()).hexdigest()
                         for name, path in [("reference", args.reference), ("support", args.support)]},
        "paired_changes": {
            metric: {
                "equal_member_mean_absolute_paired_change_db": float(group.delta_abs_mean.mean()),
                "equal_member_mean_signed_paired_change_db": float(group.delta_signed_mean.mean()),
                "eligible_pixel_years_common_months": int(group.eligible_pixel_years.iloc[0]),
            }
            for metric, group in reference.groupby("metric")
        },
    }
    (args.out / "case_metrics.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(f"Reproduced three series on {pixels:,} reference pixels.")


if __name__ == "__main__":
    main()
