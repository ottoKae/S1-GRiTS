"""Render Q1 overlap Results from accepted summaries, without recomputing SAR data."""
from pathlib import Path
import hashlib
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = ROOT / "experiments"
OUT = EXPERIMENTS / "results-q1-q2-update-20261126/q1"
MANUSCRIPT = ROOT / "Latex_GSRS_S1_GRiTS_202611_ottoKae_R1"
ARMS = ["FIRST", "MEAN", "LOOKS"]
COLORS = {"FIRST": "#10147C", "MEAN": "#D55E00", "LOOKS": "#009E73", "CENTER": "#CC79A7"}
CONDITIONS = ["set_same_source_same", "set_changed_source_same", "set_changed_source_changed"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (MANUSCRIPT / "tables").mkdir(exist_ok=True)
    (MANUSCRIPT / "figs").mkdir(exist_ok=True)
    closeout = EXPERIMENTS / "q1-source-closeout-20261125/results"
    events = EXPERIMENTS / "q3-official-temporal-20261123/combined"
    inputs = [closeout / name for name in [
        "source_condition_summary.csv", "source_A_contributions.csv", "fixed_common_summary.csv",
        "fixed_support_summary.csv", "fixed_event_support.csv", "acceptance.json"]]
    inputs += [events / name for name in ["numerical.csv", "coverage.csv", "weight_increment.csv", "events.csv", "acceptance.json"]]
    prior = EXPERIMENTS / "explore-q1-fusion-20261124/results"
    inputs += [prior / "q1_summary.csv", prior / "acceptance.json"]
    assert json.loads(inputs[5].read_text())["passed"]
    assert json.loads(inputs[10].read_text())["passed"]
    assert json.loads(inputs[12].read_text())["common_pair_support_identical"]
    source, contributions, common, support, event_support = [pd.read_csv(p) for p in inputs[:5]]
    numerical, coverage, weights, inventory = [pd.read_csv(p) for p in inputs[6:10]]
    cross = pd.read_csv(inputs[11])
    cross = cross.loc[cross.family.isin(["cross", "aux_4_6d"]) & cross.stratum.eq("reference_overlap")].copy()
    assert cross.groupby(["pair", "role"])[["eligible_points", "point_pairs"]].nunique().eq(1).all().all()
    source = source.loc[source.pair.eq("ALL_WITHIN") & source.stratum.eq("overlap")].copy()
    contributions = contributions.loc[contributions.pair.eq("ALL_WITHIN") & contributions.stratum.eq("overlap")].copy()
    common = common.loc[common.pair.eq("ALL_WITHIN") & common.stratum.eq("overlap")].copy()
    support = support.loc[support.pair.eq("ALL_WITHIN")].set_index("stratum")
    events_by_stratum = event_support.groupby("stratum")[["original_events", "fixed_events"]].sum()
    support = support.join(events_by_stratum)
    for role in ["vv", "vh"]:
        baseline = source.loc[source.role.eq(role) & source.condition.eq("all")].set_index("arm")
        for arm in ["MEAN", "LOOKS"]:
            terms = contributions.loc[contributions.role.eq(role) & contributions.arm.eq(arm)]
            np.testing.assert_allclose(terms.contribution_db.sum(), baseline.loc[arm, "mean_abs_diff"] - baseline.loc["FIRST", "mean_abs_diff"], atol=1e-12)
            assert terms.point_pairs.sum() == baseline.loc[arm, "metric_point_pairs"]
        fixed = common.loc[common.role.eq(role)].set_index("arm")
        np.testing.assert_array_equal(fixed.loc["FIRST", ["mean_diff", "mean_abs_diff", "SD_delta"]], fixed.loc["FIXED", ["mean_diff", "mean_abs_diff", "SD_delta"]])
    assert len(inventory) == 12 and inventory.products.sum() == 138
    assert numerical.groupby(["event", "band"]).common_overlap_pixels.nunique().eq(1).all()
    first_valid = coverage.loc[coverage.strategy.eq("B")].set_index(["event", "band"]).valid_pixels
    coverage["loss_pct"] = [100 * r.lost_from_B / first_valid.loc[(r.event, r.band)] for r in coverage.itertuples()]
    for metric in ["events", "pairs", "eligible_point_years"]:
        support[metric + "_loss_pct"] = 100 * (1 - support["fixed_" + metric] / support["original_" + metric])
    source.to_csv(OUT / "source_condition_metrics.csv", index=False)
    common.to_csv(OUT / "fixed_common_metrics.csv", index=False)
    contributions.to_csv(OUT / "additive_A_contributions.csv", index=False)
    support.to_csv(OUT / "fixed_support.csv")
    numerical.merge(coverage[["event", "band", "strategy", "lost_from_B", "loss_pct"]], on=["event", "band", "strategy"], validate="one_to_one").to_csv(OUT / "single_event_metrics.csv", index=False)
    cross.to_csv(OUT / "cross_track_metrics.csv", index=False)
    write_tables(source, numerical, coverage, inventory, cross)
    plot_results(source, support, numerical)
    findings = {"source_sha256": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}}
    findings["support"] = support.loc[["overlap", "single_near", "single_far"]].reset_index().to_dict(orient="records")
    findings["mean_A_reduction_pct"] = {}
    findings["stable_set_contribution_pct"] = {}
    for role in ["vv", "vh"]:
        base = source.loc[source.role.eq(role) & source.condition.eq("all")].set_index("arm")
        findings["mean_A_reduction_pct"][role] = 100 * (1 - base.loc["MEAN", "mean_abs_diff"] / base.loc["FIRST", "mean_abs_diff"])
        part = contributions.loc[contributions.role.eq(role) & contributions.arm.eq("MEAN")].set_index("condition").contribution_db
        findings["stable_set_contribution_pct"][role] = 100 * part.loc[CONDITIONS[0]] / part.sum()
    findings["single_event_ranges"] = numerical.groupby(["band", "strategy"])[["mean_abs_db", "p95_abs_db"]].agg(["min", "max"]).to_json()
    findings["center_coverage_loss_pct"] = coverage.loc[coverage.strategy.eq("CENTER"), "loss_pct"].agg(["min", "max"]).to_dict()
    findings["looks_lost_pixels_per_event_band"] = coverage.loc[coverage.strategy.eq("LOOKS"), "lost_from_B"].agg(["min", "max"]).to_dict()
    findings["looks_minus_mean_p95_max_db"] = float(weights.p95_abs_db.max())
    findings["looks_minus_mean_max_abs_db"] = float(weights.max_abs_db.max())
    findings["accepted"] = True
    (OUT / "evidence.json").write_text(json.dumps(findings, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(OUT), "mean_A_reduction_pct": findings["mean_A_reduction_pct"], "stable_set_contribution_pct": findings["stable_set_contribution_pct"]}, indent=2))


