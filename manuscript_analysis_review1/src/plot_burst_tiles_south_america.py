"""Three-panel adaptation of Figs_MA2-Tile和Burst的关系-Ecuador.ipynb.

The original notebook and its Ecuador boundary are copied into the run folder.
The archived lookup tables preserve the original Ecuador panel membership.
"""

from pathlib import Path
import hashlib
import json

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle
from matplotlib.ticker import FuncFormatter, MultipleLocator
import pandas as pd
from shapely.geometry import box


import os

REVIEW = Path(os.environ.get('S1GRITS_REPLAY_ROOT', Path(__file__).resolve().parents[1]))
DATA = Path(os.environ.get('S1GRITS_GRID_DATA', REVIEW / 'inputs/maps/grid'))
OUT = REVIEW / "experiments/burst-tile-figure-20261121"
TEAL = "#046F79"
ORANGE = "#ED7D31"


def main(output_dir=OUT, font_size=8, tile_label_size=7, panel_label_size=10):
    output_dir.mkdir(parents=True, exist_ok=True)
    roi = gpd.read_parquet(OUT / "inputs/ecuador_mainland.parquet")
    mgrs = gpd.read_parquet(DATA / "mgrs.parquet")
    bursts = gpd.read_parquet(DATA / "jpl_burst_geo.parquet")
    lut = pd.read_parquet(DATA / "mgrs_burst_lookup_table.parquet")
    countries = gpd.read_file(OUT / "inputs/ne_110m_admin_0_countries.geojson")
    site_info = json.loads((OUT / "inputs/figure8_sites.json").read_text(encoding="utf-8"))
    assert all(g.crs.to_epsg() == 4326 for g in (roi, mgrs, bursts))

    ecu_tiles = mgrs[mgrs.intersects(roi.union_all())].copy()
    ecu_lut = lut[lut.mgrs_tile_id.isin(ecu_tiles.mgrs_tile_id)]
    ecu_bursts = {
        direction: bursts[bursts.jpl_burst_id.isin(
            ecu_lut.loc[ecu_lut.orbit_pass == direction, "jpl_burst_id"].unique()
        )] for direction in ("ASCENDING", "DESCENDING")
    }
    # These memberships reproduce the two original manuscript panels.
    assert len(ecu_tiles) == 45
    assert [len(g) for g in ecu_bursts.values()] == [330, 337]

    south_bounds = (-86, -57, -30.5, 14)
    south_box = box(*south_bounds)
    south = countries[countries.CONTINENT == "South America"].copy()
    # Natural Earth stores French Guiana within the France multipolygon.
    guiana = countries.loc[countries.ADMIN == "France", "geometry"].intersection(south_box)
    south_geom = south.union_all().union(guiana.union_all())
    south_tiles = mgrs[mgrs.intersects(south_geom)]
    south_lut = lut[lut.mgrs_tile_id.isin(south_tiles.mgrs_tile_id)]
    south_burst_counts = south_lut.groupby("orbit_pass").jpl_burst_id.nunique()

    minx, miny, maxx, maxy = ecu_tiles.total_bounds
    ecu_bounds = (minx - 0.3, miny - 0.38, maxx + 0.35, maxy + 0.38)
    ratios = [(b[2] - b[0]) / (b[3] - b[1]) for b in (south_bounds, ecu_bounds, ecu_bounds)]
    plt.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"],
        "font.size": font_size, "axes.unicode_minus": False, "pdf.fonttype": 42,
        "svg.fonttype": "none", "savefig.dpi": 300,
    })
    fig, axes = plt.subplots(1, 3, figsize=(12.5, 4.8),
                             gridspec_kw={"width_ratios": ratios})
    fig.subplots_adjust(left=0.035, right=0.97, top=0.955, bottom=0.025, wspace=0.025)

    ax = axes[0]
    context = countries.clip(south_box)
    context.plot(ax=ax, facecolor="#fafafa", edgecolor="none", zorder=1)
    south_tiles.boundary.plot(ax=ax, color=TEAL, linewidth=0.20, alpha=0.75, zorder=3)
    context.boundary.plot(ax=ax, color="#595959", linewidth=0.70, zorder=4)
    roi.boundary.plot(ax=ax, color="black", linewidth=1.2, zorder=5)
    ax.add_patch(Rectangle((ecu_bounds[0], ecu_bounds[1]), ecu_bounds[2]-ecu_bounds[0],
                           ecu_bounds[3]-ecu_bounds[1], fill=False, edgecolor="black",
                           linewidth=1.0, linestyle="--", zorder=6))
    format_axes(ax, south_bounds, 10, 10, "left", font_size)

    locator = gpd.GeoSeries({
        "ocean": box(-180, -90, 180, 90).segmentize(2),
        "land": countries.union_all(), "south": south_geom, "ecuador": roi.union_all(),
    }, crs=countries.crs).to_crs("ESRI:54030")
    inset = axes[0].inset_axes([0.50, 0.025, 0.48, 0.20], zorder=25)
    locator.loc[["ocean"]].plot(ax=inset, facecolor="#f8fafb", edgecolor="#c7ced2", linewidth=0.45)
    locator.loc[["land"]].plot(ax=inset, facecolor="#dce1e3", edgecolor="#c4ccd0", linewidth=0.15)
    locator.loc[["south"]].plot(ax=inset, facecolor="#779bae", edgecolor="none")
    locator.loc[["ecuador"]].plot(ax=inset, facecolor="#b6534d", edgecolor="none")
    site_points = gpd.GeoSeries(gpd.points_from_xy(
        [s["marker"][0] for s in site_info["sites"]],
        [s["marker"][1] for s in site_info["sites"]],
    ), crs=site_info["crs"]).to_crs(locator.crs)
    site_markers = inset.scatter(site_points.x, site_points.y, s=8, color="#555b60",
                                edgecolors="white", linewidths=0.35, zorder=5)
    west, south_edge, east, north = locator["ocean"].bounds
    inset.set(xlim=(west, east), ylim=(south_edge, north), xticks=[], yticks=[])
    inset.set_aspect("equal", adjustable="box", anchor="SE")
    for spine in inset.spines.values():
        spine.set_visible(False)

    for ax, direction, lat_side in zip(axes[1:], ecu_bursts, ("none", "right")):
        group = ecu_bursts[direction]
        group.plot(ax=ax, facecolor=ORANGE, alpha=0.05, edgecolor="none", zorder=2)
        group.boundary.plot(ax=ax, color=ORANGE, alpha=0.55, linewidth=0.3, zorder=3)
        ecu_tiles.plot(ax=ax, facecolor="none", edgecolor=TEAL, linewidth=0.7, zorder=4)
        roi.boundary.plot(ax=ax, color="black", linewidth=1.2, zorder=10)
        for row in ecu_tiles.itertuples():
            point = row.geometry.centroid
            ax.text(point.x, point.y, row.mgrs_tile_id, fontsize=tile_label_size, color=TEAL,
                    ha="center", va="center", fontweight="bold", rotation=30,
                    bbox={"facecolor": "white", "alpha": 0.75, "edgecolor": "none",
                          "boxstyle": "round,pad=0.2"}, zorder=20)
        format_axes(ax, ecu_bounds, 1, 1, lat_side, font_size)

    for ax, letter in zip(axes, "abc"):
        ax.text(0.035, 0.965, f"({letter})", transform=ax.transAxes, va="top",
                fontweight="bold", fontsize=panel_label_size, zorder=30,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.9, "pad": 2})
    axes[2].legend(handles=[Patch(facecolor="none", edgecolor="black", linewidth=1.2, label="Ecuador ROI"),
                            Patch(facecolor="none", edgecolor=TEAL, linewidth=0.7, label="MGRS Tile"),
                            Patch(facecolor="none", edgecolor=ORANGE, linewidth=0.7, label="Sentinel-1 Burst")],
                   loc="lower right", bbox_to_anchor=(0.98, 0.04), fontsize=font_size,
                   framealpha=0.95, edgecolor="#dddddd").set_zorder(30)

    fig.canvas.draw()
    assert axes[1].get_xlim() == axes[2].get_xlim()
    assert axes[1].get_ylim() == axes[2].get_ylim()
    assert abs(axes[1].bbox.width / axes[1].bbox.height - ratios[1]) < 1e-6
    assert not any(label.get_visible() for label in axes[1].get_yticklabels())
    assert axes[2].yaxis.get_ticks_position() == "right"
    assert all(not ax.get_title() for ax in axes)
    assert inset in axes[0].child_axes and axes[2].get_legend() is not None
    assert locator.crs.is_projected and locator.is_valid.all()
    assert len(site_markers.get_offsets()) == 5
    for suffix in ("pdf", "png"):
        fig.savefig(output_dir / f"Figure-MA2-bursts-SouthAmerica-Ecuador.{suffix}", bbox_inches="tight")
    plt.close(fig)

    sources = [DATA / name for name in ("mgrs.parquet", "jpl_burst_geo.parquet", "mgrs_burst_lookup_table.parquet")]
    sources += [OUT / "original_plotting_notebook.ipynb", OUT / "inputs/ecuador_mainland.parquet",
                OUT / "inputs/ne_110m_admin_0_countries.geojson", OUT / "inputs/figure8_sites.json",
                Path(__file__)]
    receipt = {
        "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
        "country_source": "https://www.naturalearthdata.com/downloads/110m-cultural-vectors/110m-admin-0-countries/",
        "south_america": {"tiles": len(south_tiles), "bursts_shown": False,
                          "ASC_bursts": int(south_burst_counts["ASCENDING"]),
                          "DESC_bursts": int(south_burst_counts["DESCENDING"]),
                          "burst_count_scope": "unique IDs linked to intersecting tiles in archived LUT",
                          "country_boundaries": "dark grey (#595959)", "graticule_step_degrees": 10},
        "world_inset": {"panel": "a", "projection": "ESRI:54030 (Robinson)",
                        "south_america": "#779bae", "ecuador": "#b6534d",
                        "country_boundaries": False, "ecuador_ring": False,
                        "regional_sites": site_info},
        "ecuador": {"tiles": len(ecu_tiles), "ASC_bursts": len(ecu_bursts["ASCENDING"]),
                    "DESC_bursts": len(ecu_bursts["DESCENDING"]), "bounds": list(ecu_bounds)},
        "scope": "Geometric footprint coverage from the original lookup tables, not downloaded observation counts",
        "checks": {"original_ecuador_membership": True, "equal_ecuador_extents": True,
                   "undistorted_ecuador_aspect": True, "b_latitude_hidden": True, "c_latitude_right": True},
    }
    receipt["font_sizes_pt"] = {"general": font_size, "tile_labels": tile_label_size, "panel_labels": panel_label_size}
    (output_dir / "figure_receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in receipt.items() if k != "source_sha256"}, indent=2))


def format_axes(ax, bounds, xstep, ystep, latitude_side, font_size=8):
    ax.set_xlim(bounds[0], bounds[2])
    ax.set_ylim(bounds[1], bounds[3])
    ax.set_aspect("equal", adjustable="box")
    ax.xaxis.tick_top()
    ax.xaxis.set_major_locator(MultipleLocator(xstep))
    ax.yaxis.set_major_locator(MultipleLocator(ystep))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{abs(x):g}°{'W' if x < 0 else 'E'}" if x else "0°"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{abs(y):g}°{'S' if y < 0 else 'N'}" if y else "0°"))
    ax.tick_params(axis="x", length=0, labelsize=font_size)
    ax.tick_params(axis="y", length=0, labelsize=font_size, labelrotation=90,
                   labelleft=latitude_side == "left", labelright=latitude_side == "right")
    if latitude_side == "right":
        ax.yaxis.tick_right()
    ax.grid(True, linestyle="--", linewidth=0.65, alpha=0.65, color="grey", zorder=0)
    for spine in ax.spines.values():
        spine.set_color("#333333")
        spine.set_linewidth(0.7)


if __name__ == "__main__":
    main()
