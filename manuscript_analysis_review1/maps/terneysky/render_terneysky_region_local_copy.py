"""Mosaic accepted track-specific monthly products before TV/GLCM and district masking."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import importlib.util
import json
import sys
import time

import geopandas as gpd
import numpy as np
from PIL import Image
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import Affine, array_bounds
from rasterio.warp import calculate_default_transform, reproject, Resampling
import xarray as xr


TEXTURE = {"inputs": ["VV_dB"], "metrics": ["contrast"], "window_size": 5,
           "distance": 1, "angles": [0, 90], "average_angles": True,
           "levels": 16, "vv_db_range": [-25, 5]}


def main():
    root = Path(sys.argv[1])
    settings = json.loads((root / "job_base.json").read_text())
    boundary_path = root / settings.get("boundary_file", "terneysky_boundary.geojson")
    epsg = settings.get("mosaic_epsg", 32653)
    direction = settings["flight_direction"]
    period = settings.get("period", "2025-07")
    month_key = period.replace("-", "")
    prefix = settings.get("output_prefix", "Terneysky")
    output = root / "output"
    output.mkdir(exist_ok=True)
    started = time.monotonic()
    module = root / "asf_array_processing.py"
    spec = importlib.util.spec_from_file_location("frozen_array_processing", module)
    processing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(processing)
    selection = json.loads((root / "production_selection.json").read_text())
    boundary = gpd.read_file(boundary_path)
    geometry = boundary.to_crs(epsg)
    xmin, ymin, xmax, ymax = geometry.total_bounds
    left, bottom = np.floor(np.array([xmin, ymin])/30)*30-64*30
    right, top = np.ceil(np.array([xmax, ymax])/30)*30+64*30
    transform = Affine(30, 0, left, 0, -30, top)
    shape = (round((top-bottom)/30), round((right-left)/30))
    vv, vh = [np.full(shape, np.nan, dtype="float32") for _ in range(2)]
    owner = np.zeros(shape, dtype="uint16")
    records = []
    print("MOSAIC", shape, flush=True)
    for job in selection["jobs"]:
        tile, track = job["tile"], job["track"]
        source = Path(job["root"]) / tile
        store = source / f"smonthly_{direction}/zarr/s1grits_smonthly_{tile}_{direction}_TK{track}.zarr"
        ds = xr.open_zarr(store, consolidated=False, chunks=None)
        assert ds.sizes["time"] == 1 and str(ds.time.values[0]).startswith(period)
        assert ds.attrs["geometry_group_id"] == f"{tile}_{direction}_TK{track}"
        assert ds.attrs["product_variant"] == "smonthly_raw_nanmedian"
        a, b = ds.VV_dB.isel(time=0).values, ds.VH_dB.isel(time=0).values
        common = np.isfinite(a) & np.isfinite(b)
        a[~common], b[~common] = np.nan, np.nan
        projected = np.full((2, *shape), np.nan, dtype="float32")
        for values, target in zip([a,b], projected):
            reproject(values, target, src_transform=Affine(*ds.attrs["transform"]), src_crs=ds.attrs["crs"],
                      src_nodata=np.nan, dst_transform=transform, dst_crs=epsg, dst_nodata=np.nan,
                      resampling=Resampling.nearest, tolerance=0.0, ERROR_THRESHOLD=0.0, num_threads=2)
        use = np.isfinite(projected).all(axis=0) & ~np.isfinite(vv)
        vv[use], vh[use] = projected[0][use], projected[1][use]
        owner[use] = track
        records.append({"tile": tile, "track": track, "store": str(store), "source_crs": ds.attrs["crs"],
                        "new_mosaic_pixels": int(use.sum()), "grid_id": ds.attrs["grid_id"],
                        "metadata_sha256": hashlib.sha256((store/"zarr.json").read_bytes()).hexdigest()})
        ds.close()
        del projected, a, b, common, use
        print("GROUP", tile, track, records[-1]["new_mosaic_pixels"], flush=True)
    inside = geometry_mask(geometry.geometry, shape, transform, invert=True)
    raw_valid = inside & np.isfinite(vv) & np.isfinite(vh)
    print("SOURCE_SUPPORT", int(raw_valid.sum()), int(inside.sum()), flush=True)
    for band in [vv, vh]:
        band[:] = 10*np.log10(processing.despeckle_2d(10**(band/10), tv_kwargs={"reg_param": 5.0}))
        print("TV", time.monotonic()-started, flush=True)
    textures, names = processing.compute_glcm_texture_bands(vv, vh, TEXTURE)
    assert names == ["VV_glcm_CONTR"]
    texture = textures[0]
    valid = raw_valid & np.isfinite(vv) & np.isfinite(vh) & np.isfinite(texture)
    bands = [vv, vh, texture]
    for band in bands:
        band[~valid] = np.nan
    profile = dict(driver="GTiff", width=shape[1], height=shape[0], crs=epsg, transform=transform,
                   tiled=True, compress="deflate", BIGTIFF="IF_SAFER")
    with rasterio.open(output / f"{prefix}_{month_key}_VV_VH_CONTR_30m.tif", "w", **profile, count=3, dtype="float32", nodata=np.nan, predictor=3) as dst:
        for i, (band, name) in enumerate(zip(bands, ["VV_dB", "VH_dB", "VV_glcm_CONTR"]), 1):
            dst.write(band, i)
            dst.set_band_description(i, name)
    owner[~raw_valid] = 0
    with rasterio.open(output / f"{prefix}_{month_key}_owner_track_30m.tif", "w", **profile, count=1, dtype="uint16", nodata=0) as dst:
        dst.write(owner, 1)
    bounds = array_bounds(*shape, transform)
    base, _, _ = calculate_default_transform(epsg, 4326, shape[1], shape[0], *bounds)
    dest, width, height = calculate_default_transform(epsg, 4326, shape[1], shape[0], *bounds,
                                                      resolution=(base.a*3, abs(base.e)*3))
    display = np.full((3, height, width), np.nan, dtype="float32")
    for source, target in zip(bands, display):
        reproject(source, target, src_transform=transform, src_crs=epsg, src_nodata=np.nan,
                  dst_transform=dest, dst_crs=4326, dst_nodata=np.nan, resampling=Resampling.average)
    display_inside = geometry_mask(boundary.to_crs(4326).geometry, (height, width), dest, invert=True)
    display_valid = display_inside & np.isfinite(display).all(axis=0)
    stretch = json.loads((root / "ecuador_fixed_stretch.json").read_text())
    limits = [stretch["vrt_percentiles"][k] for k in ("r", "g", "b")]
    rgb = np.stack([np.clip((band-lo)/(hi-lo), 0, 1)**3 for band, (lo,hi) in zip(display, limits)], axis=-1)
    rgba = np.dstack([np.nan_to_num(rgb), display_valid.astype("float32")])
    Image.fromarray(np.rint(rgba*255).astype("uint8")).save(output / f"{prefix}_panel.png")
    west, south, east, north = array_bounds(height, width, dest)
    receipt = {"completed_utc": datetime.now(timezone.utc).isoformat(), "elapsed_seconds": time.monotonic()-started,
        "region": settings.get("region_name", "Terneysky District"),
        "boundary_source": settings.get("boundary_source", "geoBoundaries gbOpen RUS ADM2, OpenStreetMap/Wambacher, 2017"),
        "period": period, "direction": direction, "groups": records, "extent": [west,east,south,north],
        "native_shape": shape, "native_polygon_pixels": int(inside.sum()), "native_source_valid_pixels": int(raw_valid.sum()),
        "native_source_valid_fraction": float(raw_valid.sum()/inside.sum()), "native_render_valid_pixels": int(valid.sum()),
        "owner_counts": {str(t): int((owner==t).sum()) for t in selection["mosaic_priority"]},
        "display_alpha_outside_boundary": int(np.count_nonzero(rgba[~display_inside,3])),
        "mosaic_rule": f"Tracks {selection['mosaic_priority']}; sorted tiles; first valid common VV/VH; nearest exact reprojection to EPSG:{epsg}; TV/GLCM after mosaic",
        "texture": TEXTURE, "tv_reg_param": 5, "gamma_exponent": 3, "stretch": limits,
        "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in [module,boundary_path,root/"job_base.json",Path(__file__)]}}
    (output / "panel_receipt.json").write_text(json.dumps(receipt, indent=2))
    print("RENDER COMPLETE", receipt["native_source_valid_fraction"], flush=True)


if __name__ == "__main__":
    main()
