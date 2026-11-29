"""Freeze Q1 identity-grouped pairs and verify the real E1 point sample."""
import argparse
import hashlib
import importlib.metadata
import json
from itertools import combinations
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

from e1_preflight import match_time_only
from q1_statistics import YEARS, accumulate_pairs, metrics_from_moments, temporal_summary


PAIR_GROUP_COLUMNS = ['platform', 'pair_type', 'family', 'orbit_pair_id']
PAIR_COLUMNS = '''pair_type family platform domain_id analysis_domain analysis_branch orbit_pair_id
processing_semantics_id left_index right_index left_event_id right_event_id left_time_utc right_time_utc
left_relative_orbit right_relative_orbit left_platform right_platform left_source_product_id
right_source_product_id left_pixel_burst_id right_pixel_burst_id signed_lag_seconds lag_seconds
same_year cross_year_pair year month difference_direction'''.split()


def build_pairs(events, within_tolerance_seconds=2, *, same_direction=False, auxiliary=False,
                cross_platform=False):
    events = events.copy()
    events["seconds"] = pd.to_datetime(events.event_time_utc, utc=True).astype("datetime64[ns, UTC]").astype("int64") // 10**9
    events["processing_semantics_id"] = "unknown"
    lookup = events.set_index("event_id")
    pairs = []
    comparisons = set()
    for platform, group in events.groupby("platform", sort=True):
        directions = {direction: part.sort_values(["seconds", "event_id"])
                      for direction, part in group.groupby("direction")}
        for ascending_orbit, ascending in directions.get("ASC", group.iloc[:0]).groupby("relative_orbit"):
            for descending_orbit, descending in directions.get("DESC", group.iloc[:0]).groupby("relative_orbit"):
                orbit_pair = f"A{ascending_orbit:03d}_D{descending_orbit:03d}"
                comparisons.add((platform, 'ASC_DESC', 'cross', orbit_pair))
                matched = match_time_only(list(zip(ascending.event_id, ascending.seconds)),
                                          list(zip(descending.event_id, descending.seconds)), 48 * 3600)
                for left, right, _ in matched:
                    pairs.append(pair_row(lookup.loc[left], lookup.loc[right], "cross", platform,
                                          orbit_pair))
        if same_direction or auxiliary:
            tracks = list(group.groupby(['direction', 'relative_orbit'], sort=True))
            for ((ld, lt), left), ((rd, rt), right) in combinations(tracks, 2):
                orbit_pair = f'{ld[0]}{lt:03d}_{rd[0]}{rt:03d}'
                a, b = list(zip(left.event_id, left.seconds)), list(zip(right.event_id, right.seconds))
                if same_direction and ld == rd:
                    comparisons.add((platform, f'{ld}_{rd}', 'same_direction_cross', orbit_pair))
                    for l, r, _ in match_time_only(a, b, 48*3600):
                        pairs.append(pair_row(lookup.loc[l], lookup.loc[r], 'same_direction_cross', platform, orbit_pair))
                if auxiliary:
                    for family in ['aux_2_4d', 'aux_4_6d']:
                        comparisons.add((platform, f'{ld}_{rd}', family, orbit_pair))
                    for l, r, lag in match_lag_band(a, b, 2*86400, 6*86400):
                        family = 'aux_2_4d' if lag <= 4*86400 else 'aux_4_6d'
                        pairs.append(pair_row(lookup.loc[l], lookup.loc[r], family, platform, orbit_pair))
        for direction, direction_events in directions.items():
            for orbit, part in direction_events.groupby("relative_orbit"):
                for family in ['nonshared_phase0', 'nonshared_phase1', 'adjacent']:
                    comparisons.add((platform, f'{direction}_{direction}', family, f'{direction}{orbit:03d}'))
                rows = list(part.sort_values(["seconds", "event_id"]).itertuples())
                candidates = [(i, j) for i in range(len(rows)) for j in range(i + 1, len(rows))
                              if abs(rows[j].seconds - rows[i].seconds - 12 * 86400) <= within_tolerance_seconds]
                for phase in (0, 1):
                    used = set(range(phase))
                    for i, j in candidates:
                        if i not in used and j not in used:
                            pairs.append(pair_row(lookup.loc[rows[i].event_id], lookup.loc[rows[j].event_id],
                                                  f"nonshared_phase{phase}", platform, f"{direction}{orbit:03d}"))
                            used.update((i, j))
                for i in range(len(rows) - 1):
                    if (i, i + 1) in candidates:
                        pairs.append(pair_row(lookup.loc[rows[i].event_id], lookup.loc[rows[i + 1].event_id],
                                              "adjacent", platform, f"{direction}{orbit:03d}"))
    if cross_platform:
        for (direction, track), group in events.groupby(['direction', 'relative_orbit']):
            for (lp, left), (rp, right) in combinations(list(group.groupby('platform', sort=True)), 2):
                platform = f'{lp}__{rp}'
                orbit_pair = f'{direction}{track:03d}'
                comparisons.add((platform, f'{direction}_{direction}', 'cross_platform', orbit_pair))
                for l, r, _ in match_time_only(list(zip(left.event_id, left.seconds)),
                                             list(zip(right.event_id, right.seconds)), 48*3600):
                    pairs.append(pair_row(lookup.loc[l], lookup.loc[r], 'cross_platform', platform, orbit_pair))
    table = pd.DataFrame(pairs, columns=PAIR_COLUMNS)
    table.insert(0, "pair_id", [f"Q1B_{i:05d}" for i in range(len(table))])
    counts = table.groupby(PAIR_GROUP_COLUMNS).size().to_dict()
    table.attrs['comparison_support'] = [dict(zip(PAIR_GROUP_COLUMNS, key), pairs=counts.get(key, 0))
                                         for key in sorted(comparisons)]
    return table


