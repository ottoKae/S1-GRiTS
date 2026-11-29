"""Eight existing regional products around a north-polar locator; preview only."""

import argparse
import json
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
from matplotlib.ticker import MaxNLocator
import matplotlib.patheffects as pe
import numpy as np
from PIL import Image
from pyproj import Transformer
from shapely.geometry import box

from plot_figure9_five_sites import ROOT, OUT as FIVE, INPUTS, load_nass_panel


OUT = ROOT / "experiments/figure9-eight-sites-polar-20261126"


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--seven-regions", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--tick-step", type=float, help="Regional longitude/latitude tick interval in degrees")
    args = parser.parse_args()
    if args.tick_step is not None and (not np.isfinite(args.tick_step) or args.tick_step <= 0):
        parser.error("--tick-step must be a positive finite number")
    out = ROOT / "experiments/figure9-seven-regions-20261126" if args.seven_regions else OUT
    export = args.out or out
    export.mkdir(parents=True, exist_ok=True)
    original = json.loads((FIVE / "inputs/sites.json").read_text(encoding="utf-8"))
    nass, _ = load_nass_panel(original[4])
    new = {}
    for name in ["ecuador", "australia"]:
        meta = json.loads((OUT / f"inputs/{name}.json").read_text())
        new[name] = {"bbox": meta["bbox"], "cached_rgb": str(OUT / f"inputs/{name}.png"),
                     "boundary": str(OUT / f"inputs/{name}_boundary.geojson")}
    west, east, south, north = json.loads((OUT / "inputs/liberia.json").read_text())["extent"]
    new["liberia"] = {"bbox": [west, south, east, north], "cached_rgb": str(OUT / "inputs/liberia.png")}
    panels = [
        ("a", "Nass River basin", "British Columbia, Canada", original[4], 0, 0),
        ("b", "Bavaria", "Germany", original[0], 0, 1),
        ("c", "Greater Bay Area", "China", original[2], 0, 2),
        ("d", "Mainland Ecuador", "Ecuador", new["ecuador"], 1, 0),
        ("e", "New Britain", "Papua New Guinea", original[3], 1, 2),
        ("f", "Liberia", "West Africa", new["liberia"], 2, 0),
        ("g", "Sahel region", "Burkina Faso", original[1], 2, 1),
        ("h", "Port Hedland", "Western Australia", new["australia"], 2, 2),
    ]
    if args.seven_regions:
        nass_source = out / "inputs/nass_skeena.json"
        nass_site = json.loads(nass_source.read_text()) if nass_source.exists() else original[4]
        henan_meta = json.loads((out / "inputs/henan.json").read_text())
        west, east, south, north = henan_meta["extent"]
        henan = {"bbox": [west, south, east, north],
                 "cached_rgb": henan_meta.get("cached_rgb", str(out / "inputs/henan.png")),
                 "period": f"{henan_meta['year']}-{henan_meta['month']}", "orbit": "ASCENDING"}
        russian_source = out / "inputs/russian_far_east.json"
        russian = json.loads(russian_source.read_text()) if russian_source.exists() else None
        if russian is not None and "orbit" not in russian:
            russian["orbit"] = json.loads((out / "inputs/terneysky/panel_receipt.json").read_text())["direction"]
        panels = [
            ("b", "Nass River basin" if nass_site is original[4] else nass_site["region"], "British Columbia, Canada", nass_site, 0, 1),
            ("c", "New Britain", "Papua New Guinea", original[3], 0, 2),
            ("d", russian["region"] if russian else "Terneysky District", "Russian Far East", russian, 0, 3),
            ("e", "Henan", "China", henan, 1, 0),
            ("f", "Greater Bay Area", "China", original[2], 1, 1),
            ("g", "Bavaria", "Germany", original[0], 1, 2),
            ("h", "Sahel region", "Burkina Faso", original[1], 1, 3),
        ]
    if args.seven_regions:
        # Later exploratory metadata must not replace the manuscript's accepted panels.
        adopted = json.loads((Path(__file__).resolve().parents[1] / 'maps/adopted_regional_panels.json').read_text())
        fixed = []
        for panel, source in zip(panels, adopted, strict=True):
            letter, title, country, site, row, col = panel
            assert letter == source['panel']
            site = original[4] if letter == 'b' else dict(site)
            site.update(region=source['region'], bbox=source['bbox'], period=source['period'],
                        orbit=source['orbit'], cached_rgb=str(ROOT / source['source_image']))
            if source.get('boundary'):
                site['boundary'] = str(ROOT / source['boundary'])
            fixed.append((letter, source['region'], country, site, row, col))
        panels = fixed
    plt.rcParams.update({"font.family": "Arial", "font.size": 8, "pdf.fonttype": 42,
                         "svg.fonttype": "none"})
    countries = gpd.read_file(INPUTS / "ne_110m_admin_0_countries.geojson")
    size = (9.8, 4.95) if args.seven_regions else (8.2, 8.4)
    fig = plt.figure(figsize=size, facecolor="white")
    diameter = 2.20 if args.seven_regions else 2.30
    width, height = diameter / size[0], diameter / size[1]
    centers_x, centers_y = ([0.125, 0.375, 0.625, 0.875], [0.75, 0.25]) if args.seven_regions else ([0.175, 0.500, 0.825], [0.825, 0.505, 0.185])
    markers = []
    for letter, title, subtitle, site, row, col in panels:
        cx, cy = centers_x[col], centers_y[row]
        ax = fig.add_axes([cx-width/2, cy-height/2, width, height])
        if site is None:
            ax.add_patch(Circle((0.5, 0.5), 0.495, transform=ax.transAxes,
                                facecolor="#f3f3f0", edgecolor="#9a9c96", linewidth=0.75))
            ax.text(0.5, 0.5, "Monthly mosaic\nin production", transform=ax.transAxes,
                    ha="center", va="center", fontsize=9, color="#8a8a85")
            ax.text(0.01, 0.99, f"({letter})", transform=ax.transAxes, va="top", fontsize=10, weight="bold")
            if not args.seven_regions:
                ax.text(0.5, -0.025, title, transform=ax.transAxes, ha="center", va="top", fontsize=9, weight="bold")
                ax.text(0.5, -0.092, subtitle, transform=ax.transAxes, ha="center", va="top", fontsize=7.8, color="#666666")
            ax.set_axis_off()
            continue
        west, south, east, north = site["bbox"]
        lon, lat = (west+east)/2, (south+north)/2
        cosine = np.cos(np.deg2rad(lat))
        is_nass = site is original[4]
        if is_nass:
            rgba = nass
        else:
            img = Image.open(site["cached_rgb"]).convert("RGBA")
            img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            rgba = np.asarray(img)
        rows, cols = np.nonzero(rgba[::3, ::3, 3] > 0)
        dx = (cols*3/(rgba.shape[1]-1)-0.5)*(east-west)*cosine
        dy = (0.5-rows*3/(rgba.shape[0]-1))*(north-south)
        radius = max(np.abs(dx).max(), np.abs(dy).max())*1.08 if args.seven_regions else np.hypot(dx, dy).max()*1.055
        bounds = [lon-radius/cosine, lat-radius, lon+radius/cosine, lat+radius]
        if args.seven_regions:
            disk = ax.patch
            disk.set_facecolor("#e5eff2")
        else:
            disk = Circle((0.5, 0.5), 0.495, transform=ax.transAxes,
                          facecolor="#e5eff2", edgecolor="none", zorder=0)
            ax.add_patch(disk)
        countries.clip(box(*bounds)).plot(ax=ax, color="#ecebe5", edgecolor="#bfc7c7", linewidth=0.35)
        for collection in ax.collections:
            collection.set_clip_path(disk)
        image = ax.imshow(rgba, extent=[west, east, south, north], origin="upper", zorder=2)
        image.set_clip_path(disk)
        boundary = (FIVE / "inputs/nass/nass_watershed.geojson") if is_nass else site.get("boundary")
        if boundary:
            gpd.read_file(boundary).to_crs(4326).boundary.plot(ax=ax, color="#50584c", linewidth=0.30, zorder=3)
            for collection in ax.collections:
                collection.set_clip_path(disk)
        ax.set_xlim(bounds[0], bounds[2])
        ax.set_ylim(bounds[1], bounds[3])
        ax.set_aspect(1/cosine)
        if args.seven_regions:
            graticule = regional_axes(ax, bounds, args.tick_step)
            for spine in ax.spines.values():
                spine.set_color("#696b65")
                spine.set_linewidth(0.65)
            ax.text(0.035, 0.965, f"({letter})", transform=ax.transAxes, va="top", fontsize=10, weight="bold", zorder=5)
        else:
            ax.set_axis_off()
            graticule = None
            ax.add_patch(Circle((0.5, 0.5), 0.495, transform=ax.transAxes,
                                fill=False, edgecolor="#696b65", linewidth=0.75, zorder=4))
            ax.text(0.01, 0.99, f"({letter})", transform=ax.transAxes, va="top", fontsize=10, weight="bold")
        if not args.seven_regions:
            ax.text(0.5, -0.025, title, transform=ax.transAxes, ha="center", va="top", fontsize=9, weight="bold")
            ax.text(0.5, -0.092, subtitle, transform=ax.transAxes, ha="center", va="top", fontsize=7.8, color="#666666")
        markers.append({"panel": letter, "region": title, "lon": lon, "lat": lat,
                        "bbox": site["bbox"], "panel_bounds": bounds, "graticule": graticule,
                        "period": site.get("period"), "orbit": site.get("orbit", site.get("direction")),
                        "source_image": str(FIVE / "inputs/nass/BC_Nass_panel.png") if is_nass else site["cached_rgb"]})

    world_cx, world_cy = (centers_x[0], centers_y[0]) if args.seven_regions else (0.5, centers_y[1])
    world = fig.add_axes([world_cx-width/2, world_cy-height/2, width, height])
    project = Transformer.from_crs(4326, "+proj=aeqd +lat_0=90 +lon_0=0 +datum=WGS84", always_xy=True)
    radius = abs(project.transform(0, -60)[1])
    disk = Circle((0, 0), radius, facecolor="#e5eff2", edgecolor="#696b65", linewidth=0.8)
    world.add_patch(disk)
    land = countries[countries.ADMIN != "Antarctica"].clip(box(-180, -60, 180, 90))
    land.geometry = land.geometry.segmentize(1)
    land.to_crs(project.target_crs).plot(ax=world, color="#dedfd6", edgecolor="#b4bbb6", linewidth=0.22, zorder=1)
    download_color = "#b66038"
    if args.seven_regions:
        # France's South American geometry supplies French Guiana only.
        south_america = land[(land.CONTINENT == "South America") | (land.ADMIN == "France")].clip(box(-85, -60, -30, 15))
        south_america.to_crs(project.target_crs).plot(ax=world, color=download_color, edgecolor="#9e5431", linewidth=0.22, zorder=1.1)
    for collection in world.collections:
        collection.set_clip_path(disk)
    for latitude in [-30, 0, 30, 60]:
        x, y = project.transform(np.linspace(-180, 180, 721), np.full(721, latitude))
        world.plot(x, y, color="#9ba9ab", linewidth=0.35, ls=(0, (3, 4)), zorder=2)
    for longitude in [-135, -90, -45, 0, 45, 90, 135, 180]:
        x, y = project.transform([longitude, longitude], [-60, 90])
        world.plot(x, y, color="#9ba9ab", linewidth=0.35, ls=(0, (3, 4)), zorder=2)
        tx, ty = project.transform(longitude, -60)
        label = f"{abs(longitude)}°" + ("W" if longitude < 0 else "E" if longitude not in [0, 180] else "")
        # Tangential, readable rim labels, matching the supplied polar-map example.
        rotation = np.degrees(np.arctan2(ty, tx))-90
        if rotation < -90:
            rotation += 180
        if rotation > 90:
            rotation -= 180
        world.text(tx*1.07, ty*1.07, label, ha="center", va="center", fontsize=8 if args.seven_regions else 7.2,
                   color="#343a3c", rotation=rotation, rotation_mode="anchor")
    shifts = {"a": (-8, 5), "b": (7, 4), "c": (-8, -6), "d": (-8, -5),
              "e": (8, -4), "f": (-9, -3), "g": (8, 6), "h": (8, -2)}
    if args.seven_regions:
        shifts.update({"b": (-8, 5), "c": (8, -4), "d": (-8, -5),
                       "e": (-5, 9), "f": (5, -9), "g": (7, 4), "h": (-8, -4)})
    for marker in markers:
        x, y = project.transform(marker["lon"], marker["lat"])
        world.scatter([x], [y], s=18, facecolor=download_color, edgecolor="white", linewidth=0.6, zorder=5)
        label = world.annotate(marker["panel"], (x, y), xytext=shifts[marker["panel"]],
                               textcoords="offset points", fontsize=8.5, weight="bold", ha="center", va="center", zorder=6)
        label.set_path_effects([pe.withStroke(linewidth=2.2, foreground="white")])
    world_extent = radius*1.10 if args.seven_regions else radius*1.15
    world.set_xlim(-world_extent, world_extent)
    world.set_ylim(-world_extent, world_extent)
    world.set_aspect("equal")
    world.set_axis_off()
    # Labels a–h connect the locator and panels without long crossing leader lines.
    if args.seven_regions:
        world.text(0.01, 0.99, "(a)", transform=world.transAxes, va="top", fontsize=10, weight="bold")
    else:
        world.text(0.5, -0.04, "North-polar locator", transform=world.transAxes, ha="center", fontsize=8, color="#555e63")
    base = export / ("Figure9_seven_regions_4x2_preview" if args.seven_regions else "Figure9_eight_sites_polar_preview")
    fig.savefig(base.with_suffix(".pdf"), bbox_inches="tight", pad_inches=0.10, dpi=320)
    fig.savefig(base.with_suffix(".svg"), bbox_inches="tight", pad_inches=0.10, dpi=320)
    fig.savefig(base.with_suffix(".png"), bbox_inches="tight", pad_inches=0.10, dpi=320)
    plt.close(fig)
    (export / "layout_receipt.json").write_text(json.dumps({"projection": project.target_crs.to_string(),
        "locator_south_limit": -60, "panels": markers, "manuscript_replaced": False,
        "canvas_size_inches": size, "regional_titles_in_figure": not args.seven_regions,
        "regional_frame": "square" if args.seven_regions else "circle",
        "regional_tick_step_degrees": args.tick_step,
        "regional_coordinate_display": "Longitude on bottom; latitude on right, labels rotated 90 degrees counterclockwise" if args.seven_regions else None,
        "regional_order": "Clockwise around the north-polar locator, starting from Canada" if args.seven_regions else None,
        "download_indicator": {"color": download_color, "area": "South America including French Guiana", "points": "Regional download sites", "meaning": "Download campaign locations; not pixel-level valid coverage"} if args.seven_regions else None,
        "pending_regions": [title for _, title, _, site, _, _ in panels if site is None],
        "note": "Display preview. Regional scales and historical RGB stretch settings differ."}, indent=2), encoding="utf-8")
    print(base, flush=True)