def revised(text):
    return r"\revised{" + str(text) + "}"


def table_file(name, label, caption, columns, rows, note):
    text = "\n".join([
        "% Generated by src/write_q1_burst_fusion_results.py; edit the source.",
        r"\begin{table*}[!htbp]", r"\centering",
        *([r"\begin{threeparttable}"] if note else []),
        r"\caption{" + revised(caption) + "}", r"\label{" + label + "}",
        r"\fontsize{9}{10.5}\selectfont", r"\setlength{\tabcolsep}{3pt}",
        r"\renewcommand{\arraystretch}{1.12}",
        r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}" + columns + "@{}}",
        r"\toprule", *rows, r"\bottomrule", r"\end{tabular*}",
        *([r"\begin{tablenotes}[flushleft]", r"\item " + note,
           r"\end{tablenotes}", r"\end{threeparttable}"] if note else []),
        r"\end{table*}", ""])
    (OUT / name).write_text(text, encoding="utf-8")
    (MANUSCRIPT / "tables" / name).write_text(text, encoding="utf-8")


def write_tables(source, numerical, coverage, inventory, cross):
    data = source.loc[source.condition.eq("all")]
    rows = [r" & \multicolumn{2}{c}{Difference from FIRST} & \multicolumn{4}{c}{Within-track 12-day differences} \\",
            r"\cmidrule(lr){2-3}\cmidrule(l){4-7}",
            " & ".join(["Strategy", "VV", "VH", r"$A_{\Delta}$, VV", r"$A_{\Delta}$, VH", r"$\sigma_{\Delta}$, VV", r"$\sigma_{\Delta}$, VH"]) + r" \\", r"\midrule"]
    for arm in ARMS:
        values = data.loc[data.arm.eq(arm)].set_index("role")
        differences = ["---", "---"]
        if arm != "FIRST":
            differences = []
            for band in ["VV", "VH"]:
                event_means = numerical.loc[numerical.strategy.eq(arm) & numerical.band.eq(band), "mean_abs_db"]
                differences.append(f"{event_means.min():.3f}--{event_means.max():.3f}")
        cells = [arm] + differences + [f"{values.loc[role, metric]:.3f}" for metric in ["mean_abs_diff", "SD_delta"] for role in ["vv", "vh"]]
        rows.append(" & ".join(cells) + r" \\")
    table_file("q1_burst_fusion.tex", "tab:q1_burst_fusion", "Effects of FIRST, MEAN, and LOOKS on backscatter values and within-track temporal differences in 17MQV (dB).", "lrrrrrr", rows, "")

    names = ["Stable set/source", "Changed set, same source", "Changed set/source"]
    rows = [" & ".join(["Source condition", "Pol.", "Records", "Pairs", "FIRST", "MEAN", "LOOKS"]) + r" \\", r"\midrule"]
    for condition, name in zip(CONDITIONS, names):
        for role in ["vv", "vh"]:
            d = source.loc[source.condition.eq(condition) & source.role.eq(role)].set_index("arm")
            cells = [name if role == "vv" else "", role.upper(), f"{int(d.loc['FIRST','eligible_points']):,}", f"{int(d.loc['FIRST','metric_point_pairs']):,}"]
            cells += [f"{d.loc[arm,'mean_abs_diff']:.3f} / {d.loc[arm,'SD_delta']:.3f}" for arm in ARMS]
            rows.append(" & ".join(cells) + r" \\")
    table_file("q1_burst_source_conditions.tex", "tab:q1_burst_source_conditions", "Within-track differences by changes in candidate bursts and the source selected by FIRST.", "llrrrrr", rows,
        r"Each strategy cell gives $A_{\Delta}/\sigma_{\Delta}$ in dB. Source conditions compare the two acquisitions of each 12-day pair. Records require at least two valid pairs within the indicated condition; records can occur in multiple rows. These conditional means use condition-specific support.")

    num = numerical.merge(inventory[["event", "track", "direction"]], on="event", validate="many_to_one")
    cov = coverage.merge(inventory[["event", "track", "direction"]], on="event", validate="many_to_one")
    rows = [" & ".join(["Track", "Pol.", "MEAN", "LOOKS", "CENTER", r"CENTER loss (\%)"]) + r" \\", r"\midrule"]
    for track, direction in [(18, "ASC"), (120, "ASC"), (40, "DESC"), (142, "DESC")]:
        for band in ["VV", "VH"]:
            d = num.loc[num.track.eq(track) & num.band.eq(band)]
            cells = [f"{direction} {track}" if band == "VV" else "", band]
            for arm in ["MEAN", "LOOKS", "CENTER"]:
                s = d.loc[d.strategy.eq(arm), "mean_abs_db"]
                cells.append(f"{s.min():.3f}--{s.max():.3f}")
            c = cov.loc[cov.track.eq(track) & cov.band.eq(band) & cov.strategy.eq("CENTER"), "loss_pct"]
            cells.append(f"{c.min():.2f}--{c.max():.2f}")
            rows.append(" & ".join(cells) + r" \\")
    table_file("q1_burst_single_events.tex", "tab:q1_burst_single_events", "Single-event numerical differences and coverage across the 12 acquisition events in 17MQV, January, March, and May 2026.", "llrrrr", rows,
        r"Strategy columns give the range of event-level mean absolute differences from FIRST (dB) across three dates per track, on overlap pixels valid in all four outputs. CENTER loss uses all valid FIRST pixels as its denominator. MEAN retained all FIRST pixels; LOOKS lost 0--22 pixels per event and polarization where weights were unavailable. Numerical differences are sensitivity measures, not errors against independent reference data.")

    rows = [" & ".join(["Track pair", "Pol.", "Points", "Pairs", "FIRST", "MEAN", "LOOKS"]) + r" \\", r"\midrule"]
    for pair, title in [("A018_D040", "ASC 18 / DESC 40"), ("A120_D142", "ASC 120 / DESC 142"), ("A018_A120", "ASC 18 / ASC 120"), ("D040_D142", "DESC 40 / DESC 142")]:
        for role in ["vv", "vh"]:
            d = cross.loc[cross.pair.eq(pair) & cross.role.eq(role)].set_index("arm")
            cells = [title if role == "vv" else "", role.upper(), f"{int(d.loc['FIRST','eligible_points']):,}", f"{int(d.loc['FIRST','point_pairs']):,}"]
            cells += [f"{d.loc[arm,'abs_mean_diff']:.3f}" for arm in ARMS]
            rows.append(" & ".join(cells) + r" \\")
    table_file("q1_burst_cross_track.tex", "tab:q1_burst_cross_track", "Cross-track mean-offset magnitudes after within-track burst selection or fusion, 17MQV, 2017--2025.", "llrrrrr", rows,
        r"Strategy columns give the mean of pixel-wise $|\mu_{\Delta}|$ in dB, with equal point weights. FIRST, MEAN, and LOOKS use identical valid pairs within each row. Opposite-direction pairs are at most two days apart; same-direction pairs are four to six days apart. Reference-overlap points were defined before inspecting strategy differences. Points and pairs overlap across comparison groups; the DESC 40 / DESC 142 comparison has only six eligible points. These samples differ from the full-tile Q1 comparisons.")


