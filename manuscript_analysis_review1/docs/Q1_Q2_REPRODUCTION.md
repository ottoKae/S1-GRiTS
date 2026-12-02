# Q1、Q2 与 Figure 5 数据复现

更新说明：2026-11-29 手稿 Figure 9 已改为四面板热图，使用与归档 v10 点图相同的冻结数值。当前目录已纳入热图与案例汇总入口。热图使用已有 Zenodo source-data ZIP 中的冻结 CSV；原案例从已公开月度数组复算的路线于 2026-12-02 通过实跑验收，不需要新的 Q2 数据包或 Zenodo 版本。

当前图表编号与公开附件快速入口见 [Paper reproduction](PAPER_REPRODUCTION.md)。截至 2026-11-29，Q1 空间图对应 Figures 7/8，Q2 对应 Figure 9，22 行统计表对应 Table 3；历史脚本及输出文件名保持不变。

本说明对应当前稿件的 Q1 轨道/获取几何与 burst 融合实验、Q2 小八类轨道组织实验，以及 Figure 5 八类原生时序。Q2 入稿版本是 **2026-11-29 四面板热图（ppt_layout_v8）**。未采用的 LOYO–几何补充探索、早期 Q2 G−B/U/J/S 实验及旧版制图不属于本次选择。

代码、配置和必要测试放在公开仓库 `manuscript_analysis_review1/`；结果、源表、固定样点、掩膜、数值数组和身份/验收记录放在独立 Zenodo 数据包。将数据包中的 `experiments/` 解压到 `manuscript_analysis_review1/experiments/`，与代码保持同一相对目录树。以下命令均从 `manuscript_analysis_review1/` 执行。使用新建的 `reproduced/` 存放复现输出，不覆盖已验收材料。

## 环境与复现层次

Python 环境需包含 NumPy、Pandas、SciPy、Matplotlib、Rasterio、GeoPandas、PyArrow、PyMuPDF、Bottleneck 和 Zarr；从外层 S1-GRiTS 仓库安装对应版本及其依赖。完整 native 计算还需要 Linux 的 `fcntl`/`resource`；CSV 制图和源表核验可在 Windows 或 Linux 执行。正式绘图使用的字体由脚本指定；缺少相同字体会改变字形或布局，不改变源表。

已验收的公开输入路线包括当前 Q2 热图、原案例月度数组复算、Figure 5 e–h 重绘、Q1 表源核验、从冻结事件数组复算 Table 5 来源条件汇总，以及通过固定 OPERA 源码复算 Q1 点观测融合。空间图已通过 `--replay-root` 的独立目录验收，详见 [逐图表核对](REPRODUCTION_AUDIT.md)。重新提取原始 SAR 或重新运行全瓦片 Q1/Q2 仍需原始 burst COG/native Zarr，未将 TB 级原始影像重复装入本包。

