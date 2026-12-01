"""Reconstruct 37 native Henan tiles from accepted raw monthly VV/VH COGs."""
import os
for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import time

import cv2
import numpy as np
import rasterio
from rasterio.transform import Affine, array_bounds
from rasterio.warp import reproject, Resampling, transform_bounds
from rasterio.windows import Window, bounds as window_bounds, from_bounds


HALO = 64
BLOCK = 512
NAMES = ["VV_dB", "VH_dB", "Ratio", "RVI",
         "VV_glcm_CONTR", "VV_glcm_IDM", "VV_glcm_ENT", "VV_glcm_CORR",
         "VH_glcm_CONTR", "VH_glcm_IDM", "VH_glcm_ENT", "VH_glcm_CORR"]
TV = dict(method="tv_bregman", tv_kwargs={"reg_param": 5.0}, max_valid_value=None,
          min_valid_value=1e-7, interp_method="none", preserve_exterior_mask=True,
          noise_floor_db=-23.0, nan_pad_mode="nearest")
TEXTURE = dict(inputs=["VV_dB", "VH_dB"], metrics=["contrast", "homogeneity", "entropy", "correlation"],
               window_size=5, distance=1, angles=[0, 45, 90, 135], average_angles=True,
               levels=32, vv_db_range=[-25, 5], vh_db_range=[-32, -5])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--tile", help="Process one native tile first; retain all sources for its halo")
    parser.add_argument("--workers", type=int, choices=[1, 2], default=2)
    args = parser.parse_args()
    root = args.root.resolve()
    selection = read(root / "production_selection.json")
    assert read(root / "native_monthly_acceptance.json")["passed"]
    assert selection["period"] == "2025-07" and selection["direction"] == "ASCENDING"
    tiles = sorted(selection["tiles"])
    assert len(set(tiles)) == len(tiles) == 37 and not selection["missing_tiles"]
    assert args.tile is None or args.tile in tiles
    sources = []
    for job in sorted(selection["jobs"], key=lambda j: (int(j["track"]), j["tile"])):
        receipt = read(root / "acceptance" / (job["name"] + ".json"))
        assert receipt["passed"] and receipt["config_sha256"] == job["config_sha256"]
        paths = [Path(p) for p in receipt["validation"]["cogs"]]
        assert len(paths) == 1, f"Expected one accepted monthly COG for {job['name']}"
        source = source_info(paths[0], job["tile"], int(job["track"]))
        assert "smonthly" in str(paths[0]) and selection["period"] in paths[0].name
        sources.append(source)
    assert {s["tile"] for s in sources} == set(tiles)
    module = root / "code_snapshot/asf_array_processing.py"
    contract = dict(version="henan-reconstructed-20261128-v1", historical_pixels_restored=False,
        period=selection["period"], direction=selection["direction"], tiles=tiles,
        selection_sha256=sha(root / "production_selection.json"), sources=sources,
        exporter_sha256=sha(Path(__file__)), processing_sha256=sha(module),
        processing_module=str(module), halo_pixels=HALO, input_units="monthly VV_dB/VH_dB",
        selection_rule="track ascending, tile ascending; first valid common VV/VH",
        reprojection="windowed masked source reads; nearest, ERROR_THRESHOLD=0, tolerance=0",
        target_grid="first accepted native COG of each tile in the same sorted source order",
        tv=TV, tv_internal_domain="dB; isotropic Bregman, weight=1/reg_param, eps=1e-3",
        texture=TEXTURE, ratio="VH/VV in filtered linear power", rvi="4*VH/(VV+VH) in filtered linear power",
        band_names=NAMES, output_nodata=-9999.0, support="No expansion beyond raw common VV/VH mosaic mask; undefined texture remains NoData",
        owner_meaning="Raw common-pixel source track; TV/GLCM neighborhoods may cross track boundaries",
        halo_scope="Finite 64-pixel halo from real neighboring COGs; not claimed equal to province-wide TV")
    contract_hash = hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()
    contract_path = root / "reconstruction_contract.json"
    if contract_path.exists():
        assert read(contract_path) == contract, "Reconstruction contract changed; use a new run root"
    else:
        write(contract_path, contract)
    completed = {}
    for tile in tiles:
        saved = root / "reconstruction_receipts" / (tile + ".json")
        if saved.exists():
            record = read(saved)
            assert record["passed"] and record["contract_sha256"] == contract_hash
            assert all(sha(Path(f["path"])) == f["sha256"] for f in record["outputs"])
            completed[tile] = record
    requested = [args.tile] if args.tile else tiles
    pending = [tile for tile in requested if tile not in completed]
    failures = []
    write(root / "reconstruction_progress.json", dict(stage="processing", complete=len(completed), total=37, pending=pending))
    # Fresh workers make each process peak an actual per-tile resource measurement.
    with ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=1) as pool:
        tasks = {pool.submit(process_tile, root, tile, sources, contract, contract_hash):tile for tile in pending}
        for future in as_completed(tasks):
            tile = tasks[future]
            try:
                completed[tile] = future.result()
            except Exception as error:
                failures.append(dict(tile=tile, error=repr(error)))
            write(root / "reconstruction_progress.json", dict(stage="processing", complete=len(completed), total=37, failures=failures))
    if failures:
        raise RuntimeError(f"Reconstruction failed for {len(failures)} tiles; see reconstruction_progress.json")
    if len(completed) == 37:
        write(root / "reconstruction_acceptance.json", dict(passed=True, tiles=37, period="2025-07", direction="ASCENDING",
              contract_sha256=contract_hash, historical_pixels_restored=False,
              products=[completed[t] for t in tiles], scope="New 12-band reconstruction; not recovered historical pixel values"))
    write(root / "reconstruction_progress.json", dict(stage="complete" if len(completed)==37 else "partial", complete=len(completed), total=37))


