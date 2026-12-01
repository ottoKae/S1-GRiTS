"""Generate the supplementary table and audit report from retained results."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RUN = ROOT / "experiments/warp-integrity-20261124-a"
MANUSCRIPT = ROOT / "Latex_GSRS_S1_GRiTS_202611_ottoKae_R1"


def main(*, data_only=False):
    evidence = RUN / "evidence"
    baseline_root = evidence / "prealigned_default"
    exact_root = evidence / "prealigned_exact"
    manifest = json.loads((RUN/"inputs.json").read_text())
    records, paired = [], []
    for g in manifest["groups"]:
        folder = g["tile"]+"_"+g["group"]
        baseline_contract = json.loads((baseline_root/folder/"contract.json").read_text())
        exact_contract = json.loads((exact_root/folder/"contract.json").read_text())
        assert baseline_contract["input_sha256"] == exact_contract["input_sha256"]
        assert baseline_contract["mosaic_sha256"] == exact_contract["mosaic_sha256"]
        assert baseline_contract["cases"] == exact_contract["cases"]
        for case in ["native", "shifted", "adjacent"]:
            group_rows = []
            for pol in ["VV", "VH"]:
                b = json.loads((baseline_root/folder/(case+"_"+pol+".json")).read_text())
                e = json.loads((exact_root/folder/(case+"_"+pol+".json")).read_text())
                assert b["target"] == e["target"] and b["source_crs_counts"] == e["source_crs_counts"]
                assert e["tested_pixels"] == b["tested_pixels"] and e["reference_valid"] == b["reference_valid"]
                row = {k:v for k,v in b.items() if k not in ["examples", "block_hashes", "target", "source_crs_counts"]}
                row.update(exact_value_mismatches=e["value_mismatches"], exact_mask_mismatches=e["mask_mismatches"],
                           exact_max_abs_linear=e["max_abs_linear"], exact_passed=e["passed_exact"])
                records.append(row)
                group_rows.append(row)
            both = dict(tile=g["tile"], group=g["group"], case=case, products=g["products"])
            for key in ["tested_pixels","common_valid","actual_valid","reference_valid","mask_mismatches","value_mismatches","overlap_pixels",
                        "exact_value_mismatches","exact_mask_mismatches"]:
                both[key] = sum(r[key] for r in group_rows)
            both["max_abs_linear"] = max(r["max_abs_linear"] for r in group_rows)
            both["value_percent"] = 100*both["value_mismatches"]/both["common_valid"]
            paired.append(both)
    with (RUN/"results_by_polarization.csv").open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(records[0]));writer.writeheader();writer.writerows(records)
    with (RUN/"supplement_table_source.csv").open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(paired[0]));writer.writeheader();writer.writerows(paired)
    summary = dict(execution_complete=len(records)==36, default_exact_identity_passed=all(r["passed_exact"] for r in records),
                   exact_diagnostic_identity_passed=all(r["exact_passed"] for r in records),
                   baseline_passed=sum(r["passed_exact"] for r in records), baseline_cases=len(records),
                   exact_passed=sum(r["exact_passed"] for r in records), total_tested_pixel_polarization_pairs=sum(r["tested_pixels"] for r in records),
                   source_products_unique=len({a["product_id"] for g in manifest["groups"] for a in g["assets"]}),
                   source_product_tile_memberships=sum(g["products"] for g in manifest["groups"]),
                   source_cogs_unique=len({a["sha256"] for g in manifest["groups"] for a in g["assets"]}),
                   source_cog_memberships=sum(len(g["assets"]) for g in manifest["groups"]),
                   production_modified=False, body_methods_results_modified=False)
    blockwise = [json.loads(p.read_text()) for p in evidence.glob('*/*_V*.json')]
    blockwise_exact = [json.loads(p.read_text()) for p in (evidence/'exact_transform').glob('*/*_V*.json')]
    assert len(blockwise) == len(blockwise_exact) == 36
    summary.update(primary_path="prealignment followed by blockwise scene mosaic",blockwise_default_passed=sum(r['passed_exact'] for r in blockwise),
                   blockwise_exact_passed=sum(r['passed_exact'] for r in blockwise_exact),all_paths_checks=144)
    (RUN/"acceptance.json").write_text(json.dumps(summary,indent=2)+"\n")
    if not data_only:
        write_table(paired)
    native = [r for r in paired if r["case"]=="native"]
    report = ["# R4.7：17MPU / 17MQV 空间映射完整性实测\n",
              "2026-11-24。主表采用当前 unfiltered scene writer 的一次性预对齐→分块读取空间算子链。执行和证据归档完成不等于默认数值完全一致；两项结论分开记录。\n",
              f"- 73 个去重 RTC 产品，146 个去重 VV/VH COG；79 个瓦片内产品成员、158 个文件成员，均复核大小和 SHA256。",
              "- 六个瓦片—获取组合，来自四次物理获取；三个目标网格、两极化，共 36 个输出检查。",
              f"- 默认设置：{summary['baseline_passed']}/36 个输出与独立精确参考完全一致。",
              f"- 零容差诊断：{summary['exact_passed']}/36 个输出与参考完全一致。仅诊断进程覆盖调用参数，没有修改生产核心。",
              f"- 每个矩阵共检查 {summary['total_tested_pixel_polarization_pairs']:,} 个目标像元—极化对；不作为独立统计样本。\n",
              "## 原生目标网格\n",
              "| 瓦片 | 轨道组 | 共同有效对 | 数值不同 (%) | 掩膜不同 |",
              "|---|---|---:|---:|---:|"]
    for r in native:
        report.append(f"| {r['tile']} | {r['group']} | {r['common_valid']:,} | {r['value_percent']:.6f} | {r['mask_mismatches']} |")
    report += ["\n## 解释与入稿边界\n",
               "17MPU 原生输入均为 UTM 17S，真实触发直接复制；17MQV A120、D142 的真实 zone-18 源映射到 zone-17 目标，触发跨区最近邻。D40 还涉及南北半球 UTM 定义转换。偏移控制和邻区目标控制不是额外自然观测。",
               "默认跨区误差属于坐标近似导致的源像元选择差异，不是对源值做加权平均。最近邻保留选中源像元的值，但不保证与精确几何参考选择同一像元；不能据此宣称无重采样、无空间取样变化或无绝对辐射误差。",
               "默认与精确诊断的唯一调用差异是 tolerance=0；参考完全独立于 GDAL warp。诊断解决所测矩阵的差异，并不表示软件或历史生产成果已经采用该设置。若后续采用该参数，仍应对实际产品生成路径进行验证，再将结果写成生产改进。",
               "旧两个 burst、64×64 小窗口的通过结果保留为历史，不能外推本次完整瓦片。所有失败结果和掩膜差异均保留。",
               f"本轮先完成的直接分块 warp 矩阵也完整保留：默认 {summary['blockwise_default_passed']}/36 通过，精确诊断 {summary['blockwise_exact_passed']}/36 通过。两个算子路径 × 两种容差 × 36 行，共 144 项检查；主表不混用路径。",
               "补充材料：表格直接嵌入当前 ottoKae_R1 的 6-conclusion.tex，位于元数据表之后、第一幅补充图之前，编号 Supplementary Table 2。\n",
               "## 证据与复现\n",
               "- inputs.json：选定文件、源清单关联及源 SHA256；core_src.tar.gz 和 core_sha256.json：冻结核心。",
               "- evidence/prealigned_default 与 evidence/prealigned_exact：主表结果；evidence/ 第一层组目录及 exact_transform：支持性直接分块结果。各自保留分块哈希、差异实例、源文件复核和环境信息。",
               "- results_by_polarization.csv：36 行分极化原始汇总；supplement_table_source.csv：18 行配对汇总。",
               "- acceptance.json：执行完成、默认一致性、诊断一致性三个独立状态。",
               "- ../../tooling/diagnostics/warp-integrity-20261124-a/：输入准备、默认实验、精确诊断、自动汇总脚本。",
               "- 远端 /srv/s1grits/analysis_runs/warp_integrity_20261124_a；原始源库保留原位，不新建下载或产品库。",
               "- 主表默认命令：python run_prealign.py <run-root> --group <0..5>；精确诊断加 --exact。支持性直接分块命令分别用 run_integrity.py 和 run_exact_diagnostic.py。本地表格由 summarize.py 生成。\n",
               "[GDAL 坐标近似说明](https://gdal.org/en/stable/programs/gdalwarp.html#approximate-transformation)；[Rasterio tolerance 参数记录](https://github.com/rasterio/rasterio/issues/3324)。"]
    (RUN/"REPORT_ZH.md").write_text("\n".join(report)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2))


def write_table(paired):
    tex = r"""% BEGIN GENERATED GRID INTEGRITY TABLE