两瓦片完整实验数值已合并到 [Zenodo 24622165](https://doi.org/10.5281/zenodo.24622165)：17MPU 对应两份分包，17MQV 对应五份分包。旧称 `q1_pixels`、`q2_17MPU`、`q2_17MQV` 是数值组件名称，不是另需寻找的独立下载记录。它们保留入稿比较的像元统计数组，以及实验分类像元的 108 个月时序与轨道组合。具体文件名、结构与核验入口见 [TWO_TILE_NUMERIC.md](TWO_TILE_NUMERIC.md)。这些数值不等同于原始 burst 或未分类像元的全瓦片影像。

## Q2：最终八类轨道组织

最终输入位于 `experiments/q2-track-organization-20261127/final_results/{17MPU,17MQV}/`。每瓦片包含年度、组合、成员及两种支持汇总 CSV、`contract.json`、`source_plan.json` 和 `scientific_acceptance.json`。验收分别覆盖 126/126、128/128 个块；验收中的 10 个最终 CSV SHA256 已核对。旧执行状态文本不是最终完成证据。

固定八类掩膜、冲突掩膜和裁切后的作物参考多边形位于 `experiments/q2-eight-classes-20261125/{17MPU,17MQV}/`。`frame_audit.json` 与 `class_counts.csv` 说明参考来源及类别编码。这些是固定参考分类，不声称所有像元在整个观测期内类别不变。

直接重绘入稿图（输入仍为已归档的 v10 数值表）：

```bash
python src/q2_track_organization_heatmap_ppt_layout.py --data experiments/q2-dotplot-compact-20261127/v10/q2_track_organization.csv --out reproduced/q2_heatmap
```

热图的 120 个单元包括 108 个有效值和 12 个缺测单元，重绘不需要下载 SAR 影像。原案例可通过 `tooling/reproduce_figure9_case.py` 从现有公开 monthly 数组调用冻结年度函数重算，无需未公开的 `reference_member_summary.csv`。2026-12-02 已跑完 64 个 VV 块：全部 67 个输入逐项匹配公开清单的大小和 SHA256，4 行参考统计、18 行支持计数、3 行案例结果与原采用表一致，空间支持仍为 367,932 个像元；paired-change 指标通过 `1e-11` 容差。该次使用服务器保留的同哈希月度文件，没有重新下载 SAR 或重跑原始提取。输入分包、环境与命令见 [Display replay](DISPLAY_REPLAY.md#figure-9-case-summary)。旧 v10 点图脚本仅保留作历史复现；本次不另立 Q2 科学版本。

上游汇总到展示数据的逻辑保存在 `src/plot_q2_track_organization.py`，原制图交付 CSV 同时保留在 `experiments/q2-track-organization-20261127/plot_handoff/`。`mean_abs` 来自有效像元/年份统计；缺少资格的比较保留为空，不能填零。

完整重新计算的入口为冻结快照 `experiments/q2-track-organization-20261127/deployment/code/q2_track_organization_run.py`。配置模板为同一 `deployment/` 下的 `17MPU.json`、`17MQV.json`。先将配置复制到自己的运行目录，将 archive、raw、frame、points、products、out 路径改为真实位置，然后按顺序执行：

```bash
python experiments/q2-track-organization-20261127/deployment/code/q2_track_organization_run.py PATH_TO_NEW_CONFIG.json --stage prepare
python experiments/q2-track-organization-20261127/deployment/code/q2_track_organization_run.py PATH_TO_NEW_CONFIG.json --stage pilot
python experiments/q2-track-organization-20261127/deployment/code/q2_track_organization_run.py PATH_TO_NEW_CONFIG.json --stage run --workers 2
```

新配置会生成新的运行契约；不要改写原 `contract.json` 或原验收哈希来冒充原始执行。冻结的 `source_plan.json` 记录逐产品身份、时间、极化和 native 分区；`products.json`/`archive_acceptance.json` 分别保留在两个瓦片的 Zarr 元数据目录，且与 Q2 契约哈希匹配。源产品通过产品 ID 从原 RTC 提供方目录定位、下载并恢复 native 分区。使用冻结产品身份，而不是重新查询后无条件换成最新处理版本。

## Figure 5：八类原生时序

Figure 5 e–h 均为 ASC track 18；Alpine plant 来自 17MQV，其余七类来自 17MPU。时间范围是归档中实际可用的 2016–2026 观测。每条曲线是固定有效样点的逐观测均值及 ±1 SD，不是月度合成，也不是混合轨道序列。

四批输入分别为：

| 批次 | 数据目录 |
|---|---|
| 油棕、香蕉、水稻、柚木 | `experiments/figure5-layout-20261123/native_series/` |
| 玉米、大豆 | `experiments/figure5-layout-20261123/annual_crops_20261125/results/` |
| Native forest | `experiments/figure5-eight-classes-20261125/17MPU/results/` |
| Alpine plant | `experiments/figure5-eight-classes-20261125/17MQV/results/` |

每批保留 `crop_date_statistics.csv`、`events.csv`、`annual_support.csv`、提取与独立核验记录，以及 `sample_power_and_sources.npz`、`selected_products.json`、`source_usage.csv`。固定像元名单位于各批 `inputs/`，第一批直接位于 `native_series/`。后三批原本只回传汇总，本次补回其数值样本和来源清单并核对 SHA256。

离线生成最终八类四面板曲线：

```bash
python src/figure5_crop_timeseries.py --out reproduced/figure5_curves --extra-series experiments/figure5-layout-20261123/annual_crops_20261125/results --natural-series experiments/figure5-eight-classes-20261125 --split-classes
```

脚本核对提取验收和输入表哈希，输出合并源表、曲线图和新收据。原定稿的 184 mm 布局、类别分组、轨道核验与最后图例设置保留在 `experiments/figure5-eight-classes-20261125/layout_2x2_w184/` 和 `experiments/figure5-legends-20261126/verification.json`。

Figure 5 a–d 使用已公开的 Ecuador component 与尚未发布的南美洲概览候选材料，不重复装入 Q1/Q2 数值包。新增 `tooling/prepare_map_replay.py --overviews inputs/overviews --figure 5` 从原 300 m TIFF 和边界恢复南美洲 PNG，并核对文件哈希。南美洲概览需在独立 Matplotlib 3.11.0 环境生成；完整拼版使用 `requirements-maps.txt` 的 3.10.8 环境，具体准备步骤见 [Display replay](DISPLAY_REPLAY.md#figures-5-and-6-overview-bundle-route)。2026-12-02 已确认南美洲 PNG 与采用图逐字节一致，Ecuador PNG 也与公开附件中的成员一致；完整图的差异仅位于四个曲线图例。历史 Ecuador 制图脚本的来源及 SHA256 保存在 `maps/ecuador/source_provenance.json`；拼版无需读取该历史脚本。原执行收据保持不变，新的拼版收据记录本次实际输入。输入准备好后运行：

```bash
python src/figure5_product_layout.py --out reproduced/figure5_full --coastline-scale 110m --crop-dir reproduced/figure5_curves --source-component /path/to/component_01_Ecuador_mainland_DESC_2026Jan
```

## Q1：正式源表与 burst 融合

Q1 样本筛选和主统计入口为 `src/q1_pairing.py`、`src/q1_statistics.py`、`src/q1_native_full.py`。正文几何相关表使用 `experiments/q1-geometry-amplitude-20261120/remote/{17MPU,17MQV}/statistics/association_summary.csv`。它不是后来独立计算的 LOYO–几何相关表。

轨道统计表的 22 行空间汇总与原始瓦片源值可离线核验：

```bash
python tooling/diagnostics/q1-figure7-20261121/validate_spatial_summary.py --summary experiments/q1-figure7-20261121/loyo_spatial_01/pixel_summary.csv --out reproduced/q1_table4_acceptance.json
```

该核验器读取 `experiments/table4-two-tiles-20261121/17MPU_metrics.json` 和 `experiments/17mqv-science-20261118/scientific_acceptance_20261119/results/q1/tile_summary.csv`，检查均值和有效支持。它核验表源，不重算数百万像元。

融合实验的原始点级观测、权重、事件、固定配对及 FIRST/MEAN/LOOKS 数值数组位于 `experiments/explore-q1-fusion-20261124/{inputs,results}/`。冻结 owner 与来源条件分层位于 `experiments/q1-source-closeout-20261125/`。单事件对照表来自 `experiments/q3-official-temporal-20261123/combined/`；这些最终源表已纳入包。

Table 5 的时序部分来自 `source_condition_summary.csv`，选择 `family=nonshared_phase0`、`pair=ALL_WITHIN`、`stratum=overlap`、`condition=all`，按 `arm` 和 `role` 读取 `mean_abs_diff` 与 `SD_delta`。六组共同支持均为 127 个合格点—轨道记录、11,547 个有效配对。单景差异范围来自 `experiments/q3-official-temporal-20261123/combined/numerical.csv`：按 `strategy` 和 `band` 分组，对 12 次获取的 `mean_abs_db` 取最小值、最大值。`fixed_common_summary.csv` 是另一项固定来源敏感性结果，不能替代正文表源。

从已归档事件数组复算来源条件汇总（2026-11-30 已运行，结果在绝对/相对容差 1e-12 内一致）：

```bash
python src/q1_source_closeout.py --prior experiments/explore-q1-fusion-20261124 --owners experiments/q1-source-closeout-20261125/inputs/fixed_owners_effective.csv --out reproduced/q1_source_closeout
```

更上游的点观测融合也已从公开保留观测复算通过。先从 OPERA 的固定提交下载
[`mosaic_geobursts.py`](https://raw.githubusercontent.com/opera-adt/RTC/c5cc7403af16bb67fd14f43bf2aec15c6a422297/src/rtc/mosaic_geobursts.py)，
保存为 `inputs/upstream/mosaic_geobursts.py`。其 SHA256 必须为
`3662754ca29cbe02d744f9b3c2ea1f2423d21987e17d0d142d6d4fbe690e6947`，入口会校验。
使用包含 GDAL Python bindings (`osgeo`)、Rasterio、NumPy、Pandas 和 PyArrow 的分析环境：

```bash
python src/explore_q1_fusion.py --input experiments/explore-q1-fusion-20261124/inputs --official inputs/upstream/mosaic_geobursts.py --out reproduced/q1_fusion
```

`--official` 只替换本次执行使用的模块位置；原 `runtime.json` 及全部输入哈希仍先通过原验收。
2026-12-02 的独立运行覆盖 386 个位置、1,300 次事件和 1,005 个固定配对；五组事件/来源数组逐元素一致，
十份统计输出在绝对/相对容差 `1e-12` 内一致，1,560 次融合校验和 48 次 Q1/LOYO 校验通过。
这是从已公开 burst 点级观测到融合与统计的复算，没有重新下载原始 SAR 或重跑全影像镶嵌。

`src/write_q1_burst_fusion_results.py` 是正式表和配套图的生成器，读取上述原始冻结目录，并输出到 `experiments/results-q1-q2-update-20261126/q1/` 及其声明的 manuscript tables/figs 目录。若执行该脚本，应在独立副本中运行；正文几何相关表为 TeX 手工排版，科学值以归档 CSV 为准，不另造一个不存在的自动生成入口。

## Q1：Figures 7、8 及补充空间图

推荐使用新增加的可选 `--replay-root .` 路线；[完整命令与验收结果](DISPLAY_REPLAY.md) 已提供。2026-11-30 从公开 source-data ZIP 在独立目录跑通两条命令，生成三幅图；原收据与数组哈希检查保持启用，两份数值摘要和显示支持一致。随后使用 `requirements-q1-figures.txt` 对应的 Matplotlib 3.11.0 补测，三幅 PDF 在 144 dpi 下均与采用图逐像素一致。下面保留历史 Linux 部署方式供追溯。

本次从远端补回了实际渲染数组：11 组 VV 的 `abs_mean_diff`、`mean_abs_diff`、`loyo_mean_gain`，对应 `SD_delta`、两个瓦片 DEM、逐轨 LIA/ANF/valid、几何分箱表和最终块收据。它们是冻结统计的显示输入，不是重新推理生成的结果。取回后逐文件核对远端 SHA256；大体量原始 burst 与全体像元计算 NPZ 没有重复打包。

原绘图脚本保留绝对 Linux 身份路径及收据哈希。为了使用原脚本而不改写验收证据，可在独立 Linux 环境中把下列数据目录只读绑定到原路径：

| 包内目录（相对 `manuscript_analysis_review1/`） | 原绘图读取路径 |
|---|---|
| `experiments/q1-final-pixel-evidence-20261128/17MPU` | `/srv/s1grits/analysis_runs/q1_native_full_20261117/results` |
| `experiments/q1-final-pixel-evidence-20261128/17MQV` | `/srv/s1grits/volumes/hddb/analysis_outputs/17mqv_science_20261118/q1` |
| `experiments/q1-geometry-amplitude-20261120/remote/17MPU/geometry` | `/srv/s1grits/analysis_runs/q1_geometry_20261120/17MPU/geometry` |
| `experiments/q1-geometry-amplitude-20261120/remote/17MQV/geometry` | `/srv/s1grits/analysis_runs/q1_geometry_20261120/17MQV/geometry` |
| `experiments/q1-figure7-20261121` | `/srv/s1grits/analysis_runs/q1_figure7_20261121` |
| `experiments/q1-figure7-20261122` | `/srv/s1grits/analysis_runs/q1_figure7_20261122` |

只在独立环境建立这些映射，不替换已有生产路径。重绘入口和冻结代码保存在 `experiments/q1-figures-split-20261123/code/`。使用原命令的共同参数：

```bash
python experiments/q1-figures-split-20261123/code/q1_figure7_combined_vv.py --mpu /srv/s1grits/analysis_runs/q1_figure7_20261122/mpu_label_options_01/A_external --mqv /srv/s1grits/analysis_runs/q1_figure7_20261122/mqv_unified_01/17MQV --geometry /srv/s1grits/analysis_runs/q1_figure7_20261121/geometry_fine_01/vv --dem /srv/s1grits/analysis_runs/q1_figure7_20261122/combined_dem_01/terrain --mpu-only --out reproduced/q1_17MPU
python experiments/q1-figures-split-20261123/code/q1_figure7_combined_vv.py --mpu /srv/s1grits/analysis_runs/q1_figure7_20261122/mpu_label_options_01/A_external --mqv /srv/s1grits/analysis_runs/q1_figure7_20261122/mqv_unified_01/17MQV --geometry /srv/s1grits/analysis_runs/q1_figure7_20261121/geometry_fine_01/vv --dem /srv/s1grits/analysis_runs/q1_figure7_20261122/combined_dem_01/terrain --selected-mqv --out reproduced/q1_17MQV
```

第二条同时生成 17MQV 主图和剩余三行补充图。输出目录必须尚不存在。原执行参数、图行分配和源表一致性证据位于 `experiments/q1-figures-split-20261123/render_commands.json`、`data_verification.json` 及两份 `render_*/figure_receipt.json`。

## 原始数据与验证边界

本包提供已用产品 ID、处理版本、获取时间、轨道、样点、掩膜、配对和源文件校验身份。重新获取原始 RTC 后，应先匹配这些身份并恢复 native CRS/网格，再用已提供的 native 计算脚本生成新运行目录。当前公共产品目录可能已新增处理版本，因此“相同地点与月份重新查询”不保证与冻结实验相同。

绘图输入、源表、元数据及回传数值数组均可独立检查；已归档的原验收记录证明其当时的执行范围。本次归档不声称重新下载全部影像或重新执行全瓦片科学实验。数据包的发布状态、DOI 和最终文件 SHA256 以总发布清单为准。
