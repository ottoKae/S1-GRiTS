"""Arrange existing product maps and crop records into the revised Figure 5."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys

import fitz
import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
import numpy as np
from matplotlib.patches import ConnectionPatch, Rectangle
from matplotlib.ticker import FuncFormatter
from rasterio.features import geometry_mask
from rasterio.transform import array_bounds, from_bounds
from rasterio.warp import calculate_default_transform, reproject, Resampling
from shapely.geometry import box, shape


ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "experiments/figure5-layout-20261123"
CONTEXT = ROOT / "experiments/burst-tile-figure-20261121/inputs"
SOUTH_MAP = ROOT / "experiments/south-america-monthly-20261118/continental_tv_map_20261124"
MM = 72 / 25.4


def main(output, coastline_scale, crop_dir=RUN / 'crops', source_component=None):
    output.mkdir(parents=True, exist_ok=True)
    crop_receipt = json.loads((crop_dir / "crop_receipt.json").read_text())
    tile_receipt = json.loads((RUN / "mqv/tile_rgb_receipt.json").read_text())
    south_receipt = json.loads((SOUTH_MAP / "map_acceptance.json").read_text())
    south_png = SOUTH_MAP / "SouthAmerica_2026Q1_TVContrast.png"
    south_review_path = ROOT / 'maps/figure5_reference.json'
    south_review = json.loads(south_review_path.read_text(encoding="utf-8"))
    assert south_receipt["passed"] and south_review["artifact_delivery_passed"]
    assert hashlib.sha256(south_png.read_bytes()).hexdigest() == south_review["image_sha256"]
    source_component = Path(source_component) if source_component is not None else Path(tile_receipt["source_component"])
    original_map = source_component / "figure/17MMU-18NVF-2026-01-DESCENDING-4326_mosaic_014_RGB_VV_dB_VH_dB_VV_glcm_CONTR.png"
    tile_geometry_paths = {
        "17MQV": ROOT / "experiments/ecuador-complex-tile-20261117/screening/17MQV_geometry.json",
        "17MPU": ROOT / "experiments/17mpu-burst-archive-plan-20261116/preflight/17MPU_geometry.json",
    }
    countries = gpd.read_file(CONTEXT / "ne_110m_admin_0_countries.geojson")
    roi = gpd.read_parquet(CONTEXT / "ecuador_mainland.parquet")
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7,
                         "pdf.fonttype": 42, "svg.fonttype": "none",
                         "axes.linewidth": .6})
    width, height = crop_receipt['figure_size_mm'][0], 83.
    extra_width = width-180.
    ecuador_left, south_left = 44.5+extra_width*.6, 117.5+extra_width
    map_bottom, map_height = 3.8, 75.
    fig = plt.figure(figsize=(width / 25.4, height / 25.4), facecolor="white")

    south_bounds = (-86., -57., -30.5, 14.)
    south_box = box(*south_bounds)
    south_extent = (-7855200., -3350700., -6050400., 1574700.)
    # Source-renderer axes: x=18..1164.28, y=100.76..2041.16; exclude only title/legend.
    south_crop = (18, 100, 1165, 2042)
    south_image = plt.imread(south_png)[south_crop[1]:south_crop[3], south_crop[0]:south_crop[2]].copy()
    boundary_path = SOUTH_MAP.parent / "catalogue_deployment/planning/south_america.geojson"
    boundary = gpd.read_file(boundary_path).to_crs(6933)
    transform = from_bounds(south_extent[0], south_extent[2], south_extent[1], south_extent[3],
                            south_image.shape[1], south_image.shape[0])
    inside = geometry_mask(boundary.geometry, out_shape=south_image.shape[:2], transform=transform, invert=True)
    # Reveal the ocean basemap only outside the supplied land boundary; keep land gaps and RGB values.
    ocean = ~inside & (south_image[:, :, :3] >= 254 / 255).all(axis=2)
    south_image[ocean, 3] = 0
    # Match panel c's geographic display; nearest-neighbour mapping retains source RGB values.
    display_transform, display_width, display_height = calculate_default_transform(
        "EPSG:6933", "EPSG:4326", south_image.shape[1], south_image.shape[0],
        south_extent[0], south_extent[2], south_extent[1], south_extent[3])
    geographic_image = np.zeros((4, display_height, display_width), dtype=south_image.dtype)
    reproject(np.moveaxis(south_image, 2, 0), geographic_image,
              src_transform=transform, src_crs="EPSG:6933",
              dst_transform=display_transform, dst_crs="EPSG:4326",
              resampling=Resampling.nearest)
    display_west, display_south, display_east, display_north = array_bounds(
        display_height, display_width, display_transform)
    display_extent = (display_west, display_east, display_south, display_north)
    ocean_color = "#cde8f5"  # Sampled from the existing Ecuador panel's ocean background.
    south_width = map_height * (south_bounds[2] - south_bounds[0]) / (south_bounds[3] - south_bounds[1])
    map_span_y = 79. / 1.05**2
    map_span_x = map_span_y * south_width / map_height
    mainland_bounds = boundary.to_crs(4326).total_bounds
    center_x = (mainland_bounds[0] + mainland_bounds[2]) / 2
    viewport = (center_x - map_span_x / 2, -57.1, center_x + map_span_x / 2, -57.1 + map_span_y)
    ax = fig.add_axes([south_left / width, map_bottom / height, south_width / width, map_height / height])
    ax.set_facecolor(ocean_color)
    context_land = countries.to_crs(4326)
    context_land = context_land[context_land.intersects(box(*viewport))]
    context_land.plot(ax=ax, facecolor="#f0f1ed", edgecolor="#9aa6ac",
                      linewidth=.4, zorder=-1, aspect=None)
    ax.imshow(np.moveaxis(geographic_image, 0, 2), extent=display_extent,
              origin="upper", interpolation="none", zorder=0)
    coastline_path = boundary_path if coastline_scale == "110m" else RUN / "inputs/south_america_coastline_50m.geojson"
    coastline = gpd.read_file(coastline_path).to_crs(4326)
    if coastline_scale == "110m":
        coastline = coastline.boundary
    coastline.plot(ax=ax, color="#303030", linewidth=.28, zorder=2, aspect=None)
    projected_roi = roi.to_crs(4326)
    projected_roi.boundary.plot(ax=ax, color="black", linewidth=.8, zorder=3, aspect=None)
    xmin, ymin, xmax, ymax = projected_roi.total_bounds
    ax.add_patch(Rectangle((xmin - .3, ymin - .3), xmax - xmin + .6,
                           ymax - ymin + .6, fill=False, edgecolor="black",
                           linewidth=.6, linestyle="--", zorder=4))
    map_axes(ax, viewport, [-80, -60, -40], [-50, -30, -10, 10], "right")
    ax.tick_params(axis="x", top=True, bottom=True, labeltop=True, labelbottom=True)
    ax.text(.965, .97, "(d)", transform=ax.transAxes, ha="right", va="top", fontweight="bold",
            bbox=dict(facecolor="white", edgecolor="none", alpha=.85, pad=.8))
    for x, y, label in [(.14, .42, "Pacific\nOcean"), (.79, .85, "Atlantic\nOcean")]:
        ax.text(x, y, label, transform=ax.transAxes, ha="center", va="center",
                fontsize=7, fontstyle="italic", color="#406d82", linespacing=1.2)
    south = countries[countries.CONTINENT == "South America"].union_all()
    guiana = countries.loc[countries.ADMIN == "France", "geometry"].intersection(south_box).union_all()
    locator = gpd.GeoSeries({"ocean": box(-180, -90, 180, 90).segmentize(2),
                            "land": countries.union_all(), "south": south.union(guiana),
                            "ecuador": roi.union_all()}, crs=countries.crs).to_crs("ESRI:54030")
    inset = ax.inset_axes([.59, .02, .40, .20])
    for key, color in [("ocean", "white"), ("land", "#dce1e3"),
                       ("south", "#b1c42f"), ("ecuador", "#b6534d")]:
        locator.loc[[key]].plot(ax=inset, facecolor=color, edgecolor="none")
    world_xmin, world_ymin, world_xmax, world_ymax = locator.loc["ocean"].bounds
    inset.set(xlim=(world_xmin * 1.02, world_xmax * 1.02),
              ylim=(world_ymin * 1.03, world_ymax * 1.03), xticks=[], yticks=[])
    locator.loc[["ocean"]].boundary.plot(ax=inset, color="#b6c1c7", linewidth=.4, zorder=20)
    inset.set_axis_off()

    # Source-script viewport after 10x10 coarsening, mainland clipping and its 0.2-degree margin.
    ecuador_bounds = (-81.28272455035447, -5.214041773029808,
                       -74.98928844119142, 1.6681977604217708)
    # Crop at the published PNG's frame centres so its rasterized coordinate labels are excluded.
    ecuador_image = plt.imread(original_map)[222:3876, 222:3563].copy()
    # Replace only the printed legend letters on their existing white background.
    # The archived composite and its coloured swatches remain unchanged.
    for y0, y1 in [(3230, 3338), (3380, 3489), (3530, 3640)]:
        ecuador_image[y0-222:y1-222, 2415-222:3405-222] = 1.
    west, south_edge, east, north = ecuador_bounds
    ecuador_width = map_height * (east - west) / (north - south_edge)
    ecuador = fig.add_axes([ecuador_left / width, map_bottom / height, ecuador_width / width, map_height / height])
    ecuador.imshow(ecuador_image, extent=(west, east, south_edge, north), origin="upper", interpolation="none")
    source_pixel_pt = ecuador_width * MM / ecuador_image.shape[1]
    for baseline, label in [(3313, 'R: VV_dB'), (3464, 'G: VH_dB'), (3614, 'B: VV_glcm_CONTR')]:
        ecuador.text((2418-222)/3341, 1-(baseline-222)/3654, label,
                     transform=ecuador.transAxes, ha='left', va='baseline',
                     fontfamily='Arial', fontsize=25.2*300/72*source_pixel_pt)
    map_axes(ecuador, ecuador_bounds, [-81, -80, -79, -78, -77, -76, -75], [-5, -4, -3, -2, -1, 0, 1], "right")
    ecuador.tick_params(axis="x", top=True, bottom=True, labeltop=True, labelbottom=True)
    for tick in ecuador.yaxis.get_major_ticks():
        tick.label2.set_verticalalignment('bottom')
    ecuador.grid(False)  # The original source image already contains the same geographic grid.
    ecuador.text(.965, .97, "(c)", transform=ecuador.transAxes, ha="right", va="top",
                 fontweight="bold", bbox=dict(facecolor="white", edgecolor="none", alpha=.85, pad=.8))
    ecuador.text(.11, .85, "Pacific\nOcean", transform=ecuador.transAxes,
                 ha="center", va="center", fontsize=7, fontstyle="italic",
                 color="#406d82", linespacing=1.2)

    tile_polygons = {}
    connector_layout = []
    map_panel_sizes = {'c': [ecuador_width,map_height], 'd': [south_width,map_height]}
    tile_ticks = {"17MQV": ([-79, -78.5], [-.75, -.25]),
                  "17MPU": ([-80, -79.5], [-1.75, -1.25])}
    for tile, bottom, label in [("17MQV", 41.8, "a"), ("17MPU", map_bottom, "b")]:
        item = tile_receipt["tiles"][tile]
        tile_ax = fig.add_axes([5.5 / width, bottom / height, 37 / width, 37 / height])
        map_panel_sizes[label] = [37.,37.]
        tile_ax.imshow(plt.imread(RUN / "mqv" / item["file"]),
                       extent=item["imshow_extent"], origin="upper", interpolation="none")
        map_axes(tile_ax, item["bounds_wsen"], *tile_ticks[tile], "left")
        tile_ax.set_anchor("W")
        if label == "b":
            tile_ax.xaxis.tick_bottom()
        tile_ax.text(.97, .03, tile, transform=tile_ax.transAxes, ha="right", va="bottom",
                     fontsize=7, bbox=dict(facecolor="white", edgecolor="none", alpha=.85, pad=1))
        tile_ax.text(.035, .97, f"({label})", transform=tile_ax.transAxes, va="top", fontweight="bold",
                     bbox=dict(facecolor="white", edgecolor="none", alpha=.85, pad=.8))
        polygon = shape(json.loads(tile_geometry_paths[tile].read_text())["geometry"])
        tile_polygons[tile] = polygon.__geo_interface__
        gpd.GeoSeries([polygon], crs="EPSG:4326").boundary.plot(ax=ecuador, color="black", linewidth=1.2, zorder=12, aspect=None)
        if extra_width:
            start = fig.transFigure.inverted().transform(ecuador.transData.transform(
                (polygon.bounds[0],polygon.centroid.y))) * [width,height]
            tip = np.array([43.5,bottom+37*(.36 if label=='a' else .93)])
            assert tip[0]-42.5 == 1 and tip[0] < ecuador_left < start[0]
            connector = ConnectionPatch(xyA=start/[width,height],xyB=tip/[width,height],
                                        coordsA=fig.transFigure,coordsB=fig.transFigure,
                                        arrowstyle='-|>',mutation_scale=9,linewidth=1.2,color='black',
                                        shrinkA=0,shrinkB=0,clip_on=False,zorder=20)
            connector.set_path_effects([pe.Stroke(linewidth=2.1,foreground='white'),pe.Normal()])
            fig.add_artist(connector)
            assert connector.get_zorder() > max(item.get_zorder() for item in fig.axes)
            connector_layout.append(dict(tile=tile,start_mm=start.tolist(),tip_mm=tip.tolist(),
                                         continuous=True,zorder=connector.get_zorder(),above_map_axes=True,
                                         c_border_gap_each_side_mm=0,tile_border_clearance_mm=1))
        else:
            connector = ConnectionPatch(xyA=(polygon.bounds[0], polygon.centroid.y), coordsA=ecuador.transData,
                                        xyB=(1, .36 if label == "a" else .93), coordsB=tile_ax.transAxes,
                                        arrowstyle="-|>", mutation_scale=8, linewidth=1.2,
                                        color="black", shrinkA=1, shrinkB=2, clip_on=False, zorder=15)
            connector.set_path_effects([pe.Stroke(linewidth=2.1, foreground="white"), pe.Normal()])
            fig.add_artist(connector)
    fig.savefig(output / "Figure5_maps.pdf", dpi=600)
    fig.savefig(output / "Figure5_maps.png", dpi=300)
    plt.close(fig)

    maps = fitz.open(output / "Figure5_maps.pdf")
    # Distinct embedded subsets otherwise collide with the unchanged crop-series fonts.
    for xref in range(1, maps.xref_length()):
        for key in ["BaseFont", "FontName"]:
            kind, name = maps.xref_get_key(xref, key)
            if kind == "name" and "+" in name:
                maps.xref_set_key(xref, key, "/FIVMAP+" + name.split("+", 1)[1])
    crops = fitz.open(crop_dir / "Figure5_crop_timeseries.pdf")
    crop_height = crops[0].rect.height / MM
    assert abs(crops[0].rect.width / MM - width) < .001
    result = fitz.open()
    page = result.new_page(width=width * MM, height=(height + crop_height) * MM)
    page.show_pdf_page(fitz.Rect(0, 0, width * MM, height * MM), maps, 0)
    page.show_pdf_page(fitz.Rect(0, height * MM, width * MM,
                               (height + crop_height) * MM), crops, 0)
    assert all(f"({letter})" in page.get_text() for letter in ['a','b','c','d',*crop_receipt['panel_labels']])
    target = output / "Figure5_products_timeseries.pdf"
    result.save(target, garbage=4, deflate=True)
    result.close();maps.close();crops.close()
    # Reusing a renderer across exports can hide subset glyphs; isolate each raster export.
    for suffix, dpi in [("", 300), ("_preview", 144)]:
        subprocess.run([sys.executable, "-c", """