def match_lag_band(left, right, min_seconds, max_seconds):
    """Maximum-cardinality/minimum-lag assignment in an open-left lag interval."""
    left, right = sorted(left), sorted(right)
    if not left or not right:
        return []
    lag = np.abs(np.asarray([v for _, v in left], dtype=np.int64)[:, None]
                 - np.asarray([v for _, v in right], dtype=np.int64)[None, :])
    allowed = (lag > min_seconds) & (lag <= max_seconds)
    penalty = (min(len(left), len(right))+1)*(max_seconds+1)
    costs = np.full((len(left), len(right)+len(left)), penalty, dtype=float)
    costs[:, :len(right)] = np.where(allowed, lag, 2*penalty)
    rows, cols = linear_sum_assignment(costs)
    return [(left[i][0], right[j][0], int(lag[i, j])) for i, j in zip(rows, cols)
            if j < len(right) and allowed[i, j]]


def pair_row(left, right, family, platform, orbit_pair):
    a, b = pd.Timestamp(left.event_time_utc), pd.Timestamp(right.event_time_utc)
    midpoint = a + (b - a) / 2
    same_year = a.year == b.year
    if left.direction == 'ASC' and right.direction == 'DESC':
        difference = 'ASC_minus_DESC'
    elif left.platform != right.platform:
        difference = f'{right.platform}_minus_{left.platform}'
    elif left.relative_orbit != right.relative_orbit:
        difference = f'T{int(right.relative_orbit):03d}_minus_T{int(left.relative_orbit):03d}'
    else:
        difference = 'later_minus_earlier'
    return {"pair_type": f"{left.direction}_{right.direction}", "family": family,
            "platform": platform, "domain_id": "archive_" + platform.replace("Sentinel-", "S"),
            "analysis_domain": "archive_domain", "analysis_branch": "baseline_revision",
            "orbit_pair_id": orbit_pair, "processing_semantics_id": "unknown",
            "left_index": int(left.event_array_index), "right_index": int(right.event_array_index),
            "left_event_id": left.name, "right_event_id": right.name,
            "left_time_utc": left.event_time_utc, "right_time_utc": right.event_time_utc,
            "left_relative_orbit": int(left.relative_orbit), "right_relative_orbit": int(right.relative_orbit),
            "left_platform": left.platform, "right_platform": right.platform,
            "left_source_product_id": "unknown", "right_source_product_id": "unknown",
            "left_pixel_burst_id": "unknown", "right_pixel_burst_id": "unknown",
            "signed_lag_seconds": int((b - a).total_seconds()),
            "lag_seconds": abs(int((b - a).total_seconds())),
            "same_year": same_year, "cross_year_pair": not same_year,
            "year": a.year if same_year else -1, "month": midpoint.month,
            "difference_direction": difference}


