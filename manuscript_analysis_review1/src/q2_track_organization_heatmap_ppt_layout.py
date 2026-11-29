"""Redraw the author's edited Figure 9 layout using the frozen scientific CSV."""
from pathlib import Path
import argparse
import hashlib
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, Normalize
import pandas as pd

from q2_track_organization_heatmap import (
    CLASSES, CLASS_LABELS, LEFT_COLUMNS, RIGHT_ROWS,
    COMBOS, COMBO_LABELS, draw_heatmap,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out, source = args.out, args.data
    data = pd.read_csv(source)
    out.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": ["Arial", "DejaVu Sans"], "font.size": 7,
                         "text.color": "#29343a", "xtick.color": "#29343a", "ytick.color": "#29343a",
                         "pdf.fonttype": 42, "svg.fonttype": "none", "mathtext.fontset": "dejavusans"})
    # Positions are measured in points from the author's saved PowerPoint slide.
    width, height = 989.625, 591.375
    fig = plt.figure(figsize=(width/144, height/144))
    records = []
    for row, (metric, title, limits, palette, ticks) in enumerate([
        ("D", "Inter-annual change", (0.38, 0.72), ["#F5FBFF", "#E5F6FF", "#9CD7F5"], [0.4, 0.5, 0.6, 0.7]),
        ("R", "Intra-annual variability", (0.60, 1.25), ["#FFF8EE", "#FFEFDB", "#FEAD5C"], [0.6, 0.8, 1.0, 1.2]),
    ]):
        top, panel_height = [21.11181, 240.248][row], 207.0174
        cmap = LinearSegmentedColormap.from_list(metric, palette)
        cmap.set_bad("#f0f2f3")
        norm = Normalize(*limits)
        axes = []
        for side, (left, panel_width) in enumerate([(87.51, 242.1936), (401.96, 429.89)]):
            ax = fig.add_axes([left/width, 1-(top+panel_height)/height, panel_width/width, panel_height/height])
            axes.append(ax)
            if side == 0:
                keys = [(tile, role, "A18+D40", cls, metric)
                        for cls in CLASSES for tile, role in LEFT_COLUMNS]
                shape, xlabels, ylabels = (8, 4), ["VV", "VH", "VV", "VH"], CLASS_LABELS
            else:
                keys = [("17MQV", role, combo, cls, metric)
                        for cls, role in RIGHT_ROWS for combo in COMBOS]
                shape, xlabels, ylabels = (4, 7), COMBO_LABELS, ["VV", "VH", "VV", "VH"]
            selected = data.set_index(["tile", "role", "combination", "class_name", "metric"]).reindex(keys)
            values = selected.mean_abs.to_numpy().reshape(shape)
            letter = ["ac", "bd"][side][row]
            records.extend(dict(panel=letter, tile=k[0], role=k[1], combination=k[2], class_name=k[3],
                                metric=k[4], mean_abs=v) for k, v in zip(keys, values.flat))
            mesh = draw_heatmap(ax, values, cmap, norm, xlabels, ylabels)
            mesh.set_edgecolor("#BBC3C9")
            mesh.set_linewidth(0.4)
            if row == 0:
                ax.tick_params(axis="x", labelbottom=False)
            ax.axvline(2, color="#929da2", lw=0.55)
        ax_left, ax_right = axes
        ax_right.tick_params(axis="y", pad=2)
        ax_right.axvline(6, color="#929da2", lw=0.55)
        ax_right.axhline(2, color="#929da2", lw=0.55)
        for y, label in [(1, "Native forest"), (3, "Alpine plant")]:
            ax_right.text(-0.62, y, label, ha="center", va="center", rotation=90, fontsize=6.8)
        if row == 1:
            ax_left.tick_params(axis="x", pad=2)
            for x, tile in [(0.25, "17MPU"), (0.75, "17MQV")]:
                ax_left.text(x, -0.105, tile, transform=ax_left.transAxes, ha="center", va="top", fontsize=6.8)
        mark_y = top - 5.1 if row == 0 else top + panel_height + 8
        for x, letter in [(61.41, "ac"[row]), (379.73, "bd"[row])]:
            fig.text(x/width, 1-mark_y/height, f"({letter})", fontsize=7.7, weight="bold", va="center")
        bar_height = panel_height * 0.90
        bar_top = top + (panel_height-bar_height)/2
        cax = fig.add_axes([854.469/width, 1-(bar_top+bar_height)/height, 10.7713/width, bar_height/height])
        bar = fig.colorbar(mesh, cax=cax, ticks=ticks)
        bar.solids.set_rasterized(False)
        bar.ax.tick_params(labelsize=6.4, length=2, width=0.4, pad=2)
        bar.outline.set_linewidth(0.4)
        center = cax.get_position().y0 + cax.get_position().height/2
        fig.text(906/width, center, title, rotation=90, rotation_mode="anchor", ha="center", va="center", fontsize=7, weight="bold")
        fig.text(923/width, center, rf"Mean $|\delta {metric}|$ (dB)", rotation=90,
                 rotation_mode="anchor", ha="center", va="center", fontsize=7)
    plotted = pd.DataFrame(records)
    plotted.to_csv(out / "plotted_values.csv", index=False)
    for ext in ["pdf", "svg", "png"]:
        fig.savefig(out / f"Figure9_python_ppt_layout.{ext}", dpi=300, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    (out / "redraw_receipt.json").write_text(json.dumps({"data_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "layout_version": "ppt_layout_v8",
        "valid_cells": int(plotted.mean_abs.notna().sum()),
        "missing_cells": int(plotted.mean_abs.isna().sum()),
        "palette_reference": "Figure 4: #E5F6FF pale blue, #FFEFDB cream, #FEAD5C warm orange",
        "colorbar_height_fraction": 0.90, "colorbar_titles_centered": True,
        "lower_panel_marks": "lower-left",
        "cell_borders": {"color": "#BBC3C9", "width_pt": 0.4},
        "case_outline": None,
        "manuscript_modified": False}, indent=2), encoding="utf-8")
    print(out / "Figure9_python_ppt_layout.pdf")


if __name__ == "__main__":
    main()