def process_tile(root, tile, sources, contract, contract_hash):
    root = Path(root)
    cv2.setNumThreads(1)
    started = time.monotonic()
    out = root / "reconstructed"
    out.mkdir(exist_ok=True)
    filename = f"s1grits_smonthly_{tile}_ASCENDING_2025-07_reconstructed_20261128.tif"
    target = out / filename
    owner_path = out / filename.replace("_reconstructed_", "_owner_track_reconstructed_")
    assert not target.exists() and not owner_path.exists(), "Unreceipted output exists; inspect before replacing it"
    ref = next(s for s in sources if s["tile"] == tile)
    shape = (ref["height"] + 2*HALO, ref["width"] + 2*HALO)
    transform = Affine(*ref["transform"]) * Affine.translation(-HALO, -HALO)
    values, owner, contributions = mosaic_sources(sources, shape, transform, ref["crs"])
    timing = dict(mosaic_s=time.monotonic()-started)
    valid = np.isfinite(values).all(axis=0)
    assert valid[HALO:-HALO, HALO:-HALO].any(), f"No source support for {tile}"
    spec = importlib.util.spec_from_file_location("henan_frozen_processing", contract["processing_module"])
    processing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(processing)
    power = []
    for band in values:
        begin = time.monotonic()
        linear = np.power(10.0, band / 10.0).astype("float32")
        assert np.isfinite(linear[valid]).all() and (linear[valid] > 0).all(), "Invalid dB-to-power conversion"
        result = processing.despeckle_2d(linear, **TV)
        assert np.array_equal(np.isfinite(result), valid), "TV changed original joint support"
        power.append(result)
        timing["VV_tv_s" if len(power)==1 else "VH_tv_s"] = time.monotonic()-begin
    del values, linear, result
    vv, vh = [(10*np.log10(p)).astype("float32") for p in power]
    ratio, rvi = power[1]/power[0], 4*power[1]/(power[0]+power[1])
    del power
    begin = time.monotonic()
    textures, names = processing.compute_glcm_texture_bands(vv, vh, TEXTURE)
    assert names == NAMES[4:]
    timing["glcm_s"] = time.monotonic()-begin
    arrays = [vv, vh, ratio, rvi] + textures
    for band in arrays:
        band[~valid] = np.nan
    clipped = [a[HALO:-HALO, HALO:-HALO] for a in arrays]
    raw_mask = valid[HALO:-HALO, HALO:-HALO]
    owner_core = owner[HALO:-HALO, HALO:-HALO]
    profile = dict(driver="GTiff", width=ref["width"], height=ref["height"], crs=ref["crs"],
                   transform=Affine(*ref["transform"]), tiled=True, blockxsize=256, blockysize=256,
                   compress="deflate", BIGTIFF="IF_SAFER")
    temp = target.with_suffix(".partial.tif")
    begin = time.monotonic()
    with rasterio.open(temp, "w", **profile, count=12, dtype="float32", nodata=-9999, predictor=3) as dst:
        for index, band in enumerate(clipped, 1):
            dst.write(np.where(np.isfinite(band), band, -9999).astype("float32"), index)
        dst.descriptions = tuple(NAMES)
        dst.update_tags(period="2025-07", direction="ASCENDING", tile=tile,
            reconstruction="new_contract_not_historical_restoration", contract_sha256=contract_hash,
            halo_pixels=str(HALO), processing_sha256=contract["processing_sha256"])
    owner_temp = owner_path.with_suffix(".partial.tif")
    with rasterio.open(owner_temp, "w", **profile, count=1, dtype="uint16", nodata=0, predictor=2) as dst:
        dst.write(owner_core, 1)
        dst.set_band_description(1, "owner_track")
        dst.update_tags(contract_sha256=contract_hash, meaning=contract["owner_meaning"])
    stats = []
    with rasterio.open(temp) as dst:
        assert dst.crs == rasterio.crs.CRS.from_string(ref["crs"])
        assert dst.transform == profile["transform"] and dst.shape == raw_mask.shape
        assert dst.descriptions == tuple(NAMES) and dst.dtypes == ("float32",)*12
        for index, expected in enumerate(clipped, 1):
            observed = dst.read(index, masked=True).filled(np.nan)
            assert np.array_equal(observed, expected, equal_nan=True), f"Readback mismatch in {tile} band {index}"
            mask = np.isfinite(observed)
            assert not (mask & ~raw_mask).any(), "Output expanded source support"
            if index <= 4:
                assert np.array_equal(mask, raw_mask)
            finite = observed[mask]
            low, high = (float(finite.min()), float(finite.max())) if finite.size else (None,None)
            if finite.size:
                if index == 3: assert low >= 0
                if index == 4: assert low >= 0 and high <= 4.00001
                if index in [5,9]: assert low >= -1e-5 and high <= 31**2+1e-3
                if index in [6,10]: assert low >= -1e-5 and high <= 1.00001
                if index in [7,11]: assert low >= -1e-5 and high <= math.log(25)+1e-5
                if index in [8,12]: assert low >= -1.0001 and high <= 1.0001
            stats.append(dict(band=NAMES[index-1], valid_pixels=int(mask.sum()), min=low, max=high,
                              unsupported_inside_raw=int((raw_mask & ~mask).sum())))
    with rasterio.open(owner_temp) as dst:
        assert np.array_equal(dst.read(1), owner_core)
    temp.replace(target)
    owner_temp.replace(owner_path)
    timing["write_and_readback_s"] = time.monotonic()-begin
    if os.name == "posix":
        import resource
        peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    else:
        import psutil
        memory = psutil.Process().memory_info()
        peak_rss = getattr(memory, "peak_wset", memory.rss)
    outputs = [dict(path=str(p), bytes=p.stat().st_size, sha256=sha(p)) for p in [target, owner_path]]
    record = dict(passed=True, tile=tile, contract_sha256=contract_hash, reference=ref["path"],
        crs=ref["crs"], transform=ref["transform"], shape=list(raw_mask.shape),
        raw_joint_valid_pixels=int(raw_mask.sum()), halo_valid_pixels=int(valid.sum()-raw_mask.sum()),
        owner_counts={str(int(t)):int((owner_core==t).sum()) for t in np.unique(owner_core) if t},
        source_contributions=contributions, bands=stats, exact_float32_readback=True,
        support_expansion_pixels=0, peak_process_rss_bytes=int(peak_rss), timings=timing,
        elapsed_seconds=time.monotonic()-started, completed_utc=datetime.now(timezone.utc).isoformat(), outputs=outputs)
    write(root / "reconstruction_receipts" / (tile + ".json"), record)
    return record


