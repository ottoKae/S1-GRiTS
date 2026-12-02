"""Reproduce Figure 3 from frozen grids, burst identities and locator metadata."""

from pathlib import Path
import hashlib
import json
import subprocess
import sys
import os
import argparse

import fitz
import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap, to_rgba
import numpy as np
import pandas as pd
from rasterio.enums import MergeAlg
from rasterio.features import geometry_mask, rasterize
from rasterio.transform import from_bounds
from plot_burst_tiles_south_america import DATA, OUT as ORIGINAL, REFERENCE, format_axes, main as draw_upper


REVIEW = Path(os.environ.get('S1GRITS_REPLAY_ROOT', Path(__file__).resolve().parents[1]))
OUT = REVIEW / "experiments/figure3-track-overlay-20261126"
WARP = REVIEW / "experiments/warp-integrity-20261124-a"
PALETTE = ["#f2f2f2", "#B7D9EB", "#E69F00", "#009E73", "#CC79A7", "#D55E00"]
MM = 72 / 25.4


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--grid-data', type=Path, default=DATA, help='Directory containing the three frozen grid Parquet files')
    parser.add_argument('--upper-pdf', type=Path, help='Reuse a supplied upper panel instead of redrawing it')
    args = parser.parse_args()
    OUT = args.out
    OUT.mkdir(parents=True, exist_ok=True)
    reference = json.loads(REFERENCE.read_text(encoding='utf-8'))
    upper_pdf = args.upper_pdf
    if upper_pdf is None:
        fonts = reference['upper']['font_sizes_pt']
        draw_upper(output_dir=OUT / 'upper', font_size=fonts['general'],
                   tile_label_size=fonts['tile_labels'], panel_label_size=fonts['panel_labels'],
                   grid_data=args.grid_data)
        upper_pdf = OUT / 'upper/Figure-MA2-bursts-SouthAmerica-Ecuador.pdf'
    original = fitz.open(upper_pdf)
    width = original[0].rect.width / MM
    panel_gap = 2.5
    panel_width = (width - 6.5 - 26 - 3 * panel_gap) / 4
    height = panel_width + 8.3
    mgrs = gpd.read_parquet(args.grid_data / "mgrs.parquet").set_index("mgrs_tile_id")
    bursts = gpd.read_parquet(args.grid_data / "jpl_burst_geo.parquet")
    frozen = json.loads((WARP / "inputs.json").read_text())
    headers = json.loads((WARP / "evidence/headers.json").read_text())
    members = []
    for group in frozen["groups"]:
        for asset in group["assets"]:
            if asset["role"] == "VV":
                burst_id = asset["product_id"].split("_")[3]
                members.append({"tile": group["tile"], "event": group["event"],
                                "burst_id": burst_id, "track": int(burst_id[1:4]),
                                "native_crs": headers[asset["native_path"]]["crs"],
                                "product_id": asset["product_id"]})
    members = pd.DataFrame(members)
    assert members.groupby("tile").size().to_dict() == {"17MPU": 33, "17MQV": 46}
    assert not members.duplicated(["tile", "burst_id"]).any()
    sources = gpd.GeoDataFrame(members.merge(bursts, left_on="burst_id", right_on="jpl_burst_id",
                                            validate="many_to_one", how="left"), crs=4326)
    assert sources.geometry.notna().all() and sources.is_valid.all()
    members.to_csv(OUT / "burst_members.csv", index=False)

    plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"],
                         "font.size": 10, "axes.unicode_minus": False, "pdf.fonttype": 42,
                         "svg.fonttype": "none", "savefig.dpi": 300})
    fig = plt.figure(figsize=(width / 25.4, height / 25.4), facecolor="white")
    colours = [to_rgba(colour) for colour in PALETTE]
    cmap = ListedColormap(colours)
    norm = BoundaryNorm(np.arange(-.5, 6), 6)
    specs = [("17MPU", [18], "d"), ("17MPU", [40], "e"),
             ("17MQV", [18, 120], "f"), ("17MQV", [40, 142], "g")]
    panels, axes = [], []
    for i, (tile, tracks, letter) in enumerate(specs):
        left = 6.5 + i * (panel_width + panel_gap)
        ax = fig.add_axes([left / width, 8 / height, panel_width / width, panel_width / height])
        axes.append(ax)
        polygon = mgrs.loc[tile, "geometry"]
        bounds = polygon.bounds
        group = sources[(sources.tile == tile) & sources.track.isin(tracks)]
        # These are sampled geometric footprint counts, not RTC valid-pixel counts.
        transform = from_bounds(*bounds, 1200, 1200)
        counts = rasterize([(geom, 1) for geom in group.geometry], out_shape=(1200, 1200),
                           transform=transform, fill=0,
                           merge_alg=MergeAlg.add, dtype="uint8")
        inside = geometry_mask([polygon], out_shape=counts.shape, transform=transform, invert=True)
        assert counts[inside].max() <= 5
        ax.imshow(np.ma.masked_where(~inside, counts), extent=(bounds[0], bounds[2], bounds[1], bounds[3]),
                  origin="upper", interpolation="nearest", cmap=cmap, norm=norm, zorder=1)
        group.boundary.intersection(polygon).plot(ax=ax, color="#444444", alpha=.5,
                                                  linewidth=.25, zorder=3, aspect=None)
        additional_track = None
        if len(tracks) == 2:
            additional = group[group.track == tracks[1]].geometry.union_all()
            coverage = additional.intersection(polygon)
            # Clip original coverage edges; the MGRS boundary is not a track edge.
            outline = additional.boundary.intersection(polygon)
            gpd.GeoSeries([outline], crs=4326).plot(ax=ax, color="#303030", linewidth=1.5,
                                                   linestyle=(0, (6, 3)), zorder=8, aspect=None)
            additional_track = {"track": tracks[1], "members": int((group.track == tracks[1]).sum()),
                                "coverage_geometry": coverage.__geo_interface__,
                                "outline_geometry": outline.__geo_interface__}
        format_axes(ax, bounds, .4, .4, "left" if i == 0 else "right" if i == 3 else "none", 10)
        ax.set_xticks(np.round((bounds[0] + bounds[2]) / 2, 1) + np.array([-.4, 0, .4]))
        ax.set_yticks(np.round((bounds[1] + bounds[3]) / 2, 1) + np.array([-.4, 0, .4]))
        ax.xaxis.tick_bottom()
        ax.text(.035, .965, f"({letter})", transform=ax.transAxes, va="top", fontweight="bold", fontsize=12,
                zorder=20, bbox={"facecolor": "white", "edgecolor": "none", "alpha": .9, "pad": 2})
        # Compare against the adopted arrays, independently of this replay's outputs.
        for kind, data in [('geometric_count', counts), ('tile_mask', inside)]:
            expected = reference['lower_arrays'][f'{tile}_{letter}_{kind}']
            assert list(data.shape) == expected['shape'] and str(data.dtype) == expected['dtype']
            assert hashlib.sha256(data.tobytes(order='C')).hexdigest() == expected['array_sha256']
        np.save(OUT / f"{tile}_{letter}_geometric_count.npy", counts)
        np.save(OUT / f"{tile}_{letter}_tile_mask.npy", inside)
        values, frequencies = np.unique(counts[inside], return_counts=True)
        panels.append({"panel": letter, "tile": tile, "tracks": tracks, "members": len(group),
                       "bounds_wsen": bounds, "crs": "EPSG:4326", "shape": list(counts.shape),
                       "count_histogram_display_grid": dict(zip(map(str, values.tolist()), frequencies.tolist())),
                       "raw_maximum": int(counts[inside].max()), "last_category": "5 (exact)",
                       "longitude_ticks": ax.get_xticks().tolist(), "latitude_ticks": ax.get_yticks().tolist(),
                       "latitude_label_side": "left" if i == 0 else "right" if i == 3 else "none",
                       "display_crop": "Target MGRS tile polygon; all enrolled members retained",
                       "native_source_crs": sorted(group.native_crs.unique()),
                       "additional_track": additional_track})

    cax = fig.add_axes([(width - 19) / width, (8 + panel_width * .11) / height,
                        3.4 / width, panel_width * .78 / height])
    colorbar = fig.colorbar(plt.cm.ScalarMappable(cmap=cmap, norm=norm), cax=cax,
                           orientation="vertical", ticks=list(range(6)), drawedges=True)
    colorbar.set_label("Burst footprint count (same direction)", fontsize=10, labelpad=5)
    colorbar.ax.tick_params(length=0, labelsize=10, pad=2)
    colorbar.outline.set_linewidth(.5)
    fig.canvas.draw()
    assert all(abs(ax.get_data_ratio() * ax.bbox.width / ax.bbox.height - 1) < 1e-6 for ax in axes)
    fig.savefig(OUT / "local_panels.pdf", dpi=300)
    fig.savefig(OUT / "local_panels.svg", dpi=300)
    plt.close(fig)

    lower = fitz.open(OUT / "local_panels.pdf")
    # Keep independently embedded Arial subsets from sharing the original's font names.
    for xref in range(1, lower.xref_length()):
        for key in ("BaseFont", "FontName"):
            kind, name = lower.xref_get_key(xref, key)
            if kind == "name" and "+" in name:
                lower.xref_set_key(xref, key, "/F3LOWR+" + name.split("+", 1)[1])
    result = fitz.open()
    original_rect = original[0].rect
    page = result.new_page(width=original_rect.width, height=original_rect.height + lower[0].rect.height)
    page.show_pdf_page(original_rect, original, 0)
    page.show_pdf_page(fitz.Rect(0, original_rect.height, original_rect.width, page.rect.height), lower, 0)
    target = OUT / "Figure3_burst_geometry.pdf"
    result.save(target, garbage=4, deflate=True)
    result.close();lower.close();original.close()
    for suffix, dpi in [("", 300), ("_preview", 144)]:
        subprocess.run([sys.executable, "-c", """
import fitz,sys
with fitz.open(sys.argv[1]) as doc:
    doc[0].get_pixmap(dpi=int(sys.argv[3]),alpha=False).save(sys.argv[2])
""", str(target), str(OUT / f"Figure3_burst_geometry{suffix}.png"), str(dpi)], check=True)

    sources_used = [Path(__file__), Path(__file__).parent / "plot_burst_tiles_south_america.py", upper_pdf,
                    REFERENCE, args.grid_data / "mgrs.parquet", args.grid_data / "jpl_burst_geo.parquet",
                    ORIGINAL / "inputs/ecuador_mainland.parquet", WARP / "inputs.json", WARP / "evidence/headers.json"]
    receipt = {"status": "preview_for_author_review", "manuscript_updated": False,
               "original_abc": {"preservation": "Reuse of supplied upper-panel PDF" if args.upper_pdf else "Redrawn from frozen grid inputs and adopted locator metadata",
                                "bounds_pt": list(original_rect)},
               "figure_size_mm": [width, original_rect.height / MM + height],
               "lower_style": {"font_size_pt": 10, "panel_label_font_pt": 12, "x_axis": "bottom",
                               "headings_and_source_labels": False, "scope": "one target tile",
                               "overlays": ["burst footprint boundaries", "raw geometric count", "original-style dashed graticule", "additional track coverage boundary"],
                               "track_outline": {"colour": "#303030", "linewidth_pt": 1.5, "dashes_pt": [6, 3]},
                               "top_padding_mm": .3, "panel_bottom_mm": 8, "panel_gap_mm": panel_gap,
                               "latitude_labels": ["left", "none", "none", "right"], "tick_step_degrees": .4,
                               "colourbar_orientation": "vertical", "colourbar_position": "right of lower row"},
               "count_definition": "Number of enrolled burst footprints covering the display sample, accumulated across tracks within the same orbit direction",
               "not_measured": ["dynamic valid-pixel support", "STATIC number of looks", "temporal acquisition count"],
               "palette": PALETTE, "count_1_alpha": 1, "palette_rgba": colours,
               "legend_labels": list(map(str, range(6))), "local_panels": panels,
               "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources_used}}
    (OUT / "figure_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pdf": str(target), "upper_redrawn": args.upper_pdf is None, "maxima": [p["raw_maximum"] for p in panels]}))


if __name__ == "__main__":
    main()
