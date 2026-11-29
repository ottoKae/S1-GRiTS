"""Rebuild Figure 2 from its original local inputs, resolving annual crop classes.

Reads supplied vector and terrain inputs without downloading data.
"""
from pathlib import Path
import argparse
import json
import os

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle, ConnectionPatch
from matplotlib.ticker import FuncFormatter
from matplotlib.transforms import ScaledTranslation
import matplotlib.patheffects as pe
from matplotlib.colors import ListedColormap, LightSource
import numpy as np
import rasterio
import pyogrio
from rasterio.plot import plotting_extent
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.warp import reproject, Resampling
from affine import Affine
from shapely.geometry import shape
from shapely.geometry import box

ROOT = Path(os.environ.get('S1GRITS_REPLAY_ROOT', Path(__file__).resolve().parents[1]))
OUT = ROOT / "experiments/figure2-paddy-20261125"
DATA = ROOT / 'inputs/maps/dataset'
EC = DATA / "Ecuador"
TIFF = ROOT / 'inputs/maps/terrain'
COLORS = {"Oil Palm": "#E68624", "Banana": "#F4D03F", "Paddy": "#7E3706",
          "Maize": "#397DB8", "Soybean": "#9564AC", "Teak": "red"}
CLASSES = {"Paddy": "ARROZ", "Maize": "MAIZ AMARILLO DURO", "Soybean": "SOYA"}
MAG_COLORS = {"Native forest": "#82AD88", "Páramo": "#9E9CBF"}
MAG_CLASSES = {"Native forest": "BOSQUE NATIVO", "Páramo": "PARAMO"}


