"""Private E1 preflight: freeze records/points, read real cubes, audit support.

Historical mosaics have minute-resolution times and no source acquisition keys.
Record-level pairs below are explicitly diagnostic, never promoted to independent
acquisition pairs merely because a nearby native event can be found.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import zarr
from scipy.optimize import linear_sum_assignment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--stage", choices=["prepare", "read", "summarize"], required=True)
    parser.add_argument("--batch-groups", type=int)
    args = parser.parse_args()
    config_path = args.config.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    root = Path(__file__).resolve().parents[1]
    out = root / config["output"]
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "execution.jsonl"
    started = time.perf_counter()
    def log(event, **details):
        entry = {"utc": utc(), "event": event, **details}
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(json.dumps(entry, ensure_ascii=False), flush=True)
    log("command_started", argv=[sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]],
        config_sha256=sha(config_path), source_sha256=sha(Path(__file__)))
    if args.stage == "prepare":
        prepare(config, config_path, out, log)
    else:
        frozen = json.loads((out / "freeze.json").read_text(encoding="utf-8"))
        if sha(config_path) != frozen["config_sha256"] or sha(Path(__file__)) != frozen["source_sha256"]:
            raise ValueError("Config/source changed after freeze; preserve the run and use a new run ID")
        for name, expected in frozen["frozen_table_hashes"].items():
            if sha(out / name) != expected:
                raise ValueError(f"Frozen table changed: {name}")
        if args.stage == "read":
            read_samples(config, out, log, args.batch_groups)
        else:
            summarize(config, out, log)
    log("command_completed", stage=args.stage, elapsed_seconds=time.perf_counter()-started)


def prepare(config, config_path, out, log):
    if (out / "freeze.json").exists():
        raise ValueError("This run is already frozen; do not overwrite its points or records")
    audit = Path(config["audit_root"])
    crosswalk_path = audit / "track_filename_crosswalk.json"
    crosswalk = {item["direction"]: item for item in json.loads(crosswalk_path.read_text())}
    native_path = Path(config["native_manifest"])
    native = json.loads(native_path.read_text())
    events = native_events(native["products"])
    inputs = [fingerprint(config_path), fingerprint(native_path), fingerprint(crosswalk_path)]
    records, store_meta, catalog_audits = [], {}, []
    groups = {}
    for direction, name in config["stores"].items():
        path = Path(name)
        group = zarr.open_group(path, mode="r")
        groups[direction] = group
        times = np.asarray(group["time"][:]).astype("datetime64[ns]")
        mapping_path = Path(name + ".audit") / "time_mapping.csv"
        mapping = pd.read_csv(mapping_path).set_index("sorted_index")
        original_path = audit / f"{direction}_time_index.csv"
        original = pd.read_csv(original_path).set_index("storage_index")
        inputs.extend([fingerprint(mapping_path), fingerprint(original_path)])
        direction_long = {"ASC": "ASCENDING", "DESC": "DESCENDING"}[direction]
        by_source = {r["source_index"]: r for r in crosswalk[direction_long]["rows"]}
        catalog_path = Path(config["historical_catalogs"][direction])
        catalog = pd.read_parquet(catalog_path)
        inputs.append(fingerprint(catalog_path))
        catalog_audits.append({"direction": direction, "path": str(catalog_path), "rows": len(catalog),
                               "first_acq_dt": str(catalog.acq_dt.min()), "last_acq_dt": str(catalog.acq_dt.max())})
        for index, stamp in enumerate(times):
            old_index = int(mapping.loc[index, "source_index"])
            cw = by_source[old_index]
            in_period = np.datetime64(config["start_inclusive"]) <= stamp < np.datetime64(config["end_exclusive"])
            if not (stamp == np.datetime64(mapping.loc[index, "timestamp"], "ns")
                    == np.datetime64(cw["time"], "ns")):
                raise ValueError(f"Time mapping mismatch: {direction} sorted row {index}")
            if old_index in original.index:
                if stamp != np.datetime64(original.loc[old_index, "time"], "ns"):
                    raise ValueError("Original time index differs from curated mapping")
            elif in_period:
                raise ValueError("A manuscript-period record is absent from the old time index")
            matches = cw["matches"]
            if len(matches) != 1:
                raise ValueError("Historical crosswalk must contain one COG per record")
            match = matches[0]
            candidates = [e for e in events if e["direction"] == direction_long
                          and e["relative_orbit"] == match["track"]
                          and e["min_ns"]-config["native_candidate_tolerance_seconds"]*10**9 <= int(stamp.astype(np.int64))
                          <= e["max_ns"]+config["native_candidate_tolerance_seconds"]*10**9]
            direct = catalog[catalog.cog_path.fillna("").map(lambda s: Path(str(s).replace("\\", "/")).name)
                             == Path(match["path"]).name]
            product_ids = [] if direct.empty else sorted(set("|".join(direct.opera_id.dropna().astype(str)).split("|")))
            direct_platforms = sorted({p.split("_")[-3] for p in product_ids if p.startswith("OPERA_")})
            records.append({"record_id": f"{direction}_row_{index:04d}", "direction": direction,
                "relative_orbit": int(match["track"]), "sorted_index": index, "source_index": old_index,
                "time_utc": np.datetime_as_string(stamp, unit="s")+"Z", "time_precision": "minute",
                "in_period": in_period, "in_old_time_csv": old_index in original.index,
                "cog_path": match["path"], "filename_burst_hint": match["filename_burst_hint"],
                "platform": direct_platforms[0] if len(direct_platforms) == 1 else None,
                "platform_status": "historical_catalog_exact_COG_match" if len(direct_platforms) == 1 else "unknown",
                "historical_product_ids": "|".join(product_ids),
                "confirmed_acquisition_id": None, "acquisition_identity_status": "unresolved_historical_lineage",
                "native_candidate_count": len(candidates),
                "native_candidate_acquisition_ids": "|".join(e["acquisition_id"] for e in candidates),
                "native_candidate_platforms": "|".join(sorted({e["platform"] for e in candidates})),
                "native_candidate_basis": "same_direction_track_near_native_interval_only_not_historical_lineage"})
        for metadata in [path/".zattrs", path/".zmetadata", path/"time"/".zarray", path/"VV_dB"/".zarray", path/"VH_dB"/".zarray"]:
            inputs.append(fingerprint(metadata))
        store_meta[direction] = {"path": name, "shape": list(group["VV_dB"].shape),
            "chunks": list(group["VV_dB"].chunks), "arrays": sorted(group.array_keys()),
            "attrs": dict(group.attrs), "dynamic_scientific_mask_present": False,
            "numeric_domain": "stored_dB; finite 0 dB is not masked simply because fill_value is 0",
            "missing_chunk_policy": "mark unknown/NaN, never count implicit fill=0 as a measured value"}
    for axis in ["x", "y"]:
        if not np.array_equal(groups["ASC"][axis][:], groups["DESC"][axis][:]):
            raise ValueError("ASC/DESC axes differ; no implicit resampling allowed")
    records_df = pd.DataFrame(records)
    records_df.to_csv(out / "record_ledger.csv", index=False)
    pd.DataFrame([{k:v for k,v in e.items() if not k.endswith("_ns")} for e in events]).to_csv(out / "native_event_candidates.csv", index=False)
    height, width = groups["ASC"]["VV_dB"].shape[1:]
    nr, nc = config["sample_grid_rows"], config["sample_grid_columns"]
    rng = np.random.default_rng(config["seed"])
    yr, xc = np.linspace(0,height,nr+1,dtype=int), np.linspace(0,width,nc+1,dtype=int)
    points = []
    for ybin in range(nr):
        for xbin in range(nc):
            y = int(rng.integers(yr[ybin],yr[ybin+1])); x = int(rng.integers(xc[xbin],xc[xbin+1]))
            points.append({"point_id": f"P{len(points):03d}", "row": y, "col": x,
                "x": float(groups["ASC"]["x"][x]), "y": float(groups["ASC"]["y"][y]),
                "stratum": f"r{ybin}_c{xbin}", "inclusion_probability": 1/((yr[ybin+1]-yr[ybin])*(xc[xbin+1]-xc[xbin])),
                "selection": "one_random_grid_center_per_5x10_equal_extent_bin_no_signal_or_validity_selection"})
    points_df = pd.DataFrame(points)
    points_df.to_csv(out / "frozen_points.csv", index=False)
    period = records_df[records_df.in_period].copy()
    pairs = diagnostic_record_pairs(period, config)
    pairs.to_csv(out / "diagnostic_record_pairs.csv", index=False)
    plans = []
    for direction, name in config["stores"].items():
        group = groups[direction]
        cy,cx = group["VV_dB"].chunks[1:]
        point_chunks = points_df.assign(chunk_y=points_df.row//cy,chunk_x=points_df.col//cx)
        tindices = period[period.direction == direction].sorted_index.astype(int).tolist()
        for (iy,ix), pts in point_chunks.groupby(["chunk_y","chunk_x"],sort=True):
            for band in ["VV_dB","VH_dB"]:
                paths = [Path(name)/band/f"{ti}.{iy}.{ix}" for ti in tindices]
                sizes = [p.stat().st_size if p.exists() else 0 for p in paths]
                plans.append({"group_id":f"{direction}_{band}_y{iy}_x{ix}","direction":direction,"band":band,
                    "chunk_y":int(iy),"chunk_x":int(ix),"point_ids":pts.point_id.tolist(),
                    "row_min":int(pts.row.min()),"row_max":int(pts.row.max()),
                    "col_min":int(pts.col.min()),"col_max":int(pts.col.max()),
                    "time_indices":tindices,"compressed_file_bytes":sum(sizes),
                    "missing_chunk_time_indices":[ti for ti,size in zip(tindices,sizes) if size==0]})
    write_json(out/"read_plan.json", plans)
    write_json(out/"input_manifest.json", {"files": inputs,"stores":store_meta,"catalog_audits":catalog_audits})
    (out/"config_frozen.json").write_bytes(config_path.read_bytes())
    (out/"source_frozen.py").write_bytes(Path(__file__).read_bytes())
    frozen_names = ["record_ledger.csv","native_event_candidates.csv","frozen_points.csv","diagnostic_record_pairs.csv","read_plan.json","input_manifest.json"]
    freeze = {"created_utc":utc(),"config_sha256":sha(config_path),"source_sha256":sha(Path(__file__)),
        "frozen_table_hashes":{name:sha(out/name) for name in frozen_names},
        "environment":{"python":sys.version,"executable":sys.executable,"platform":platform.platform(),
            "packages":{n:importlib.metadata.version(n) for n in ["numpy","pandas","scipy","zarr","pyarrow"]}},
        "point_count":len(points),"record_count_in_period":len(period),
        "planned_read_groups":len(plans),"planned_compressed_file_bytes":sum(p["compressed_file_bytes"] for p in plans),
        "pairing_scope":"diagnostic_records_only; acquisition identity and scientific mask gates unresolved"}
    write_json(out/"freeze.json",freeze)
    log("frozen_before_numeric_reads",points=len(points),records=len(period),groups=len(plans),
        estimated_compressed_file_bytes=freeze["planned_compressed_file_bytes"],
        confirmed_historical_acquisition_ids=int(period.confirmed_acquisition_id.notna().sum()),
        nearby_native_unique_candidates=int(period.native_candidate_count.eq(1).sum()))


def read_samples(config, out, log, batch_groups):
    plans = json.loads((out/"read_plan.json").read_text())
    points = pd.read_csv(out/"frozen_points.csv").set_index("point_id")
    directory = out/"read_chunks"
    directory.mkdir(exist_ok=True)
    groups = {d:zarr.open_group(p,mode="r") for d,p in config["stores"].items()}
    count=0
    for plan in plans:
        dest=directory/(plan["group_id"]+".npz")
        receipt_path=directory/(plan["group_id"]+".json")
        if dest.exists() and receipt_path.exists():
            receipt=json.loads(receipt_path.read_text())
            if sha(dest)!=receipt["output_sha256"]:
                raise ValueError(f"Saved sample changed: {dest}")
            continue
        begin=time.perf_counter()
        band=groups[plan["direction"]][plan["band"]]
        # One bounding window per spatial chunk: each compressed chunk is decoded
        # once per band/time, even when several frozen points share the chunk.
        values=np.asarray(band.oindex[np.asarray(plan["time_indices"]),
            slice(plan["row_min"],plan["row_max"]+1),slice(plan["col_min"],plan["col_max"]+1)])
        ids=plan["point_ids"]
        data=np.stack([values[:,int(points.loc[p,"row"])-plan["row_min"],int(points.loc[p,"col"])-plan["col_min"]] for p in ids],axis=1)
        missing=np.isin(plan["time_indices"],plan["missing_chunk_time_indices"])
        data[missing,:]=np.nan
        np.savez_compressed(dest,values=data,point_ids=np.asarray(ids),sorted_time_indices=np.asarray(plan["time_indices"]),missing_chunk=missing)
        receipt={"group_id":plan["group_id"],"elapsed_seconds":time.perf_counter()-begin,
            "compressed_file_bytes":plan["compressed_file_bytes"],"decoded_chunk_bytes_estimate":int(len(plan["time_indices"])*np.prod(band.chunks)*4),
            "output_sha256":sha(dest),"finite_samples":int(np.isfinite(data).sum()),"total_samples":int(data.size),
            "missing_chunks":int(missing.sum()),"utc":utc()}
        write_json(receipt_path,receipt)
        log("read_group_completed",**receipt)
        count+=1
        if batch_groups and count>=batch_groups:
            log("read_batch_yielded",new_groups=count,remaining_groups=sum(not (directory/(p["group_id"]+".json")).exists() for p in plans))
            return
    log("all_sample_reads_complete",groups=len(plans))


def summarize(config,out,log):
    plans=json.loads((out/"read_plan.json").read_text())
    points=pd.read_csv(out/"frozen_points.csv")
    ledger=pd.read_csv(out/"record_ledger.csv")
    period=ledger[ledger.in_period].copy()
    pairs=pd.read_csv(out/"diagnostic_record_pairs.csv")
    arrays={};receipts=[]
    for direction in config["stores"]:
        n=int((period.direction==direction).sum())
        for band in ["VV_dB","VH_dB"]:arrays[(direction,band)]=np.full((n,len(points)),np.nan,dtype=np.float32)
    for plan in plans:
        receipt_path=out/"read_chunks"/(plan["group_id"]+".json")
        if not receipt_path.exists():raise ValueError("Not all frozen sample groups were read")
        receipt=json.loads(receipt_path.read_text());receipts.append(receipt)
        file=out/"read_chunks"/(plan["group_id"]+".npz")
        if sha(file)!=receipt["output_sha256"]:raise ValueError("Sample hash mismatch")
        with np.load(file) as item:
            for col,pid in enumerate(item["point_ids"]):
                idx=points.index[points.point_id==pid][0]
                arrays[(plan["direction"],plan["band"])][:,idx]=item["values"][:,col]
    series_rows=[];valid={};row_lookup={}
    for direction in config["stores"]:
        rows=period[period.direction==direction].reset_index(drop=True)
        vv,vh=arrays[(direction,"VV_dB")],arrays[(direction,"VH_dB")]
        valid[direction]=np.isfinite(vv)&np.isfinite(vh)
        row_lookup.update({r.record_id:(direction,i) for i,r in rows.iterrows()})
        for ti,r in rows.iterrows():
            for pi,point in points.iterrows():
                series_rows.append({"record_id":r.record_id,"point_id":point.point_id,"direction":direction,
                    "time_utc":r.time_utc,"VV_dB":float(vv[ti,pi]),"VH_dB":float(vh[ti,pi]),
                    "joint_numerical_finite":bool(valid[direction][ti,pi]),"scientific_qualified":None})
    pd.DataFrame(series_rows).to_parquet(out/"point_series.parquet",index=False)
    pair_rows=[]
    for row in pairs.itertuples(index=False):
        da,ia=row_lookup[row.left_record_id];db,ib=row_lookup[row.right_record_id]
        flags=valid[da][ia]&valid[db][ib]
        for pi,point in points.iterrows():
            pair_rows.append({"pair_id":row.pair_id,"pair_type":row.pair_type,"point_id":point.point_id,
                "numerical_pair_valid":bool(flags[pi]),"scientific_pair_qualified":None})
    support=pd.DataFrame(pair_rows)
    support.to_parquet(out/"diagnostic_point_pair_support.parquet",index=False)
    counts=support.groupby(["point_id","pair_type"]).numerical_pair_valid.sum().unstack(fill_value=0).reindex(points.point_id,fill_value=0)
    coverage=[]
    for pi,point in points.iterrows():
        row={"point_id":point.point_id,"row":int(point.row),"col":int(point.col)}
        for direction in config["stores"]:
            for band in ["VV_dB","VH_dB"]:row[f"{direction}_{band}_finite"]=int(np.isfinite(arrays[(direction,band)][:,pi]).sum())
            row[f"{direction}_joint_finite"]=int(valid[direction][:,pi].sum())
        for typ in counts.columns:row[f"{typ}_numerical_pairs"]=int(counts.loc[point.point_id,typ])
        row["all_three_record_pair_types_at_least_20"]=bool((counts.loc[point.point_id]>=config["minimum_numerical_pairs"]).all())
        row["scientific_qualified"]="not_assessed_missing_historical_identity_and_dynamic_mask"
        coverage.append(row)
    coverage=pd.DataFrame(coverage);coverage.to_csv(out/"point_coverage.csv",index=False)
    pd.DataFrame(receipts).to_csv(out/"read_costs.csv",index=False)
    pd.DataFrame([{"pair_type":typ,"pairs":len(part),"lag_hours_min":part.lag_seconds.min()/3600,
        "lag_hours_median":part.lag_seconds.median()/3600,"lag_hours_max":part.lag_seconds.max()/3600,
        "same_native_candidate_event_pairs":int(part.same_unique_native_candidate.sum())}
        for typ,part in pairs.groupby("pair_type")]).to_csv(out/"diagnostic_pair_summary.csv",index=False)
    year=period.assign(year=pd.to_datetime(period.time_utc,utc=True).dt.year)
    year.groupby(["direction","year"]).agg(records=("record_id","size"),known_platforms=("platform","count"),
        unique_native_candidates=("native_candidate_count",lambda a:int((a==1).sum()))).to_csv(out/"year_support.csv")
    freeze=json.loads((out/"freeze.json").read_text())
    total_seconds=sum(r["elapsed_seconds"] for r in receipts)
    summary={"status":"numerical_preflight_completed_scientific_freeze_blocked","created_utc":utc(),
        "sample_count":len(points),"period_records_by_direction":period.direction.value_counts().to_dict(),
        "records_retained_outside_period":int((~ledger.in_period).sum()),
        "confirmed_acquisition_ids_in_period":int(period.confirmed_acquisition_id.notna().sum()),
        "platform_known_from_historical_catalog_in_period":int(period.platform.notna().sum()),
        "unique_nearby_native_event_candidates":int(period.native_candidate_count.eq(1).sum()),
        "native_candidates_not_used_as_confirmed_identity":True,
        "diagnostic_record_pairs_by_type":pairs.pair_type.value_counts().to_dict(),
        "points_with_20_numerical_pairs_each_type":int(coverage.all_three_record_pair_types_at_least_20.sum()),
        "scientific_qualified_points":None,"scientific_qualified_pairs":None,
        "read_group_count":len(receipts),"read_wall_seconds_sum":total_seconds,
        "compressed_chunk_file_bytes_sum":sum(r["compressed_file_bytes"] for r in receipts),
        "missing_chunk_count":sum(r["missing_chunks"] for r in receipts),
        "network_downloads":0,"read_cost_note":"sum of local compressed file sizes, not OS physical IO; cache state uncontrolled; decoded estimates include chunk padding",
        "blockers":["historical acquisition/source lineage missing for manuscript-period mosaic rows",
                    "no per-scene dynamic validity mask in curated cubes; finite dB is numerical coverage only"],
        "freeze_sha256":sha(out/"freeze.json"),"config_sha256":freeze["config_sha256"],"source_sha256":freeze["source_sha256"]}
    write_json(out/"summary.json",summary)
    report=f"""# E1 首日真实数据预检\n\n状态：50点完整论文期数值读取已完成；科学配对冻结尚未通过。没有计算本轮效应量、显著性或论文结论。\n\n- 固定种子{config['seed']}，5×10空间格各随机一个原生像元，共{len(points)}点；在读取影像值前写入freeze.json，未按有效性替换点。此为全网格读取pilot，尚非正式LIA/地形分层样本。\n- 论文期ASC/DESC记录数：{summary['period_records_by_direction']}；另{summary['records_retained_outside_period']}条2026记录保留在总账但未进入样本读取/配对。\n- sorted_index通过time_mapping.csv、旧time_index、精确时间和crosswalk四方核对；未把旧source_index用于读取sorted库。\n- 历史COG线索可确认方向/track/分钟记录；历史catalog仅保留2026-01批次，论文期真实platform和获取身份不能从中恢复。{summary['unique_nearby_native_event_candidates']}条记录有唯一近时刻原生事件候选；候选不作为历史归属证据，也不按日期合并互补记录。\n- 诊断记录配对：{summary['diagnostic_record_pairs_by_type']}。跨轨使用时间only最大配对数→最小总时差，≤48小时一对一；同轨按记录相邻且0<Δt≤12天。**这些不是已确认的获取级科学配对**，其中可能有同次获取的分钟分段，见same_unique_native_candidate。\n- {summary['points_with_20_numerical_pairs_each_type']}点在三类诊断记录配对中各有至少20个VV/VH联合有限对；其他点完整保留。此门槛不等于科学资格或独立重复数。\n- 源库没有逐景mask。scientific_qualified保留未知；不把有限值当成无layover/shadow。存在的0dB值不因Zarr fill_value=0而删除；缺失chunk标未知而非隐式有效0。\n- 共读{len(receipts)}个空间chunk/波段组，完整2017–2025；组读取墙钟合计{total_seconds:.2f}秒，触及压缩文件大小合计{summary['compressed_chunk_file_bytes_sum']/1024**3:.3f}GiB，缺chunk {summary['missing_chunk_count']}。此非网络字节或冷缓存性能；未下载。\n\n## 复核入口\n\nrecord_ledger.csv、native_event_candidates.csv、frozen_points.csv、diagnostic_record_pairs.csv、point_series.parquet、point_coverage.csv、diagnostic_pair_summary.csv、year_support.csv、read_costs.csv。执行命令/时间/源码和配置哈希见execution.jsonl，环境及冻结表哈希见freeze.json，原始输入指纹见input_manifest.json。\n\n## 正式E1前必须解决\n\n1. 恢复论文期mosaic的历史源产品/真实获取身份，或另明确能验证的分析输入；目前的近时刻原生候选不足以证明原生产贡献集合。\n2. 恢复与实际来源相配的逐景质量mask；无法恢复时正式分析必须明确限定为数值有效数据且相应收窄主张。\n3. 正式点集仍须按计划覆盖几何/地形与抽样概率；不得从这50点中按效应量挑选。\n\n原版/R1 LaTeX、历史数据、外层生产代码均未修改；本次输出不是最终Table 3。\n"""
    (out/"REPORT_ZH.md").write_text(report,encoding="utf-8")
    log("summary_written",**summary)