def pairing_checks(events, pairs):
    failures = []
    if pairs.pair_id.duplicated().any() or (pairs.left_event_id == pairs.right_event_id).any():
        failures.append("duplicate_pair_or_self_pair")
    for key, part in pairs.groupby(["domain_id", "pair_type", "family", "orbit_pair_id"]):
        if part.family.iloc[0] != "adjacent":
            endpoints = list(part.left_event_id) + list(part.right_event_id)
            if len(endpoints) != len(set(endpoints)):
                failures.append(f"endpoint_reuse:{key}")
    cross = pairs.family.isin(['cross', 'same_direction_cross', 'cross_platform'])
    if not (pairs.loc[cross, "lag_seconds"] <= 48 * 3600).all():
        failures.append("cross_lag")
    within = pairs.family.isin(['adjacent', 'nonshared_phase0', 'nonshared_phase1'])
    if not (pairs.loc[within, "signed_lag_seconds"] > 0).all():
        failures.append("within_direction")
    for family, low, high in [('aux_2_4d', 2, 4), ('aux_4_6d', 4, 6)]:
        lag = pairs.loc[pairs.family.eq(family), 'lag_seconds']
        if not ((lag > low*86400) & (lag <= high*86400)).all():
            failures.append(f'auxiliary_lag:{family}')
    for key, part in pairs[pairs.family.str.startswith('aux_').astype(bool)].groupby(['platform', 'pair_type', 'orbit_pair_id']):
        endpoints = list(part.left_event_id)+list(part.right_event_id)
        if len(endpoints) != len(set(endpoints)):
            failures.append(f'auxiliary_endpoint_reuse:{key}')
    annual = pairs[pairs.same_year.astype(bool)]
    for year in YEARS:
        train = annual[annual.year != year]
        if ((pd.to_datetime(train.left_time_utc, utc=True).dt.year == year) |
                (pd.to_datetime(train.right_time_utc, utc=True).dt.year == year)).any():
            failures.append(f"heldout_endpoint_leakage:{year}")
    return {"passed": not failures, "failures": failures, "events": len(events),
            "pairs": len(pairs), "cross_year_pairs": int(pairs.cross_year_pair.sum()),
            "identity_confirmed_domain_events": 0,
            "identity_limitation": "Historical processing versions and pixel burst owner are unknown; verified platform/orbit does not repair this."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("experiments/q1-radiometry-baseline-20261114-f/P2"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    out = args.output if args.output.is_absolute() else root / args.output
    out.mkdir(parents=True, exist_ok=True)
    shared = root / "experiments/stage3-20261110-d/shared"
    events = pd.read_csv(shared / "event_array_map.csv")
    lag_rows = []
    for key, part in events.groupby(["platform", "direction", "relative_orbit"]):
        timestamps = pd.to_datetime(part.event_time_utc, utc=True).sort_values().astype("datetime64[ns, UTC]").astype("int64").to_numpy() // 10**9
        lag = np.diff(timestamps)
        near = lag[(lag > 11 * 86400) & (lag < 13 * 86400)]
        for deviation, count in zip(*np.unique(near - 12 * 86400, return_counts=True)):
            lag_rows.append({"platform": key[0], "direction": key[1], "relative_orbit": key[2],
                             "nominal_lag_days": 12, "deviation_seconds": int(deviation), "count": int(count)})
    deviations = pd.DataFrame(lag_rows)
    deviations.to_csv(out / "lag_metadata_audit.csv", index=False)
    tolerance = int(deviations.deviation_seconds.abs().max())
    assert tolerance == 2
    pairs = build_pairs(events, tolerance)
    pairs.to_parquet(out / "pairs.parquet", index=False)
    pairs.to_csv(out / "pairs.csv", index=False)
    checks = pairing_checks(events, pairs)
    protocol = {"analysis_branch": "baseline_revision", "within_nominal_seconds": 12 * 86400,
                "within_tolerance_seconds": tolerance, "tolerance_basis": "Maximum absolute timestamp deviation among same-platform same-orbit adjacent metadata intervals between 11 and 13 days, before response read.",
                "strict_12_day_excluded_edges": int(deviations.loc[deviations.deviation_seconds > 0, "count"].sum()),
                "cross_max_seconds": 48 * 3600, "pair_counts": pairs.groupby(["domain_id", "pair_type", "family"]).size().to_dict(),
                "years": YEARS.tolist(), "min_annual_pairs": 2, "min_years": 3,
                "strong_annual_pairs": 6, "strong_quarters": 3,
                "source_hashes": {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                                  for p in [Path(__file__), Path(__file__).with_name("q1_statistics.py"), shared / "event_array_map.csv"]},
                "environment": {"python": sys.version, "executable": sys.executable,
                                **{package: importlib.metadata.version(package) for package in ("numpy", "pandas", "scipy")}}}
    protocol["pair_counts"] = {"/".join(k): int(v) for k, v in protocol["pair_counts"].items()}
    (out / "pairing_protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    assert checks["passed"], checks
    run_points(shared, events, pairs, out, checks)


def run_points(shared, events, pairs, out, checks):
    points = pd.read_csv(shared / "e1_mapping.csv")
    pixels = points.shared_pixel_index.to_numpy(int)
    valid = np.asarray(np.load(shared / "event_main_valid.npy", mmap_mode="r")[:, pixels], bool)
    summaries, annual_rows, parity, graph_rows = [], [], [], []
    weights = points.Nh.to_numpy(float) / points.nh.to_numpy(float)
    for pol in ("VV", "VH"):
        values = np.asarray(np.load(shared / f"event_{pol.lower()}_db.npy", mmap_mode="r")[:, pixels], np.float64) / 2.
        for key, part in pairs.groupby(["domain_id", "pair_type", "family"]):
            tags = dict(zip(("domain_id", "pair_type", "family"), key), polarization=pol)
            moments = accumulate_pairs(values, valid, part)
            metrics = metrics_from_moments(moments["total"])
            stem = "_".join((*key, pol))
            np.savez_compressed(out / f"{stem}_moments.npz", **{f"{scope}_{name}": array for scope, data in moments.items() for name, array in data.items()})
            frame = pd.DataFrame({"point_id": points.point_id, **metrics})
            frame.to_parquet(out / f"{stem}_metrics.parquet", index=False)
            for metric, value in metrics.items():
                keep = np.isfinite(value) & (metrics["n_pairs"] >= 2)
                summaries.append({**tags, "metric": metric, "n_points": int(keep.sum()),
                                  "weighted_mean": float(np.average(value[keep], weights=weights[keep])) if keep.any() else None})
            temporal = temporal_summary(moments["annual"], moments["monthly"])
            if key[1] == "ASC_DESC":
                np.savez_compressed(out / f"{stem}_temporal.npz", **temporal)
                parity.append({**tags, **direct_loyo_check(values, valid, part, temporal)})
            for yi, year in enumerate(YEARS):
                keep = temporal["annual_qualified"][yi]
                fold = temporal["loyo_eligible"][yi]
                annual_rows.append({**tags, "year": int(year), "n_points": int(keep.sum()),
                                    "n_pairs": int(moments["annual"]["n"][yi].sum()),
                                    "weighted_mean_diff": float(np.average(temporal["annual_mean_diff"][yi, keep], weights=weights[keep])) if keep.any() else None,
                                    "loyo_points": int(fold.sum()), "loyo_positive_points": int((temporal["loyo_G"][yi] > 0).sum()),
                                    "weighted_mean_G": float(np.average(temporal["loyo_G"][yi, fold], weights=weights[fold])) if fold.any() else None})
            if key[2] == "adjacent":
                graph_rows.extend(graph_diagnostics(values, valid, part, points.point_id, tags))
    pd.DataFrame(summaries).to_csv(out / "point_metric_summary.csv", index=False)
    pd.DataFrame(annual_rows).to_csv(out / "annual_support.csv", index=False)
    pd.DataFrame(parity).to_csv(out / "loyo_direct_parity.csv", index=False)
    pd.DataFrame(graph_rows).to_csv(out / "pair_graph_diagnostics.csv", index=False)
    simulation = zero_effect_simulation(events, pairs, valid, out)
    checks.update(point_count=len(points), direct_loyo_checks=parity,
                  max_telescope_residual=max(abs(row["residual"]) for row in graph_rows),
                  simulation=simulation, completed="P2_real_points_and_graph_diagnostics")
    checks["passed"] = bool(checks["passed"] and all(row["max_absolute_error"] < 1e-10 for row in parity)
                            and checks["max_telescope_residual"] < 1e-10)
    (out / "ACCEPTANCE.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
    print(json.dumps(checks, indent=2), flush=True)


def direct_loyo_check(values, valid, pairs, result):
    li, ri = pairs.left_index.to_numpy(int), pairs.right_index.to_numpy(int)
    delta = values[li] - values[ri]
    keep = valid[li] & valid[ri] & np.isfinite(delta)
    maximum, comparisons = 0., 0
    # This deliberately computes direct residuals rather than reusing moments.
    for pixel in range(values.shape[1]):
        years = YEARS[result["annual_qualified"][:, pixel]]
        if len(years) < 3:
            continue
        for year in years:
            train = keep[:, pixel] & pairs.same_year.to_numpy() & pairs.year.isin(years[years != year]).to_numpy()
            test = keep[:, pixel] & pairs.same_year.to_numpy() & pairs.year.eq(year).to_numpy()
            offset = delta[train, pixel].mean()
            raw = np.sqrt(np.mean(delta[test, pixel] ** 2))
            adjusted = np.sqrt(np.mean((delta[test, pixel] - offset) ** 2))
            yi = int(year - YEARS[0])
            differences = [abs(raw - result["loyo_R0"][yi, pixel]),
                           abs(adjusted - result["loyo_R1"][yi, pixel]),
                           abs(raw - adjusted - result["loyo_G"][yi, pixel])]
            maximum = max(maximum, *differences)
            comparisons += 1
    return {"fold_comparisons": comparisons, "max_absolute_error": maximum}


def graph_diagnostics(values, valid, pairs, point_ids, tags):
    rows = []
    for pixel, point_id in enumerate(point_ids):
        edges = [(int(p.left_index), int(p.right_index)) for p in pairs.itertuples()
                 if valid[p.left_index, pixel] and valid[p.right_index, pixel]]
        outgoing, incoming = dict(edges), {right: left for left, right in edges}
        starts = sorted(set(outgoing) - set(incoming))
        boundary = 0.
        for start in starts:
            end = start
            while end in outgoing:
                end = outgoing[end]
            boundary += values[end, pixel] - values[start, pixel]
        total = sum(values[right, pixel] - values[left, pixel] for left, right in edges)
        endpoints = [index for edge in edges for index in edge]
        rows.append({**tags, "point_id": point_id, "observations": len(set(endpoints)), "edges": len(edges),
                     "endpoint_reuses": len(endpoints) - len(set(endpoints)), "components": len(starts),
                     "edge_sum": total, "boundary_sum": boundary, "residual": total - boundary})
    return rows


def zero_effect_simulation(events, pairs, valid, out):
    rng = np.random.Generator(np.random.PCG64(20261114))
    noise = rng.normal(size=(1000, len(events)))
    rows = []
    for key, part in pairs[pairs.family.isin(["adjacent", "nonshared_phase0"])].groupby(["domain_id", "pair_type", "family"]):
        li, ri = part.left_index.to_numpy(int), part.right_index.to_numpy(int)
        delta = noise[:, ri] - noise[:, li]
        edge_valid = valid[li] & valid[ri]
        patterns, counts = np.unique(edge_valid.T, axis=0, return_counts=True)
        for pattern_index, (pattern, count) in enumerate(zip(patterns, counts)):
            n = int(pattern.sum())
            if n < 2:
                continue
            selected = delta[:, pattern]
            means = selected.mean(axis=1)
            mae = np.abs(selected).mean(axis=1)
            t = means / (selected.std(axis=1, ddof=1) / np.sqrt(n))
            rows.append({"domain_id": key[0], "pair_type": key[1], "family": key[2],
                         "validity_pattern": pattern_index, "n_points": int(count), "n_edges": n,
                         "mean_bias": float(means.mean()), "sd_bias": float(means.std(ddof=1)),
                         "mean_mae": float(mae.mean()), "mean_abs_T": float(np.abs(t).mean()),
                         "sd_T": float(t.std(ddof=1)), "repetitions": 1000,
                         "polarization_mask": "VV_VH_joint_frozen_main_valid"})
    pd.DataFrame(rows).to_csv(out / "zero_effect_simulation.csv", index=False)
    return {"seed": 20261114, "repetitions": 1000, "validity_pattern_rows": len(rows),
            "polarization_masks_identical": True, "noise_model": "independent N(0,1 dB^2) observation noise"}


if __name__ == "__main__":
    main()
