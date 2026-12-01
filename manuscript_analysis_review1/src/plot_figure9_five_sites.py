"""Five-site layout preview; preserve published figures and existing RGB caches."""

from pathlib import Path
import json
import os

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import ConnectionPatch
import numpy as np
from PIL import Image
from pyproj import Transformer
from shapely.geometry import box


ROOT = Path(os.environ.get('S1GRITS_REPLAY_ROOT', Path(__file__).resolve().parents[1]))
OUT = ROOT / "experiments/figure9-five-sites-20261126"
INPUTS = ROOT / "experiments/burst-tile-figure-20261121/inputs"


def main():
    sites = json.loads((OUT / "inputs/sites.json").read_text(encoding="utf-8"))
    countries = gpd.read_file(INPUTS / "ne_110m_admin_0_countries.geojson")
    bc_image, bc_recipe = load_nass_panel(sites[4])
    plt.rcParams.update({
        "font.family": "Arial", "font.size": 9, "pdf.fonttype": 42,
        "svg.fonttype": "none", "axes.linewidth": 0.65,
    })
    fig = plt.figure(figsize=(10.8, 7.4), facecolor="white")
    globe = fig.add_axes([0.225, 0.325, 0.51, 0.35], zorder=1)
    crs = "ESRI:54030"
    ocean = gpd.GeoSeries([box(-180, -60, 180, 85).segmentize(2)], crs=4326).to_crs(crs)
    ocean.plot(ax=globe, color="#edf5f7", edgecolor="#cbd9dd", linewidth=0.7)
    world = countries[countries.ADMIN != "Antarctica"].to_crs(crs)
    world.plot(ax=globe, color="#e4e3de", edgecolor="#ffffff", linewidth=0.28)
    project = Transformer.from_crs(4326, crs, always_xy=True)
    for latitude in [-30, 0, 30, 60]:
        x, y = project.transform(np.linspace(-180, 180, 361), np.full(361, latitude))
        globe.plot(x, y, color="#c8d7db", lw=0.35, zorder=1.5)
    for longitude in [-120, -60, 0, 60, 120]:
        x, y = project.transform(np.full(181, longitude), np.linspace(-60, 85, 181))
        globe.plot(x, y, color="#c8d7db", lw=0.35, zorder=1.5)
    globe.set_axis_off()
    globe.set_xlim(-17.1e6, 17.1e6)
    globe.set_ylim(-6.4e6, 8.7e6)

    # Clockwise geographic ordering keeps connectors short and non-crossing.
    panels = [
        (4, "a", "Coastal British Columbia", "CANADA · NORTH AMERICA", "#346e8a",
         [0.025, 0.64, 0.28, 0.30], (0.74, 0), (7, 9)),
        (0, "b", "Bavaria", "GERMANY · EUROPE", "#9b7544",
         [0.415, 0.685, 0.27, 0.265], (0.36, 0), (-9, 9)),
        (2, "c", "Greater Bay Area", "CHINA · ASIA", "#397d70",
         [0.76, 0.44, 0.225, 0.28], (0, 0.40), (-10, 8)),
        (3, "d", "New Britain", "PAPUA NEW GUINEA · OCEANIA", "#916c95",
         [0.63, 0.075, 0.35, 0.25], (0.35, 1), (-10, -13)),
        (1, "e", "Sahel", "BURKINA FASO · AFRICA", "#b46b48",
         [0.025, 0.075, 0.30, 0.25], (0.95, 1), (-10, -13)),
    ]
    panel_receipts = []
    for index, letter, title, subtitle, color, position, anchor, offset in panels:
        site = sites[index]
        ax = fig.add_axes(position, zorder=3, facecolor="#f2f3f0")
        west, south, east, north = site["bbox"]
        pad_x, pad_y = (east-west)*0.035, (north-south)*0.035
        bounds = [west-pad_x, south-pad_y, east+pad_x, north+pad_y]
        context = countries.clip(box(*bounds))
        context.plot(ax=ax, color="#e8e9e3", edgecolor="#aab4ae", linewidth=0.4)
        if index == 4:
            im = bc_image
        else:
            image = Image.open(site["cached_rgb"])
            image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
            im = np.asarray(image)
        ax.imshow(im, extent=[west, east, south, north], origin="upper", zorder=2)
        ax.set_xlim(bounds[0], bounds[2])
        ax.set_ylim(bounds[1], bounds[3])
        # Geographic caches are degrees; compensate for longitude scale locally.
        ax.set_aspect(1 / np.cos(np.deg2rad((north+south)/2)))
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_edgecolor("#b5bfbc")
        bottom_caption = letter in ("d", "e")
        title_y, subtitle_y = (-0.055, -0.145) if bottom_caption else (1.105, 1.027)
        vertical = "top" if bottom_caption else "bottom"
        ax.text(0, title_y, f"({letter})  {title}", transform=ax.transAxes,
                ha="left", va=vertical, fontsize=10.2, fontweight="bold", color="#253238")
        ax.text(0, subtitle_y, subtitle, transform=ax.transAxes,
                ha="left", va=vertical, fontsize=7.5, color=color)
        x, y = project.transform(*site["marker"])
        globe.scatter([x], [y], s=27, color=color, edgecolor="white", linewidth=0.9, zorder=8)
        globe.annotate(letter, (x, y), xytext=offset, textcoords="offset points",
                       fontsize=9.5, weight="bold", color=color, zorder=10,
                       bbox=dict(facecolor="white", alpha=0.88, edgecolor="none", pad=0.8))
        link = ConnectionPatch((x, y), anchor, coordsA=globe.transData,
                               coordsB=ax.transAxes, color=color, lw=0.85,
                               alpha=0.75, connectionstyle="arc3,rad=0.06",
                               zorder=2, clip_on=False)
        fig.add_artist(link)
        panel_receipts.append({"panel": letter, "region": site["region"],
                               "period": site["period"], "bbox": site["bbox"],
                               "display_recipe": "VV / VH / VV GLCM CONTR; frozen C4 colour scale" if index == 4
                               else "Unchanged archived VV / VH / VV GLCM CONTR RGB cache"})

    fig.savefig(OUT / "Figure9_five_sites_nass.pdf", bbox_inches="tight", pad_inches=0.08)
    fig.savefig(OUT / "Figure9_five_sites_nass.png", dpi=220, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)
    (OUT / "render_receipt.json").write_text(json.dumps({
        "status": "Layout preview only; manuscript assets were not replaced",
        "world_projection": crs, "regional_aspect": "Longitude corrected by cosine of mean latitude",
        "panels": panel_receipts, "bc": bc_recipe,
        "caveat": "BC uses the approved C4 colour scale; four older panels retain their archived stretches.",
    }, indent=2), encoding="utf-8")
    print(OUT / "Figure9_five_sites_nass.pdf")


def load_nass_panel(site):
    folder = OUT / "inputs/nass"
    recipe = json.loads((folder / "panel_receipt.json").read_text(encoding="utf-8"))
    assert recipe["boundary_id"] == 4962 and len(recipe["tiles"]) == 8
    assert recipe["display_alpha_outside_boundary"] == 0
    west, east, south, north = recipe["extent"]
    site.update(region="Nass River watershed, British Columbia, Canada",
                bbox=[west, south, east, north], marker=[(west+east)/2, (south+north)/2])
    return np.asarray(Image.open(folder / "BC_Nass_panel.png")), recipe


if __name__ == "__main__":
    main()