def main():
    global DATA, EC, TIFF, OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mag2020", action="store_true", help="Supplement maps with MAG native forest and páramo")
    parser.add_argument("--mqv", action="store_true", help="Add 17MQV as a third panel on the right")
    parser.add_argument('--display-vectors', type=Path, help='Frozen display-layer GeoPackage from the map addendum')
    parser.add_argument('--dataset', type=Path, default=DATA)
    parser.add_argument('--terrain', type=Path, default=TIFF)
    parser.add_argument('--land', type=Path, default=ROOT / 'inputs/maps/natural_earth/ne_10m_land.shp')
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    DATA, EC, TIFF, OUT = args.dataset, args.dataset / 'Ecuador', args.terrain, args.out
    OUT.mkdir(parents=True, exist_ok=True)
    if args.display_vectors:
        country = gpd.read_file(args.display_vectors, layer='country')
        tile = gpd.read_file(args.display_vectors, layer='tile')
        amazonia = gpd.read_file(args.display_vectors, layer='amazonia')
        land = gpd.read_file(args.display_vectors, layer='land')
        crops = {name: gpd.read_file(args.display_vectors, layer='crop_' + str(i))
                 for i, name in enumerate(COLORS)}
        supplements = ({name: gpd.read_file(args.display_vectors, layer='supplement_' + str(i))
                        for i, name in enumerate(MAG_CLASSES)} if args.mag2020 else {})
        bounds = country.total_bounds + np.array([-.05, -.05, .05, .05])
    else:
        country = gpd.read_file(DATA / "Ecuador_0_without_islands/Ecuador_0_without_islands.shp").to_crs(4326)
        tile = gpd.read_file(EC / "MGRS_17MPU_Boundary_4326/MGRS_17MPU_Boundary_4326.shp").to_crs(4326)
        bounds = country.total_bounds + np.array([-.05, -.05, .05, .05])
        crops = {
            "Oil Palm": gpd.read_file(EC / "shp_estimacion_cultivo_palma_aceitera_2020/FA_TIERRA_AGROPECUARIA/EA010_CULTIVO_PALMA_ACEITERA_2020_A.shp").to_crs(4326),
            "Banana": gpd.read_file(EC / "catastro_bananero_v2/L_REGISTROS_ADMINISTRATIVOS.gdb", layer="CATASTRO_BANANERO_A").to_crs(4326),
        }
        annual_path = EC / "mag_estimacionessegundoperiodo_2021/FA_TIERRA_AGROPECUARIA/EA010_CULTIVO_PERIODO2_2021_A.shp"
        annual = gpd.read_file(annual_path).to_crs(4326)
        for label, code in CLASSES.items():
            crops[label] = annual.loc[annual.ncu == code]
        teak = gpd.read_file(EC / "shp_plantacion_forestal_2025/FC001_PLANTACION_FORESTAL_2025_A.shp").to_crs(4326)
        crops["Teak"] = teak.loc[teak.nco == "TECA"]
        amazonia = gpd.read_file(EC / "amazonia_boundary_Amazonia _sensuStricto/amazonia_boundary_Amazonia _sensuStricto.shp").to_crs(4326)
        land = gpd.read_file(args.land, bbox=tuple(bounds)).to_crs(4326)
        land = gpd.clip(land, box(*bounds))
        supplements = {}
        mag_path = EC / "gdb_cobertura_tierra_2020/MINISTERIO_AGRICULTURA_GANADERIA/F_COBERTURA_USO_TIERRA.gdb"
        if args.mag2020:
            print("Reading MAG 2020 native forest and páramo...", flush=True)
            # Buffer FileGDB's many small reads without creating another source archive.
            pyogrio.set_gdal_config_options({"VSI_CACHE": True, "VSI_CACHE_SIZE": 128_000_000})
            where = "niv2 IN (" + ",".join(f"'{code}'" for code in MAG_CLASSES.values()) + ")"
            mag = pyogrio.read_dataframe(mag_path, layer="SC_COBERTURA_TIERRA_A",
                                         columns=["niv2"], where=where).to_crs(4326)
            print("MAG selected features loaded: " + str(len(mag)), flush=True)
            for label, code in MAG_CLASSES.items():
                supplements[label] = mag.loc[mag.niv2 == code]
            print("MAG layers ready: " + str({k: len(v) for k, v in supplements.items()}), flush=True)
    if args.mqv:
        mqv_geometry = ROOT / "experiments/17mqv-science-20261118/deployment/planning/17MQV_geometry.json"
        mqv_bounds = shape(json.loads(mqv_geometry.read_text())["geometry"]).bounds
        mqv_hillshade = prepare_mqv_hillshade(mqv_bounds)
    plt.rcParams.update({"font.family": "Arial", "font.size": 9,
                         "pdf.fonttype": 42, "ps.fonttype": 42})
    fig = plt.figure(figsize=(11.1 if args.mqv else 7.5, 4.12), facecolor="white")
    xscale = 7.5 / 11.1 if args.mqv else 1
    left = fig.add_axes([.033 * xscale, .09, .455 * xscale, .835])
    right = fig.add_axes([.511 * xscale, .035, .458 * xscale, .92])
    draw_map(left, tile.total_bounds, TIFF / "17MPU_Esri_Hillshade_Zoom10.tif", land, amazonia, crops, supplements, country)
    draw_map(right, bounds, TIFF / "S1_GRiTS_Ecuador_Copernicus_Hillshade_Expanded.tif", land, amazonia, crops, supplements, country)
    country.boundary.plot(ax=right, color="black", linewidth=.65, zorder=5)
    left.set_aspect("auto")
    right.set_aspect("auto")
    left.set_xticks(np.arange(-80, -79.19, .2))
    left.set_yticks(np.arange(-1.8, -.99, .2))
    right.set_xticks(np.arange(-81, -75, 1))
    right.set_yticks(np.arange(-4, 2, 1))
    map_axes = [left, right]
    detail_axes = [left]
    if args.mqv:
        third = fig.add_axes([7.48 / 11.1, .09, .455 * xscale, .835])
        draw_map(third, mqv_bounds, mqv_hillshade, land, amazonia, crops, supplements, country)
        third.set_aspect("auto")
        third.set_xticks(np.arange(-79.1, -78.29, .2))
        third.set_yticks(np.arange(-.8, -.19, .2))
        map_axes.append(third)
        detail_axes.append(third)
    for ax in map_axes:
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{abs(v):g}°W"))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: "0°" if abs(v) < 1e-8 else f"{abs(v):g}°{'S' if v < 0 else 'N'}"))
        ax.tick_params(length=0, pad=1.5)
        ax.tick_params(axis="y", labelrotation=90)
        # Keep coordinates and gridlines above the map's rasterization threshold.
        ax.xaxis.set_zorder(6)
        ax.yaxis.set_zorder(6)
    for ax in detail_axes:
        ax.tick_params(top=True, labeltop=True, bottom=True, labelbottom=True)
        # Match the visible glyph gap above and below the frame, not just tick padding.
        for tick in ax.xaxis.get_major_ticks():
            tick.label1.set_transform(tick.label1.get_transform() +
                                      ScaledTranslation(0, -1.6 / 72, fig.dpi_scale_trans))
        ax.grid(color="black", linestyle="--", linewidth=.65, alpha=.8, zorder=6)
        for spine in ax.spines.values():
            spine.set_linewidth(1.4)
    right.tick_params(top=True, labeltop=True, bottom=False, labelbottom=False,
                      left=False, labelleft=False, right=True, labelright=True)
    right.tick_params(axis="y", pad=1)
    if args.mqv:
        third.tick_params(axis="y", left=False, labelleft=False, right=True, labelright=True)
    right.grid(color="gray", linestyle="--", linewidth=.65, alpha=.4, zorder=6)
    for spine in right.spines.values():
        spine.set_linewidth(.6)
        spine.set_color("#555555")
    minx, miny, maxx, maxy = tile.total_bounds
    right.add_patch(Rectangle((minx, miny), maxx-minx, maxy-miny,
                              fill=False, edgecolor="black", linewidth=1.3, zorder=9))
    for y in (miny, maxy):
        fig.add_artist(ConnectionPatch(xyA=(maxx, y), coordsA=left.transData,
                                       xyB=(minx, y), coordsB=right.transData,
                                       color="black", linewidth=1.3, zorder=8))
    if args.mqv:
        west, south, east, north = mqv_bounds
        right.add_patch(Rectangle((west, south), east-west, north-south,
                                  fill=False, edgecolor="black", linewidth=1.3, zorder=9))
        for y in (south, north):
            right.add_artist(ConnectionPatch(xyA=(east, y), coordsA=right.transData,
                                           xyB=(west, y), coordsB=third.transData,
                                           color="black", linewidth=1.3, zorder=8))
    for text, x, y in [("PACIFIC OCEAN", .035, .952), ("ANDES", .535, .942)]:
        right.text(x, y, text, transform=right.transAxes, fontsize=8.5, fontstyle="italic", zorder=10)
    right.text(.97, .365, "AMAZONIA", transform=right.transAxes, ha="right",
               fontsize=8.5, fontstyle="italic", zorder=10)
    legend_colors = (MAG_COLORS if args.mag2020 else {}) | COLORS
    legend_labels = ["Alpine plant" if n == "Páramo" else n for n in legend_colors]
    legend = right.legend(handles=[Patch(facecolor=c, label=n) for n, c in zip(legend_labels, legend_colors.values())],
                          title="Land Class",
                          loc="lower right", bbox_to_anchor=(.82, .005),
                          fontsize=8.2, title_fontsize=8.5, labelspacing=.06,
                          borderpad=.4, handlelength=.8, handletextpad=.4,
                          framealpha=1, fancybox=False, edgecolor="#777777")
    legend.get_title().set_fontweight("bold")
    legend.get_frame().set_linewidth(.5)
    legend.set_zorder(30)
    panel_labels = [(left, "(a)", .02, "left"), (right, "(b)", .98, "right")]
    if args.mqv:
        panel_labels.append((third, "(c)", .02, "left"))
    for ax, label, x, ha in panel_labels:
        ax.text(x, .98, label, transform=ax.transAxes, va="top", ha=ha,
                fontsize=11, fontweight="bold", color="#111111", zorder=40,
                path_effects=[pe.withStroke(linewidth=2, foreground="white")])
    stem = OUT / ("Figure2-Ecuador-17MPU-MAG2020" if args.mag2020 else "Figure2-Ecuador-17MPU-six-crops")
    if args.mqv:
        stem = stem.with_name(stem.name + "-17MQV")
    if args.mag2020:
        stem = stem.with_name(stem.name + "-eight-types")
    fig.savefig(stem.with_suffix(".pdf"), dpi=450, bbox_inches="tight", pad_inches=.025)
    fig.savefig(stem.with_suffix(".png"), dpi=200, bbox_inches="tight", pad_inches=.025)
    plt.close(fig)
    receipt = {"annual_source": str(args.display_vectors or annual_path),
               "annual_class_field": "preselected display layers" if args.display_vectors else "ncu",
               "annual_class_counts": {k: len(crops[k]) for k in CLASSES},
               "colors": COLORS, "legend_labels": legend_labels,
               "hillshade": "Original two raster backgrounds retained; legend omitted",
               "original_notebook": "Figs_S1_Ecuador_研究区制图_DEN_Crops(tiles).ipynb, cells 10 and 14",
               "layout": "Reconstructed paired layout from original source data; original PDF unchanged"}
    if args.mag2020:
        receipt.update({"supplement_source": str(args.display_vectors or mag_path),
                        "supplement_layer": "supplement_0 / supplement_1" if args.display_vectors else "SC_COBERTURA_TIERRA_A",
                        "supplement_field": "niv2", "supplement_classes": MAG_CLASSES,
                        "supplement_colors": MAG_COLORS,
                        "supplement_source_features": {k: len(v) for k, v in supplements.items()},
                        "display_raster": "2200 pixels wide per panel; two MAG categorical codes burned then masked to mainland; not an analysis raster",
                        "display_priority": "Six existing crop classes above MAG; white underlay prevents underlying class colors blending into crops",
                        "q2_analysis": "Unchanged; no analysis or inference performed"})
    receipt_name = "render_receipt_MAG2020.json" if args.mag2020 else "render_receipt.json"
    if args.mqv:
        receipt.update({"layout": "17MPU (a), mainland Ecuador (b), 17MQV (c); equal-sized detail panels",
                        "17MQV_geometry": str(mqv_geometry), "17MQV_hillshade": str(mqv_hillshade),
                        "17MQV_hillshade_source": "Existing Copernicus GLO-30 terrain array; 315 degree azimuth, 45 degree altitude; display only"})
        receipt_name = receipt_name.replace(".json", "_17MQV.json")
    if args.mag2020:
        receipt_name = receipt_name.replace(".json", "_eight_types.json")
    (OUT / receipt_name).write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    print(stem.with_suffix(".pdf"))