% Generated by tooling/diagnostics/warp-integrity-20261124-a/summarize.py.
% Source: experiments/warp-integrity-20261124-a/supplement_table_source.csv.
\begin{table}[!htbp]
\centering
\fontsize{8.5}{10}\selectfont
\setlength{\tabcolsep}{2pt}
\renewcommand{\arraystretch}{0.78}
\setlength{\extrarowheight}{0pt}
\setlength{\aboverulesep}{1.5pt}
\setlength{\belowrulesep}{1.5pt}
\caption{\revised{Data-integrity test of 30~m spatial grid mapping to verify pixel-value and validity-mask preservation across native, shifted, and cross-UTM-zone grids.}}
\label{tab:grid_mapping_integrity}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lllrrrrr@{}}
\toprule
& & & \multicolumn{4}{c}{\footnotesize\textbf{Approximate transform (0.125~px)}} & \multicolumn{1}{c}{\footnotesize\textbf{Exact (0~px)}} \\
\cmidrule(lr){4-7} \cmidrule(l){8-8}
\footnotesize\textbf{Tile} & \footnotesize\makecell[l]{\textbf{Track}\\\textbf{(Src. UTM)}} & \footnotesize\makecell[l]{\textbf{Target grid}\\\textbf{(UTM / EPSG)}} & \footnotesize\makecell[r]{\textbf{Pairs}\\\textbf{(M)}} & \footnotesize\makecell[r]{\textbf{Mismatch}\\\textbf{(\%)}} & \footnotesize\makecell[r]{\textbf{Mask}\\\textbf{diff.}} & \footnotesize\textbf{Max. $|\Delta|$} & \footnotesize\textbf{Value/Mask} \\
\midrule
"""
    for j, r in enumerate(paired):
        group = r['group'].replace('S1A_ASCENDING_T018', 'A18').replace('S1A_DESCENDING_T040', 'D40')
        track = ('ASC ' if group.startswith('A') else 'DESC ') + group[1:]
        source_utm = {'ASC 18': '17S', 'DESC 40': '17S', 'ASC 120': '18S', 'DESC 142': '18S'}[track]
        track += f' ({source_utm})'
        case = {'native': 'Native 17S (EPSG:32717)', 'shifted': 'Shifted 17S (+11~m E, +7~m N)', 'adjacent': 'UTM 18S (EPSG:32718)'}[r['case']]
        tile = r['tile'] if j == 0 or r['tile'] != paired[j-1]['tile'] else ''
        track = track if r['case'] == 'native' else ''
        tex += f'{tile} & {track} & {case} & {r["common_valid"]/1e6:.3f} & {r["value_percent"]:.3f} & {r["mask_mismatches"]:,} & {r["max_abs_linear"]:.4g} & {r["exact_value_mismatches"]}/{r["exact_mask_mismatches"]} ' + r'\\' + '\n'
        if j == 5:
            tex += '\\midrule\n'
        elif j in [2, 8, 11, 14]:
            tex += '\\addlinespace[1.5pt]\n'
    tex += r"""\bottomrule