def plot_results(source, support, numerical):
    plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman"], "font.size": 9.5,
        "axes.titlesize": 10, "axes.labelsize": 9.5, "xtick.labelsize": 9, "ytick.labelsize": 9,
        "legend.fontsize": 9, "mathtext.fontset": "stix", "pdf.fonttype": 42, "ps.fonttype": 42})
    fig, axes = plt.subplots(2, 2, figsize=(7.05, 6.3))
    fig.subplots_adjust(left=.085, right=.985, bottom=.12, top=.94, wspace=.27, hspace=.58)
    ax = axes[0, 0]
    for pos, arm in enumerate(["MEAN", "LOOKS", "CENTER"]):
        for band, offset, marker in [("VV", -.13, "o"), ("VH", .13, "^")]:
            d = numerical.loc[numerical.strategy.eq(arm) & numerical.band.eq(band)].sort_values("event")
            ax.scatter(d.mean_abs_db, pos + offset + np.linspace(-.07, .07, len(d)), s=19, marker=marker,
                       c=COLORS[arm], edgecolors="white", linewidths=.3, zorder=3)
    ax.set(yticks=range(3), yticklabels=["MEAN", "LOOKS", "CENTER"], ylim=(2.45, -.45), xlim=(.75, 1.12),
           xlabel="Mean absolute difference from FIRST (dB)")
    ax.set_title("(a) Single-event numerical change", loc="left", fontweight="bold")
    ax.legend(handles=[Line2D([], [], color=".25", marker=m, linestyle="", label=b, markersize=4) for b, m in [("VV", "o"), ("VH", "^")]], loc="upper right", frameon=False, ncol=2, handlelength=.6, columnspacing=.8)
    ax.text(.03, .04, "12 events; 3 dates per track", transform=ax.transAxes, fontsize=9)
    labels = ["Stable set\nSame source", "Changed set\nSame source", "Changed set\nSwitched source"]
    for ax, role, letter in [(axes[0, 1], "vv", "b"), (axes[1, 0], "vh", "c")]:
        for i, arm in enumerate(ARMS):
            d = source.loc[source.role.eq(role) & source.arm.eq(arm)].set_index("condition").loc[CONDITIONS]
            ax.scatter(np.arange(3) + (i - 1) * .15, d.mean_abs_diff, c=COLORS[arm], marker=["s", "o", "^"][i], s=32, label=arm, zorder=3)
        ax.set(xticks=range(3), xticklabels=labels, ylim=(0, 2.55), xlim=(-.4, 2.4), ylabel=r"Mean $A_{\Delta}$ (dB)")
        ax.set_title(f"({letter}) {role.upper()}: 12-day differences", loc="left", fontweight="bold")
        counts = source.loc[source.role.eq(role) & source.arm.eq("FIRST")].set_index("condition").loc[CONDITIONS]
        for x, row in enumerate(counts.itertuples()):
            ax.text(x, .18, f"{row.eligible_points:,} / {row.metric_point_pairs:,}", ha="center", fontsize=9)
        if role == "vv":
            ax.legend(loc="upper center", ncol=3, frameon=False, handletextpad=.3, columnspacing=.6)
    ax = axes[1, 1]
    strata = ["overlap", "single_near", "single_far"]
    for i, (metric, name, color) in enumerate([("events", "Observations", "#10147C"), ("pairs", "Pairs", "#777777"), ("eligible_point_years", "Eligible years", "#AAB9D7")]):
        vals = support.loc[strata, metric + "_loss_pct"]
        bars = ax.bar(np.arange(3) + (i - 1) * .24, vals, width=.22, label=name, color=color, zorder=3)
        for bar in bars:
            ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + .8, f"{bar.get_height():.1f}", ha="center", fontsize=9, rotation=90)
    ax.set(xticks=range(3), xticklabels=["Overlap", "Single source\nnear overlap", "Single source\nfar from overlap"], ylim=(0, 48), ylabel="Support lost (%)")
    ax.set_title("(d) Support lost with a fixed burst", loc="left", fontweight="bold")
    ax.legend(loc="upper right", frameon=False, fontsize=9, handlelength=1, labelspacing=.3)
    for ax in axes.flat:
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="x" if ax is axes[0, 0] else "y", color=".9", linewidth=.5, zorder=0)
    for path in [OUT / "q1_burst_fusion.pdf", MANUSCRIPT / "figs/q1_burst_fusion.pdf"]:
        fig.savefig(path, metadata={"Title": "Burst selection, fusion, and source continuity", "Author": "S1-GRiTS"})
    fig.savefig(OUT / "q1_burst_fusion.png", dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    main()