def draw_map(ax, bounds, raster_path, land, amazonia, crops, supplements, country):
    minx, miny, maxx, maxy = bounds
    # One raster pass keeps imshow layers aligned in the mixed-mode PDF backend.
    ax.set_rasterization_zorder(4)
    ax.set_facecolor("#a8d3ed")
    land.plot(ax=ax, facecolor="white", edgecolor="none", zorder=1)
    with rasterio.open(raster_path) as src:
        data = src.read(1, masked=True).astype(float)
        data = np.ma.masked_where(data == 0, data)
        ax.imshow(data, extent=plotting_extent(src), cmap="gray", origin="upper",
                  interpolation="nearest", alpha=.45, zorder=2)
    region = box(minx, miny, maxx, maxy)
    amazon_subset = amazonia.loc[amazonia.intersects(region)]
    if not amazon_subset.empty and not supplements:
        amazon_subset.plot(ax=ax, facecolor="#C8E6C9", edgecolor="none", alpha=.2, zorder=2.1)
    if supplements:
        print("Rasterizing vegetation context for map bounds: " + str(bounds), flush=True)
        width = 2200
        height = round(width * (maxy-miny) / (maxx-minx))
        transform = from_bounds(minx, miny, maxx, maxy, width, height)
        shapes = []
        for code, frame in enumerate(supplements.values(), 1):
            subset = frame.iloc[frame.sindex.query(region, predicate="intersects")]
            shapes.extend((geom, code) for geom in subset.geometry)
        classes = rasterize(shapes, out_shape=(height, width), transform=transform, dtype="uint8")
        mainland = rasterize([(geom, 1) for geom in country.geometry], out_shape=(height, width),
                             transform=transform, dtype="uint8")
        classes[mainland == 0] = 0
        palette = ListedColormap(["none", *MAG_COLORS.values()])
        ax.imshow(np.ma.masked_equal(classes, 0), extent=(minx, maxx, miny, maxy),
                  origin="upper", interpolation="nearest", cmap=palette, vmin=-.5, vmax=len(MAG_COLORS)+.5,
                  alpha=.65, zorder=2.2)
    for name, frame in crops.items():
        subset = frame.loc[frame.intersects(region)]
        if subset.empty:
            continue
        if supplements:
            subset.plot(ax=ax, facecolor="white", edgecolor="none", zorder=3)
        subset.plot(ax=ax, facecolor=COLORS[name], edgecolor="none", alpha=.9, zorder=3)
    ax.set_xlim(minx, maxx)
    ax.set_ylim(miny, maxy)


def prepare_mqv_hillshade(bounds):
    terrain = ROOT / "experiments/q1-figure7-20261122/combined_dem_01/terrain"
    record = json.loads((terrain / "dem_receipt.json").read_text())["tiles"]["17MQV"]
    dem = np.load(terrain / record["file"])
    grid = record["grid"]
    shade = LightSource(azdeg=315, altdeg=45).hillshade(dem, dx=30, dy=30).astype("float32")
    height, width = 1800, 1800
    transform = from_bounds(*bounds, width, height)
    display = np.full((height, width), np.nan, dtype="float32")
    reproject(shade, display, src_transform=Affine(*grid["transform"]), src_crs=grid["crs"],
              dst_transform=transform, dst_crs="EPSG:4326", dst_nodata=np.nan,
              resampling=Resampling.bilinear)
    output = OUT / "17MQV_Copernicus_hillshade_display.tif"
    with rasterio.open(output, "w", driver="GTiff", height=height, width=width,
                       count=1, dtype="float32", crs="EPSG:4326", transform=transform,
                       nodata=np.nan, compress="deflate") as dst:
        dst.write(display, 1)
    return output


if __name__ == "__main__":
    main()