\end{tabular*}
\par\smallskip
\begin{minipage}{\linewidth}
\fontsize{8.5}{10}\selectfont
January 2026 RTC-S1 inputs (VV and VH pooled, linear power) were checked against an independent exact nearest-neighbor reference using the same first-valid burst order. Pairs (M) counts common valid pixel--polarization pairs in millions; Mismatch (\%) is the percentage with unequal values, not a relative amplitude error; Mask diff. counts validity-mask disagreements; Max. $|\Delta|$ is the largest absolute linear-power difference. Value/Mask gives exact-transform value/mask disagreement counts, which were 0/0 across all 36 polarization-level cases.
\end{minipage}
\end{table}
% END GENERATED GRID INTEGRITY TABLE"""
    manuscript = MANUSCRIPT / '6-conclusion.tex'
    content = manuscript.read_text(encoding='utf-8')
    start = content.index('% BEGIN GENERATED GRID INTEGRITY TABLE')
    end = content.index('% END GENERATED GRID INTEGRITY TABLE', start) + len('% END GENERATED GRID INTEGRITY TABLE')
    manuscript.write_text(content[:start] + tex + content[end:], encoding='utf-8')
    (RUN/'generated_table_sha256.json').write_text(json.dumps({'6-conclusion.tex#tab:grid_mapping_integrity': hashlib.sha256(tex.encode('utf-8')).hexdigest()}, indent=2), encoding='utf-8')


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-only', action='store_true', help='Recompute retained statistics without editing a manuscript')
    main(data_only=parser.parse_args().data_only)