import fitz, sys
with fitz.open(sys.argv[1]) as doc:
    doc[0].get_pixmap(dpi=int(sys.argv[3]), alpha=False).save(sys.argv[2])
""", str(target), str(output / (target.stem + suffix + ".png")), str(dpi)], check=True)
    source_paths = [Path(__file__), original_map, south_png, SOUTH_MAP / "map_acceptance.json",
                    south_review_path, boundary_path, coastline_path,
                    *tile_geometry_paths.values(),
                    ROOT / "maps/ecuador/source_provenance.json",
                    RUN / "mqv/tile_rgb_receipt.json", crop_dir / "Figure5_crop_timeseries.pdf",
                    CONTEXT / "ne_110m_admin_0_countries.geojson", CONTEXT / "ecuador_mainland.parquet"]
    if coastline_scale == "50m":
        source_paths.append(RUN / "inputs/south_america_coastline_50m_provenance.json")
    receipt = {"status": "south_america_cartographic_preview", "manuscript_updated": False, "figure_size_mm": [width, height + crop_height],
               "top_row_left_to_right": ["a: 17MQV above b: 17MPU", "c: published mainland Ecuador source with vector axes and tile outlines", "d: South America 2026 Q1 TV/contrast mosaic"],
               "top_row_frame_height_mm": map_height, "map_to_curve_frame_gap_mm": map_bottom + crop_receipt["axes_top_margin_mm"],
               "coordinate_font_pt": 7., "aligned_left_edge_mm": 5.5, "tile_panel_gap_mm": 1., "b_longitude_axis": "bottom",
               "c_d_longitude_axes": "top and bottom",
               "c_right_latitude_labels": "All labels extend upward from their ticks; longitude labels remain centred",
               "c_d_panel_labels": "upper right", "ecuador_ocean_label": "Pacific Ocean",
               "ecuador_viewport_wsen": ecuador_bounds, "ecuador_source_crop_xyxy": [222, 222, 3563, 3876],
               "tile_locator_polygons": tile_polygons, "tile_ticks_lon_lat": tile_ticks,
               "map_panel_sizes_mm": map_panel_sizes,
               "map_column_gaps_mm": [ecuador_left-42.5,south_left-ecuador_left-ecuador_width],
               "connectors": connector_layout,
               "bottom_panels": crop_receipt.get('panels'), "crop_height_mm": crop_height,
               "tile_rgb": tile_receipt, "south_america": {
                   "source_crop_xyxy": south_crop, "source_extent_wesn": south_extent,
                   "display_extent_wesn": display_extent, "source_crs": "EPSG:6933",
                   "display_crs": "EPSG:4326", "display_resampling": "nearest",
                   "display_shape_hw": [display_height, display_width],
                   "overview_resolution_m": 300, "native_resolution_m": 30,
                   "month_priority": ["2026-01", "2026-02", "2026-03"], "tiles": 2093,
                   "source_file_and_stretch_unchanged": True, "gap_filling": False,
                   "panel_width_mm": south_width, "panel_height_mm": map_height,
                   "viewport_wsen": viewport, "ocean_color": ocean_color,
                   "ocean_background_pixels": int(ocean.sum()), "ocean_labels": ["Pacific Ocean", "Atlantic Ocean"],
                   "atlantic_label_position": "upper right", "display_scale_vs_previous": 1.,
                   "horizontal_alignment": "mainland bounding-box center",
                   "outline": {"color": "#303030", "width_pt": .28, "zorder": 2,
                               "dataset_scale": coastline_scale, "scope": "cartographic overview outline"},
                   "layer_order": {"mosaic": 0, "continental_outline": 2,
                                   "ecuador_boundary": 3, "ecuador_locator_box": 4},
                   "context_basemap": {"land": "#f0f1ed", "borders": "#9aa6ac", "layer": "below source mosaic"},
                   "world_locator": {"background": "white", "frame": "Robinson curved outline", "land": "#dce1e3",
                                     "south_america": "#b1c42f", "ecuador": "#b6534d"},
                   "limitations": "Visible cross-track tonal differences and true source gaps retained.",
                   "acceptance": south_receipt},
               "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths}}
    receipt['historical_ecuador_renderer'] = json.loads((ROOT / 'maps/ecuador/source_provenance.json').read_text())
    (output / "figure_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(target)


def map_axes(ax, bounds, xticks, yticks, latitude_side):
    west, south, east, north = bounds
    ax.set(xlim=(west, east), ylim=(south, north), xticks=xticks, yticks=yticks)
    ax.set_aspect("equal", adjustable="box")
    ax.xaxis.tick_top()
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: "0°" if v == 0 else f"{abs(v):.2f}".rstrip("0").rstrip(".") + f"°{'W' if v < 0 else 'E'}"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: "0°" if v == 0 else f"{abs(v):.2f}".rstrip("0").rstrip(".") + f"°{'S' if v < 0 else 'N'}"))
    ax.tick_params(axis="both", length=1.5, width=.5, labelsize=7, pad=1)
    ax.tick_params(axis="y", labelrotation=90, labelleft=latitude_side == "left", labelright=latitude_side == "right")
    if latitude_side == "right":
        ax.yaxis.tick_right()
    ax.grid(color="#808080", linestyle="--", linewidth=.4, alpha=.65)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=RUN)
    parser.add_argument('--coastline-scale', choices=['110m', '50m'], default='110m')
    parser.add_argument('--crop-dir', type=Path, default=RUN / 'crops')
    parser.add_argument('--source-component', type=Path, help='Extracted Ecuador component directory; overrides the historical receipt path')
    args = parser.parse_args()
    main(args.out, args.coastline_scale, args.crop_dir, args.source_component)