def match_time_only(left, right, max_seconds):
    """Maximum-cardinality then minimum-lag assignment, no observation reuse.

    Inputs are (stable ID, integer epoch seconds). Sorting IDs before SciPy's
    deterministic assignment resolves equal-cost ties reproducibly; library
    version is frozen. These diagnostic IDs are not fabricated product IDs.
    """
    left=sorted(left);right=sorted(right)
    if not left or not right:return []
    a=np.asarray([v for _,v in left],dtype=np.int64)
    b=np.asarray([v for _,v in right],dtype=np.int64)
    lag=np.abs(a[:,None]-b[None,:])
    penalty=(min(len(left),len(right))+1)*(max_seconds+1)
    costs=np.full((len(left),len(right)+len(left)),penalty,dtype=np.float64)
    costs[:,:len(right)]=np.where(lag<=max_seconds,lag,2*penalty)
    rows,cols=linear_sum_assignment(costs)
    return [(left[i][0],right[j][0],int(lag[i,j])) for i,j in zip(rows,cols) if j<len(right) and lag[i,j]<=max_seconds]


def diagnostic_record_pairs(records,config):
    records=records.copy()
    # Pandas 3 may parse ISO strings as microseconds; pin the integer unit.
    records["seconds"]=pd.to_datetime(records.time_utc,utc=True).astype("datetime64[ns, UTC]").astype("int64")//10**9
    index=records.set_index("record_id");pairs=[]
    a=records[records.direction=="ASC"];b=records[records.direction=="DESC"]
    for left,right,lag in match_time_only(list(zip(a.record_id,a.seconds)),list(zip(b.record_id,b.seconds)),config["cross_max_seconds"]):
        pairs.append(("ASC_DESC",left,right,lag))
    for direction in ["ASC","DESC"]:
        part=records[records.direction==direction].sort_values(["seconds","record_id"])
        for (_,earlier),(_,later) in zip(part.iloc[:-1].iterrows(),part.iloc[1:].iterrows()):
            lag=int(later.seconds-earlier.seconds)
            if 0<lag<=config["within_max_seconds"]:pairs.append((f"{direction}_{direction}",earlier.record_id,later.record_id,lag))
    result=[]
    for typ,left,right,lag in pairs:
        l,r=index.loc[left],index.loc[right]
        same=l.native_candidate_count==1 and r.native_candidate_count==1 and l.native_candidate_acquisition_ids==r.native_candidate_acquisition_ids
        result.append({"pair_id":f"{typ}_{len(result):04d}","pair_type":typ,"left_record_id":left,"right_record_id":right,
            "lag_seconds":lag,"same_unique_native_candidate":bool(same),"scope":"record_level_QA_not_scientific_acquisition_pair"})
    return pd.DataFrame(result)


