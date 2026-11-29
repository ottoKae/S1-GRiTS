"""Full-grid RTC integrity check against independent pixel-centre lookup."""
import argparse
import hashlib
import json
import math
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyproj
import rasterio
from affine import Affine
from pyproj import Transformer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--group", type=int, required=True)
    ap.add_argument("--case", choices=["native", "shifted", "adjacent"])
    args = ap.parse_args()
    root = args.root
    sys.path.insert(0, str(root / "core_src"))
    from s1grits.scenes import mosaic

    manifest = json.loads((root / "inputs.json").read_text())
    g = manifest["groups"][args.group]
    out = root / (g["tile"] + "_" + g["group"])
    out.mkdir(exist_ok=True)
    grid = g["grid"]
    h, w = grid["height"], grid["width"]
    t = Affine(*grid["transform"])
    # The adjacent-zone control encloses the native tile, with 30 m spacing.
    tr = Transformer.from_crs(grid["crs"], 32718, always_xy=True)
    l, b, r, u = tr.transform_bounds(t.c, t.f - h * 30, t.c + w * 30, t.f, densify_pts=101)
    l, b, r, u = math.floor(l/30)*30, math.floor(b/30)*30, math.ceil(r/30)*30, math.ceil(u/30)*30
    cases = [dict(name="native", crs=grid["crs"], transform=list(t)[:6], height=h, width=w),
             dict(name="shifted", crs=grid["crs"], transform=[30, 0, t.c+11, 0, -30, t.f+7], height=h, width=w),
             dict(name="adjacent", crs="EPSG:32718", transform=[30, 0, l, 0, -30, u], height=int((u-b)/30), width=int((r-l)/30))]
    frozen = dict(created_utc=datetime.now(timezone.utc).isoformat(), tile=g["tile"], group=g["group"],
                  event=g["event"], cases=cases, block=512, resampling="nearest", domain="linear power float32",
                  input_sha256=sha(root/"inputs.json"), script_sha256=sha(Path(__file__)),
                  mosaic_sha256=sha(Path(mosaic.__file__)), core_sha256=json.loads((root/"core_sha256.json").read_text()),
                  environment=dict(python=sys.version, numpy=np.__version__, rasterio=rasterio.__version__,
                                   gdal=rasterio.__gdal_version__, pyproj=pyproj.__version__, proj=pyproj.proj_version_str),
                  reference="Exact pyproj inverse target-centre mapping, floor native pixel coordinates, direct array lookup, fixed first-valid order. No GDAL warp or S1-GRiTS helper in reference.",
                  scope="Scene spatial mosaic operator; no TV, monthly composite, dB conversion, external masks, or full CLI workflow.",
                  threshold="Zero value and validity-mask mismatches; failures retained.")
    (out/"contract.json").write_text(json.dumps(frozen, indent=2))
    hashes = []
    for pol in ["VV", "VH"]:
        assets = sorted((a for a in g["assets"] if a["role"] == pol), key=lambda a:a["source_order"])
        arrays, profiles = [], []
        for a in assets:
            p = Path(a["native_path"])
            digest = sha(p)
            if digest != a["sha256"] or p.stat().st_size != a["bytes"]:
                raise ValueError("Frozen source changed: " + str(p))
            with rasterio.open(p) as ds:
                arrays.append(ds.read(1).astype("float32"))
                profiles.append(ds.profile.copy())
                hashes.append(dict(path=str(p), sha256=digest, crs=str(ds.crs), shape=list(ds.shape),
                                   transform=list(ds.transform)[:6], nodata=str(ds.nodata), product_id=a["product_id"], polarization=pol))
        for case in cases:
            if args.case and args.case != case["name"]:
                continue
            started = time.monotonic()
            ct = Affine(*case["transform"])
            ch, cw = case["height"], case["width"]
            counters = Counter()
            original = mosaic.reproject

            def observed(*a, **kw):
                counters["reproject_calls"] += 1
                return original(*a, **kw)

            mosaic.reproject = observed
            result = dict(tile=g["tile"], group=g["group"], event=g["event"], case=case["name"], polarization=pol,
                          source_products=len(assets), source_crs_counts=dict(Counter(str(p["crs"]) for p in profiles)),
                          target=case, direct_copy_eligible_sources=sum(mosaic._direct_copy_offsets(p,ct,case["crs"]) is not None for p in profiles),
                          tested_pixels=0, actual_valid=0, reference_valid=0, common_valid=0, mask_mismatches=0,
                          value_mismatches=0, overlap_pixels=0, max_abs_linear=0.0, sum_abs_linear=0.0,
                          sum_sq_linear=0.0, examples=[], block_hashes=[])
            transforms = {str(p["crs"]):Transformer.from_crs(case["crs"],str(p["crs"]),always_xy=True) for p in profiles}
            try:
                for y in range(0,ch,512):
                    for x in range(0,cw,512):
                        ys, xs = slice(y,min(y+512,ch)), slice(x,min(x+512,cw))
                        shape = (ys.stop-y,xs.stop-x)
                        actual = mosaic._mosaic_align_scene_window(list(range(len(arrays))),arrays,profiles,ch,cw,ct,case["crs"],ys,xs)
                        if actual is None:
                            actual = np.full(shape,np.nan,dtype="float32")
                        xx, yy = np.meshgrid(ct.c+(np.arange(x,xs.stop)+.5)*30,ct.f-(np.arange(y,ys.stop)+.5)*30)
                        coords = {crs:transform.transform(xx,yy) for crs,transform in transforms.items()}
                        ref = np.full(shape,np.nan,dtype="float32")
                        coverage = np.zeros(shape,dtype="uint8")
                        owner = np.full(shape,-1,dtype="int16")
                        for i,(arr,p) in enumerate(zip(arrays,profiles)):
                            sx,sy = coords[str(p["crs"])]
                            st = p["transform"]
                            rr = np.floor((sy-st.f)/st.e).astype("int32")
                            cc = np.floor((sx-st.c)/st.a).astype("int32")
                            inside = (rr>=0)&(rr<arr.shape[0])&(cc>=0)&(cc<arr.shape[1])
                            sample = np.full(shape,np.nan,dtype="float32")
                            sample[inside] = arr[rr[inside],cc[inside]]
                            valid = np.isfinite(sample)&(sample != -9999)
                            if p["nodata"] is not None and np.isfinite(p["nodata"]):
                                valid &= sample != np.float32(p["nodata"])
                            coverage += valid
                            take = ~np.isfinite(ref)&valid
                            ref[take],owner[take] = sample[take],i
                        av,rv = np.isfinite(actual),np.isfinite(ref)
                        common = av&rv
                        badmask = av != rv
                        badvalue = common&(actual != ref)
                        diff = actual[common].astype("float64")-ref[common].astype("float64")
                        for key,val in dict(tested_pixels=actual.size,actual_valid=av.sum(),reference_valid=rv.sum(),common_valid=common.sum(),
                                            mask_mismatches=badmask.sum(),value_mismatches=badvalue.sum(),overlap_pixels=(coverage>1).sum()).items():
                            result[key] += int(val)
                        result["max_abs_linear"] = max(result["max_abs_linear"],float(np.max(np.abs(diff),initial=0)))
                        result["sum_abs_linear"] += float(np.abs(diff).sum())
                        result["sum_sq_linear"] += float(np.square(diff).sum())
                        for ry,cx in np.argwhere(badmask|badvalue)[:max(0,8-len(result["examples"]))]:
                            result["examples"].append(dict(row=y+int(ry),col=x+int(cx),actual=float(actual[ry,cx]) if av[ry,cx] else None,
                                                           reference=float(ref[ry,cx]) if rv[ry,cx] else None,reference_source=int(owner[ry,cx])))
                        result["block_hashes"].append(dict(row=y,col=x,actual=hashlib.sha256(actual.tobytes()).hexdigest(),reference=hashlib.sha256(ref.tobytes()).hexdigest()))
                    print(g["tile"],g["group"],pol,case["name"],"rows",ys.stop,"/",ch,flush=True)
            finally:
                mosaic.reproject = original
            result.update(counters)
            result["reproject_calls"] = counters["reproject_calls"]
            result["passed_exact"] = result["mask_mismatches"] == result["value_mismatches"] == 0
            result["elapsed_s"] = time.monotonic()-started
            result["mae_linear"] = result["sum_abs_linear"]/result["common_valid"] if result["common_valid"] else None
            result["rmse_linear"] = math.sqrt(result["sum_sq_linear"]/result["common_valid"]) if result["common_valid"] else None
            (out/(case["name"]+"_"+pol+".json")).write_text(json.dumps(result,indent=2))
            print("RESULT",{k:v for k,v in result.items() if k not in ["examples","block_hashes","target"]},flush=True)
    (out/"source_hashes.json").write_text(json.dumps(hashes,indent=2))


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


if __name__ == "__main__":
    main()