def regional_axes(ax, bounds, step=None):
    ticks = {}
    for coordinate, axis, lo, hi, positive, negative in [
        ("longitude", ax.xaxis, bounds[0], bounds[2], "E", "W"),
        ("latitude", ax.yaxis, bounds[1], bounds[3], "N", "S"),
    ]:
        if step is None:
            values = MaxNLocator(nbins=3, steps=[1, 2, 2.5, 5, 10], min_n_ticks=2).tick_values(lo, hi)
        else:
            values = np.arange(np.ceil(lo / step), np.floor(hi / step) + 1) * step
        values = values[(values > lo+.05*(hi-lo)) & (values < hi-.05*(hi-lo))]
        ticks[coordinate] = values.tolist()
        axis.set_ticks(values, labels=[f"{abs(v):g}°" + (positive if v > 0 else negative if v < 0 else "") for v in values])
    ax.tick_params(axis="both", direction="out", length=2.5, width=.6, pad=2,
                   labelsize=8, colors="#343a3c", top=False, right=False)
    ax.yaxis.tick_right()
    ax.tick_params(axis="y", left=False, labelleft=False, right=True, labelright=True)
    for label in ax.get_yticklabels():
        label.set_rotation(90)
        label.set_rotation_mode("anchor")
        label.set_ha("center")
        label.set_va("top")
    ax.set_axisbelow(False)
    ax.grid(color="#62747b", linewidth=.4, alpha=.65, linestyle=(0, (2, 3)))
    return ticks


if __name__ == "__main__":
    main()
