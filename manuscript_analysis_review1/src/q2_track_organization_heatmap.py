"""Compact four-panel Q2 heatmaps with unchanged summary values."""
from pathlib import Path
import argparse
import hashlib
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, Normalize, to_rgb
from matplotlib.patches import Rectangle
import numpy as np
import pandas as pd

RUN = Path(__file__).resolve().parents[1] / "experiments/q2-heatmap-context-20261129"
CLASSES = ["Paddy", "Paramo", "Native forest", "Soybean", "Maize", "Teak", "Oil Palm", "Banana"]
CLASS_LABELS = ["Paddy rice", "Alpine plant", "Native forest", "Soybean", "Maize", "Teak", "Oil palm", "Banana"]
LEFT_COLUMNS = [("17MPU", "vv"), ("17MPU", "vh"), ("17MQV", "vv"), ("17MQV", "vh")]
RIGHT_ROWS = [("Native forest", "vv"), ("Native forest", "vh"), ("Paramo", "vv"), ("Paramo", "vh")]
COMBOS = ["A18+A120", "D40+D142", "A120+D40", "A120+D142", "A18+D40", "A18+D142", "A18+A120+D40+D142"]
COMBO_LABELS = ["A18\n+A120", "D40\n+D142", "A120\n+D40", "A120\n+D142", "A18\n+D40", "A18\n+D142", "All\nfour"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=RUN / "q2_track_organization.csv")
    parser.add_argument("--out", type=Path, default=RUN / "publication")
    args = parser.parse_args()
    data = pd.read_csv(args.data)
    args.out.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.family": ["Arial", "DejaVu Sans"], "font.size": 7,
        "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
        "axes.linewidth": 0.5, "text.color": "#29343a",
        "xtick.color": "#29343a", "ytick.color": "#29343a",
        "mathtext.fontset": "dejavusans",
    })
    fig = plt.figure(figsize=(7.48, 4.41))
    grid = fig.add_gridspec(
        2, 2, width_ratios=[4.0, 7.1], left=0.135, right=0.89,
        top=0.865, bottom=0.125, wspace=0.42, hspace=0.27,
    )
    settings = {
        "D": ("Inter-annual change", (0.38, 0.72), "#56B4E9",
              r"Mean $|\delta D|$ (dB)", [0.4, 0.5, 0.6, 0.7]),
        "R": ("Intra-annual variability", (0.60, 1.25), "#E69F00",
              r"Mean $|\delta R|$ (dB)", [0.6, 0.8, 1.0, 1.2]),
    }
    plotted = []
    for row, metric in enumerate(["D", "R"]):
        title, limits, base, bar_label, bar_ticks = settings[metric]
        colors = [1 - fraction * (1 - np.array(to_rgb(base))) for fraction in [0.10, 0.78]]
        cmap = LinearSegmentedColormap.from_list(f"soft_{metric}", colors)
        cmap.set_bad("#f0f2f3")
        norm = Normalize(*limits)
        subset = data[data.metric == metric]
        left, right = np.full((8, 4), np.nan), np.full((4, 7), np.nan)
        for column, (tile, role) in enumerate(LEFT_COLUMNS):
            values = subset[(subset.combination == "A18+D40") &
                            (subset.tile == tile) & (subset.role == role)]
            left[:, column] = values.set_index("class_name").reindex(CLASSES).mean_abs
            for i, cls in enumerate(CLASSES):
                plotted.append(dict(panel="ac"[row], tile=tile, role=role,
                                    combination="A18+D40", class_name=cls,
                                    metric=metric, mean_abs=left[i, column]))
        for i, (cls, role) in enumerate(RIGHT_ROWS):
            values = subset[(subset.tile == "17MQV") &
                            (subset.class_name == cls) & (subset.role == role)]
            right[i, :] = values.set_index("combination").reindex(COMBOS).mean_abs
            for column, combination in enumerate(COMBOS):
                plotted.append(dict(panel="bd"[row], tile="17MQV", role=role,
                                    combination=combination, class_name=cls,
                                    metric=metric, mean_abs=right[i, column]))

        ax_left, ax_right = fig.add_subplot(grid[row, 0]), fig.add_subplot(grid[row, 1])
        mesh = draw_heatmap(ax_left, left, cmap, norm, ["VV", "VH", "VV", "VH"], CLASS_LABELS)
        draw_heatmap(ax_right, right, cmap, norm, COMBO_LABELS, ["VV", "VH", "VV", "VH"])
        ax_left.axvline(2, color="#929da2", lw=0.55)
        ax_right.axhline(2, color="#929da2", lw=0.55)
        for boundary in [2, 6]:
            ax_right.axvline(boundary, color="#929da2", lw=0.55)
        for y, label in [(1, "Native forest"), (3, "Alpine plant")]:
            ax_right.text(-0.57, y, label, ha="right", va="center", fontsize=6.8)
        # The two outlines locate the coverage example discussed in the text.
        ax_right.add_patch(Rectangle((0.04, 0.06), 0.92, 0.88, fill=False,
                                    edgecolor="#46545b", linewidth=0.65))
        ax_left.set_title(f"({'ac'[row]})  {title}", loc="left", fontsize=7.7,
                          fontweight="bold", pad=6)
        ax_right.set_title(f"({'bd'[row]})", loc="left", fontsize=7.7,
                           fontweight="bold", pad=6)
        if row == 0:
            for ax, heading in [(ax_left, "Classes · A18+D40"),
                                (ax_right, "Track combinations · 17MQV")]:
                fig.text(ax.get_position().x0, 0.946, heading, fontsize=8.2, fontweight="bold")
                ax.tick_params(axis="x", labelbottom=False)
        else:
            for x, tile in [(0.25, "17MPU"), (0.75, "17MQV")]:
                ax_left.text(x, -0.165, tile, transform=ax_left.transAxes,
                             ha="center", va="top", fontsize=6.8)
        pos = ax_right.get_position()
        cax = fig.add_axes([0.911, pos.y0, 0.010, pos.height])
        bar = fig.colorbar(mesh, cax=cax, ticks=bar_ticks)
        bar.solids.set_rasterized(False)
        bar.set_label(bar_label, fontsize=7, labelpad=4)
        bar.ax.tick_params(labelsize=6.4, length=2, width=0.4, pad=2)
        bar.outline.set_linewidth(0.4)

    values = pd.DataFrame(plotted)
    values.to_csv(args.out / "plotted_values.csv", index=False)
    fig.savefig(args.out / "q2_track_organization_heatmap.png", dpi=300,
                bbox_inches="tight", pad_inches=0.04)
    fig.savefig(args.out / "q2_track_organization_heatmap.pdf", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(args.out / "q2_track_organization_heatmap.svg", bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    receipt = {
        "input_sha256": hashlib.sha256(args.data.read_bytes()).hexdigest(),
        "displayed_cells": len(values), "finite_cells": int(values.mean_abs.notna().sum()),
        "color_limits": {metric: list(config[1]) for metric, config in settings.items()},
        "color_scales": "Independent D/R scales; both have nonzero minima.",
        "palette_bases": {metric: config[2] for metric, config in settings.items()},
        "white_mix_base_fractions": [0.10, 0.78],
        "case_outlines": {"panels": ["b", "d"], "tile": "17MQV", "class_name": "Native forest",
                          "role": "vv", "combination": "A18+A120"},
        "figure_size_mm": [189.992, 112.014], "png_dpi": 300,
        "missing_cells": "Preserved as grey cells with dashes.",
        "adopted_manuscript_figure_modified": False,
    }
    (args.out / "plot_receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(f"Saved {receipt['finite_cells']} valid cells to {args.out}")


def draw_heatmap(ax, values, cmap, norm, xlabels, ylabels):
    mesh = ax.pcolormesh(np.ma.masked_invalid(values), cmap=cmap, norm=norm,
                        edgecolors="white", linewidth=0.6, rasterized=False)
    rows, columns = values.shape
    ax.set(xlim=(0, columns), ylim=(rows, 0), xticks=np.arange(columns) + 0.5,
           yticks=np.arange(rows) + 0.5)
    ax.set_xticklabels(xlabels, fontsize=6.6)
    ax.set_yticklabels(ylabels, fontsize=6.8)
    ax.tick_params(length=0, pad=3)
    for spine in ax.spines.values():
        spine.set_visible(False)
    for row in range(rows):
        for column in range(columns):
            value = values[row, column]
            ax.text(column + 0.5, row + 0.5, f"{value:.2f}" if np.isfinite(value) else "–",
                    ha="center", va="center", fontsize=7.1, color="#29343a")
    return mesh


if __name__ == "__main__":
    main()
