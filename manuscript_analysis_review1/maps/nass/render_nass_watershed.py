"""Read accepted monthly stores, mosaic at 30 m, then render the full Nass watershed."""

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import time

import geopandas as gpd
import numpy as np
from PIL import Image
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import Affine, array_bounds
from rasterio.warp import calculate_default_transform, reproject, Resampling
import xarray as xr


TILES = ["09UVA", "09UVB", "09UWA", "09UWB", "09VVC", "09VVD", "09VWC", "09VWD"]
TEXTURE = {"inputs": ["VV_dB"], "metrics": ["contrast"], "window_size": 5,
           "distance": 1, "angles": [0, 90], "average_angles": True,
           "levels": 16, "vv_db_range": [-25, 5]}


def main():
    parser = argparse.ArgumentParser(__doc__)
    for name in ["stage", "bc-root", "boundary", "stretch", "array-module", "output"]:
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    spec = importlib.util.spec_from_file_location("frozen_array_processing", args.array_module)
    processing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(processing)
    boundary = gpd.read_file(args.boundary)
    assert len(boundary) == 1 and int(boundary.iloc[0].NAMED_WATERSHED_ID) == 4962
    geometry = boundary.to_crs(32609)
    xmin, ymin, xmax, ymax = geometry.total_bounds
    left, bottom = np.floor(np.array([xmin, ymin])/30)*30-64*30
    right, top = np.ceil(np.array([xmax, ymax])/30)*30+64*30
    transform = Affine(30, 0, left, 0, -30, top)
    shape = (round((top-bottom)/30), round((right-left)/30))
    print("MOSAIC", shape, flush=True)
    vv, vh = [np.full(shape, np.nan, dtype="float32") for _ in range(2)]
    records = []
    for tile in TILES:
        root = args.bc_root/tile if tile == "09UVB" else args.stage/tile/tile
        store = root/f"smonthly_ASCENDING/zarr/s1grits_smonthly_{tile}_ASCENDING_TK108.zarr"
        ds = xr.open_zarr(store, consolidated=False, chunks=None)
        assert ds.sizes["time"] == 1 and str(ds.time.values[0]).startswith("2025-07")
        assert ds.attrs["geometry_group_id"] == f"{tile}_ASCENDING_TK108"
        assert ds.attrs["crs"] == "EPSG:32609"
        assert ds.attrs["product_variant"] == "smonthly_raw_nanmedian"
        source_transform = Affine(*ds.attrs["transform"])
        assert source_transform.a == 30 and source_transform.e == -30
        static_path, = (root/"static_ASCENDING/zarr").glob("*.zarr")
        static = xr.open_zarr(static_path, consolidated=False, chunks=None)
        assert static.attrs["grid_id"] == ds.attrs["grid_id"]
        assert static.attrs["crs"] == ds.attrs["crs"]
        assert static.attrs["transform"] == ds.attrs["transform"]
        assert np.array_equal(ds.x.values, static.x.values)
        assert np.array_equal(ds.y.values, static.y.values)
        offset = ((source_transform.f-top)/-30, (source_transform.c-left)/30)
        assert np.allclose(offset, np.round(offset), atol=1e-7)
        row, col = map(round, offset)
        r0, c0 = max(0, row), max(0, col)
        r1, c1 = min(shape[0], row+ds.sizes["y"]), min(shape[1], col+ds.sizes["x"])
        subset = ds.isel(time=0, y=slice(r0-row, r1-row), x=slice(c0-col, c1-col))
        a, b = subset.VV_dB.values, subset.VH_dB.values
        common = np.isfinite(a) & np.isfinite(b)
        dest_a, dest_b = vv[r0:r1, c0:c1], vh[r0:r1, c0:c1]
        use = common & ~np.isfinite(dest_a)
        dest_a[use], dest_b[use] = a[use], b[use]
        records.append({"tile": tile, "store": str(store), "static": str(static_path),
                        "grid_id": ds.attrs["grid_id"], "common_pixels_read": int(common.sum()),
                        "new_mosaic_pixels": int(use.sum()), "dynamic_static_aligned": True,
                        "source_metadata_sha256": hashlib.sha256((store/"zarr.json").read_bytes()).hexdigest()})
        print("TILE", tile, records[-1]["new_mosaic_pixels"], flush=True)
        static.close()
        ds.close()
    inside = geometry_mask(geometry.geometry, shape, transform, invert=True)
    raw_valid = inside & np.isfinite(vv) & np.isfinite(vh)
    print("SOURCE_SUPPORT", int(raw_valid.sum()), int(inside.sum()), flush=True)
    for band in [vv, vh]:
        print("TV", time.monotonic()-started, flush=True)
        band[:] = 10*np.log10(processing.despeckle_2d(
            10**(band/10), tv_kwargs={"reg_param": 5.0}))
    print("TEXTURE", time.monotonic()-started, flush=True)
    textures, names = processing.compute_glcm_texture_bands(vv, vh, TEXTURE)
    assert names == ["VV_glcm_CONTR"]
    texture = textures[0]
    valid = raw_valid & np.isfinite(vv) & np.isfinite(vh) & np.isfinite(texture)
    bands = [vv, vh, texture]
    for band in bands:
        band[~valid] = np.nan
    numeric = args.output/"BC_Nass_202507_VV_VH_CONTR_30m.tif"
    with rasterio.open(numeric, "w", driver="GTiff", width=shape[1], height=shape[0],
                       count=3, dtype="float32", crs=32609, transform=transform,
                       nodata=np.nan, tiled=True, compress="deflate", predictor=3, BIGTIFF="IF_SAFER") as dst:
        for i, (band, name) in enumerate(zip(bands, ["VV_dB", "VH_dB", "VV_glcm_CONTR"]), 1):
            dst.write(band, i)
            dst.set_band_description(i, name)
        dst.update_tags(month="2025-07", track=108, direction="ASCENDING",
                        tile_order=json.dumps(TILES), mosaic="first-valid on common VV/VH support",
                        spatial_despeckle="TV-Bregman reg_param=5, after mosaic", texture=json.dumps(TEXTURE))
    bounds = array_bounds(*shape, transform)
    base, _, _ = calculate_default_transform(32609, 4326, shape[1], shape[0], *bounds)
    dest, width, height = calculate_default_transform(
        32609, 4326, shape[1], shape[0], *bounds, resolution=(base.a*3, abs(base.e)*3))
    display = np.full((3, height, width), np.nan, dtype="float32")
    for source, target in zip(bands, display):
        reproject(source, target, src_transform=transform, src_crs=32609, src_nodata=np.nan,
                  dst_transform=dest, dst_crs=4326, dst_nodata=np.nan, resampling=Resampling.average)
    display_inside = geometry_mask(boundary.to_crs(4326).geometry, (height, width), dest, invert=True)
    display_valid = display_inside & np.isfinite(display).all(axis=0)
    stretch_record = json.loads(args.stretch.read_text())
    limits = [stretch_record["vrt_percentiles"][k] for k in ("r", "g", "b")]
    rgb = np.stack([np.clip((band-lo)/(hi-lo), 0, 1)**3 for band, (lo, hi) in zip(display, limits)], axis=-1)
    rgba = np.dstack([np.nan_to_num(rgb), display_valid.astype("float32")])
    Image.fromarray(np.rint(rgba*255).astype("uint8")).save(args.output/"BC_Nass_panel.png")
    west, south, east, north = array_bounds(height, width, dest)
    receipt = {"completed_utc": datetime.now(timezone.utc).isoformat(),
               "elapsed_seconds": time.monotonic()-started, "boundary_name": "Nass River",
               "boundary_id": 4962, "area_km2": float(boundary.iloc[0].AREA_HA/100),
               "tiles": records, "period": "2025-07", "track": 108, "direction": "ASCENDING",
               "native_shape": shape, "native_polygon_pixels": int(inside.sum()),
               "native_source_valid_pixels": int(raw_valid.sum()), "native_render_valid_pixels": int(valid.sum()),
               "native_source_valid_fraction": float(raw_valid.sum()/inside.sum()),
               "extent": [west, east, south, north], "display_shape": [height, width],
               "display_alpha_outside_boundary": int(np.count_nonzero(rgba[~display_inside, 3])),
               "texture": TEXTURE, "tv_reg_param": 5, "gamma_exponent": 3,
               "stretch": limits, "mosaic_rule": "Sorted tile order, common VV/VH, first valid, then TV/GLCM, then watershed mask",
               "upper_clip_fractions": [float(np.mean(a[display_valid]>=hi)) for a, (_, hi) in zip(display, limits)],
               "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in [args.boundary, args.stretch, args.array_module, Path(__file__)]},
               "validation_scope": "Eight monthly stores read over watershed bounding box; static grid and coordinate alignment checked. No full-archive transfer/audit claimed."}
    (args.output/"panel_receipt.json").write_text(json.dumps(receipt, indent=2))
    print("COMPLETE", json.dumps({k: receipt[k] for k in ["elapsed_seconds", "native_source_valid_fraction"]}), flush=True)


if __name__ == "__main__":
    main()