def mosaic_sources(sources, shape, transform, crs):
    values = np.full((2, *shape), np.nan, dtype="float32")
    owner = np.zeros(shape, dtype="uint16")
    target_bounds = array_bounds(*shape, transform)
    contributions = []
    for source in sources:
        gained = 0
        with rasterio.open(source["path"]) as src:
            extent = transform_bounds(src.crs, crs, *src.bounds, densify_pts=21)
            intersection = [max(extent[0],target_bounds[0]), max(extent[1],target_bounds[1]),
                            min(extent[2],target_bounds[2]), min(extent[3],target_bounds[3])]
            if intersection[0]>=intersection[2] or intersection[1]>=intersection[3]:
                continue
            footprint = from_bounds(*intersection, transform=transform)
            y0, x0 = max(0,math.floor(footprint.row_off)), max(0,math.floor(footprint.col_off))
            y1, x1 = min(shape[0],math.ceil(footprint.row_off+footprint.height)), min(shape[1],math.ceil(footprint.col_off+footprint.width))
            for y in range(y0, y1, BLOCK):
                for x in range(x0, x1, BLOCK):
                    window = Window(x,y,min(BLOCK,x1-x),min(BLOCK,y1-y))
                    ys, xs = slice(y,y+int(window.height)), slice(x,x+int(window.width))
                    if np.isfinite(values[0,ys,xs]).all():
                        continue
                    bounds = transform_bounds(crs,src.crs,*window_bounds(window,transform),densify_pts=21)
                    sw = from_bounds(*bounds,transform=src.transform)
                    left, top = max(0,math.floor(sw.col_off)-2), max(0,math.floor(sw.row_off)-2)
                    right, bottom = min(src.width,math.ceil(sw.col_off+sw.width)+2), min(src.height,math.ceil(sw.row_off+sw.height)+2)
                    if left>=right or top>=bottom:
                        continue
                    sw = Window(left,top,right-left,bottom-top)
                    arrays = src.read(source["indexes"],window=sw,masked=True).filled(np.nan)
                    # A dataset mask can override GDAL's nodata mask; honor both.
                    for band,index in zip(arrays,source["indexes"]):
                        nodata = src.nodatavals[index-1]
                        if nodata is not None:
                            band[band==nodata] = np.nan
                    arrays[:,~np.isfinite(arrays).all(axis=0)] = np.nan
                    projected = np.full((2,int(window.height),int(window.width)),np.nan,dtype="float32")
                    reproject(arrays,projected,src_transform=src.window_transform(sw),src_crs=src.crs,
                        src_nodata=np.nan,dst_transform=rasterio.windows.transform(window,transform),dst_crs=crs,
                        dst_nodata=np.nan,resampling=Resampling.nearest,tolerance=0.0,ERROR_THRESHOLD=0.0,
                        num_threads=1,warp_mem_limit=64)
                    use = np.isfinite(projected).all(axis=0) & ~np.isfinite(values[0,ys,xs])
                    values[:,ys,xs][:,use] = projected[:,use]
                    owner[ys,xs][use] = source["track"]
                    gained += int(use.sum())
        contributions.append(dict(tile=source["tile"],track=source["track"],path=source["path"],new_pixels_including_halo=gained))
    return values, owner, contributions


def source_info(path, tile, track):
    with rasterio.open(path) as src:
        assert src.crs and src.count == 2 and all(n in src.descriptions for n in NAMES[:2])
        assert src.transform.a == 30 and src.transform.e == -30 and src.transform.b == src.transform.d == 0
        return dict(path=str(path),tile=tile,track=track,sha256=sha(path),bytes=path.stat().st_size,
                    crs=src.crs.to_string(),transform=list(src.transform)[:6],width=src.width,height=src.height,
                    indexes=[src.descriptions.index(n)+1 for n in NAMES[:2]])


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda:stream.read(8*1024**2),b""):
            digest.update(chunk)
    return digest.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary = path.with_suffix(".writing")
    temporary.write_text(json.dumps(value,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    temporary.replace(path)


if __name__ == "__main__":
    main()