def native_events(products):
    events={}
    for p in products:
        key=p["acquisition_id"]
        stamp=pd.Timestamp(p["acquisition_utc"]).value
        if key not in events:events[key]={"acquisition_id":key,"platform":p["platform"],"direction":p["direction"],
            "relative_orbit":p["relative_orbit"],"absolute_orbit":p["absolute_orbit"],"min_ns":stamp,"max_ns":stamp,
            "product_ids":[],"burst_ids":[]}
        e=events[key];e["min_ns"]=min(e["min_ns"],stamp);e["max_ns"]=max(e["max_ns"],stamp)
        e["product_ids"].append(p["product_id"]);e["burst_ids"].append(p["burst_id"])
    for e in events.values():
        e["min_time_utc"]=pd.Timestamp(e["min_ns"],tz="UTC").isoformat()
        e["max_time_utc"]=pd.Timestamp(e["max_ns"],tz="UTC").isoformat()
        e["product_ids"]="|".join(sorted(set(e["product_ids"])))
        e["burst_ids"]="|".join(sorted(set(e["burst_ids"])))
    return sorted(events.values(),key=lambda e:(e["min_ns"],e["acquisition_id"]))


def sha(path):
    with Path(path).open("rb") as handle:return hashlib.file_digest(handle,"sha256").hexdigest()


def fingerprint(path):
    path=Path(path)
    return {"path":str(path),"bytes":path.stat().st_size,"sha256":sha(path)}


def utc():
    return datetime.now(timezone.utc).isoformat()


def write_json(path,value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2,default=lambda x:x.item() if isinstance(x,np.generic) else str(x))+"\n",encoding="utf-8")


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
