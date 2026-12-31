<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/logo-dark.png">
    <img src="assets/logo/logo.png" width="189" height="189" alt="S1-GRiTS 标志">
  </picture>
</p>
<p align="center">
  <strong>在本地构建 Sentinel-1 雷达数据立方体。</strong><br>
  <em>沿同一轨道，追踪同一地点的多年变化。</em>
</p>
<p align="center"><a href="README.md">English</a> | <strong>简体中文</strong></p>
<p align="center">
  <a href="docs/installation.md"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&amp;logoColor=white" alt="Python 3.12"></a>
  <a href="#快速本地体验"><img src="https://img.shields.io/badge/CLI-s1grits-FE7402" alt="s1grits CLI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GRiTS%20NC%201.0-226476" alt="GRiTS 非商业软件许可 1.0"></a>
</p>
<p align="center">
  <a href="#从-asf-数据构建-cube"><img src="https://img.shields.io/badge/OPERA-RTC--S1-042566" alt="OPERA RTC-S1"></a>
  <a href="docs/outputs.md"><img src="https://img.shields.io/badge/Zarr-v3-117971" alt="Zarr v3"></a>
  <a href="#读取已有-cube"><img src="https://img.shields.io/badge/Parquet-6B51A3" alt="Parquet"></a>
</p>
<p align="center"><a href="#香港国际机场北侧的雷达时序">香港案例</a> · <a href="#快速本地体验">快速开始</a> · <a href="#读取已有-cube">读取</a> · <a href="#从-asf-数据构建-cube">建库</a> · <a href="#文档">文档</a></p>

---

🛰️ **[S1-GRiTS](https://github.com/ottoKae/S1-GRiTS)** 是 [GRiTS Data Cubes](https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/blob/main/README.zh-CN.md) 系列的雷达工具。可从 ASF 获取公开的 Sentinel-1 OPERA RTC 数据，无需登录。

🌍 按 MGRS 瓦片、升降轨方向和相对轨道组织影像，保留观测来源与成像几何。<br>
📦 将逐景或月合成产品增量写入 Zarr v3，用 Parquet 目录查找产品。<br>
📈 在固定窗口跟踪 VV、VH 后向散射，核对每个像元的有效观测数。<br>
🤖 通过命令行或 [AI Agent](#使用-coding-agent) 运行离线示例。

![S1-GRiTS 工作流程](assets/workflow.png)

*论文 Figure 1　S1-GRiTS 工作流程* · [复现论文](#复现论文)

Sentinel-1 时间序列表达的变化既受地表动态影响，也受观测获取条件及数据组织方式影响。不同轨道之间存在可重复的后向散射偏移，同一轨道内部的来源选择与融合也会改变像元时间序列。保留获取身份和原始观测，使这些影响能够被识别、量化和追查，并允许用户根据研究目标重新构建时间序列。

## 香港国际机场北侧的雷达时序

香港国际机场北侧，同一块 **400 × 400 m** 样区的雷达回波在十年间如何变化？这组时序覆盖 **2016 年 4 月至 2026 年 6 月**。图中选取了三个代表月份。白框内的 VV 后向散射中位数从 2018 年 3 月的 **−18.10 dB** 升至 2021 年 2 月的 **−12.07 dB**，到 2026 年 1 月回落至 **−16.51 dB**。

<p align="center">
  <a href="assets/hong-kong-s1.zh-CN.png">
    <picture>
      <source media="(max-width: 600px)" srcset="assets/hong-kong-s1-mobile.zh-CN.png">
      <img src="assets/hong-kong-s1.zh-CN.png" alt="香港国际机场北侧三期 VV 月合成图。白框内 VV 和 VH 的后向散射曲线覆盖 2016 年 4 月至 2026 年 6 月，有效 120 个月，三处空档保留。">
    </picture>
  </a>
</p>

三幅 30 m VV 月合成图共用色阶。A、B、C 对应曲线上的三个标记月。升轨 11 的 **123 个月中有 120 个月**可用，其余三个月以灰带标出，未插值。

[读取固定窗口](#读取固定窗口的月序列) · [Sentinel-2 同地对照](https://github.com/ottoKae/S2-GRiTS/blob/main/README.zh-CN.md#香港国际机场北侧的地表变化)

S1 展示雷达月合成，S2 展示同月一次过境的光学影像。可对照地表形态，曲线数值不能直接比较。

<details>
<summary>样区、轨道与有效月份如何确定</summary>

- **数据**　本例单独取自粤港澳大湾区历史归档，瓦片 `49QGE`，升轨 11，30 m。选用 `49QGE_ASCENDING_TK11_smonthly`，处理变体 `smonthly_raw_nanmedian`，处理签名 `p260959a7f51`。该库由 3.0.0 写入，用 4.1.0 的 `CubeResolver` 读取。仓库只附静态图，精确复算需要相同的历史选景和处理记录。
- **位置**　EPSG:32649，白框东坐标 800160–800560 m，北坐标 2472120–2472520 m。按像元中心落入白框取样，得到 13 × 13 个雷达像元。以零起算的 `(行, 列, 高, 宽)` 表示，样区为 `(1636, 6217, 13, 13)`，地图为 `(1563, 6048, 210, 354)`。地图上方为网格北，VV 显示范围为 −24 至 +3 dB。统计使用未截断值。
- **网格核验**　历史目录与 Zarr 内的 `grid_id` 不同。已逐项核对坐标系、仿射变换、数组尺寸及全部像元中心坐标。S1 地图边缘相对 S2 向东 10 m，白框的地面边界完全相同，两套网格独立取样。
- **统计**　VV 为同极化，VH 为交叉极化，均为 γ⁰ 后向散射。每月只在 `VV_dB` 与 `VH_dB` 均有限且 `n_obs > 0` 的像元上，分别计算两个波段的空间中位数。可用月份均有 169 个配对像元。`n_obs` 用于核对像元支持情况，不据此推算全区过境次数。
- **空档**　2016-04 至 2026-06 共 123 个月。2024-07 和 2025-06 没有本地月份记录。2025-02 有月份记录，白框内没有有效像元。该序列仅描述这一轨道与样区，无法单独确定地表变化的原因或确切日期。

OPERA RTC-S1 via ASF. Contains modified Copernicus Sentinel data 2016–2026.

</details>

## 快速本地体验

没有卫星数据也能试跑。安装后可离线完成本节操作。示例用 4 个日期、4 × 5 个像元的合成数据测试月均值与空月处理。香港案例使用历史月合成，和这个教学样本分开。

### 1. 安装

在 `4.1.1` 源码根目录使用 **Python 3.12**。Windows、Linux 和 macOS 的环境准备见[安装指南](docs/installation.md)。

```sh
python -m pip install -e .
python -m s1grits --version
```

### 2. 生成四期合成数据

每次使用全新的 `demo-run` 目录。Windows 用户请尽量缩短源码和输出目录的路径，避免 Zarr 临时文件写入失败。换目录时，同时替换下方命令和 Python 示例中的 `demo-run`。

```sh
python tools/create_demo_cube.py --output demo-run/input
```

### 3. 按月计算均值和双极化指标

```sh
python -m s1grits derive_cube --catalog-root demo-run/input --item-id demo-scenes --output demo-run/monthly-mean --start 2026-01-01 --end 2026-03-31T23:59:59Z --features ratio rvi --filter none --monthly mean
```

### 4. 核对一个像元的时间序列

输出目录 `demo-run/monthly-mean/` 包含独立的 Zarr 产品、Parquet 目录和 `derivation.json`。后者记录父产品和处理参数。这个新目录只应有一个产品。

```python
from s1grits.resolver import CubeResolver

result = CubeResolver("demo-run/monthly-mean")
row, = result.catalog.to_dict("records")
with result.open(row) as ds:
    pixel = ds[["VV_dB", "Ratio", "RVI", "n_obs"]].isel(y=2, x=2)
    print(pixel.to_dataframe().to_string())
```

| 月份 | VV_dB | Ratio | RVI | n_obs |
| --- | ---: | ---: | ---: | ---: |
| 2026-01 | 6.0206 | 0.25 | 0.8 | 3 |
| 2026-02 | NaN | NaN | NaN | 0 |
| 2026-03 | 6.0206 | 0.25 | 0.8 | 1 |

1 月有 3 次有效观测，3 月只有 1 次，两个月的 VV 月均值却相同。2 月没有输入，保留 `NaN` 和 `n_obs = 0`。因此查看曲线时也要核对观测数。

均值在 VV、VH 配对有效的线性功率上计算。用月均功率计算 `Ratio = VH / VV`、`RVI = 4 × VH / (VV + VH)`，VV 和 VH 以 dB 输出。月度中位数等其他示例见[完整教程](docs/getting_started_existing_cube_ZH.md)。

## 读取已有 Cube

已有数据时，先按产品类型、升降轨、相对轨道、网格和处理签名选定一个完整产品，再从 `ds.time` 读取实际观测日期。

<details>
<summary>按产品标识查找逐景观测</summary>

以下示例读取教学样本的四次观测。换用自己的库时，替换根目录和 `demo-scenes`。

```sh
python -m s1grits catalog inspect --output-dir demo-run/input
```

```python
from s1grits.resolver import CubeResolver

cube = CubeResolver("demo-run/input")
catalog = cube.catalog
print(catalog[["item_id", "tile_id", "product_type", "track", "processing_signature"]])
rows = catalog[catalog.item_id.eq("demo-scenes") & catalog.status.eq("complete")]
if len(rows) != 1:
    raise ValueError("Select one complete product by item_id")
with cube.open(rows.iloc[0]) as ds:
    print(ds.time.values)
    print(ds[["VV_dB", "VH_dB"]].isel(y=2, x=2).to_dataframe())
```

</details>

### 读取固定窗口的月序列

用[离线示例](#快速本地体验)生成的月产品，读取左上角 3 × 3 个像元。每月只保留 VV、VH 都有效且有观测的像元，分别计算两种极化的空间中位数。

```python
import numpy as np
import pandas as pd
from s1grits.resolver import CubeResolver


def window_series(ds, y, x, start, end):
    bands = ["VV_dB", "VH_dB"]
    box = ds[bands + ["n_obs"]].isel(y=y, x=x)
    w = box.sel(time=slice(start, end)).load()
    valid = (w.n_obs > 0) & np.isfinite(w.VV_dB) & np.isfinite(w.VH_dB)
    stats = w[bands].where(valid).median(("y", "x"), skipna=True)
    stats["valid_pixels"] = valid.sum(("y", "x"))
    table = stats.to_dataframe()
    table.index = table.index.to_period("M")
    return table.reindex(pd.period_range(start, end, freq="M"))


cube = CubeResolver("demo-run/monthly-mean")
row, = cube.catalog.to_dict("records")
with cube.open(row) as ds:
    series = window_series(ds, slice(0, 3), slice(0, 3), "2026-01", "2026-03")
print(series)
```

三个月的有效像元数依次为 **8、0、8**。2 月已归档，有效像元数为 0，两个波段的中位数均为 `NaN`。整月未归档时，补齐日历后有效像元数也为 `NaN`。

<details>
<summary>如何在香港机场样区使用同一函数</summary>

以下代码需要上文的历史月合成库。将 `path/to/cube` 换成库根目录，沿用上面的导入和函数。行列范围只适用于已核对的 30 m 网格。

```python
archive = CubeResolver("path/to/cube")
items = archive.catalog
match = items[
    items.item_id.eq("49QGE_ASCENDING_TK11_smonthly")
    & items.status.eq("complete")
    & items.processing_signature.eq("p260959a7f51")
]
record, = match.to_dict("records")
with archive.open(record) as ds:
    airport = window_series(ds, slice(1636, 1649), slice(6217, 6230),
                            "2016-04", "2026-06")
print(airport.loc[["2018-03", "2021-02", "2026-01"]])
```

三个标记月各有 169 个有效像元。换用其他数据时，先核对轨道、网格、处理签名和每月唯一的时间标签，再按地面坐标确定窗口。

</details>

接下来可进行[特征与滤波](docs/cube_derivatives.md)、[虚拟视图](docs/cube_views.md)、[时间插值](docs/temporal_interpolation.md)或[时序分析](docs/segmentation.md)。

## 从 ASF 数据构建 Cube

默认 OPERA RTC-S1 流程通过 NASA CMR 发现影像，从 ASF 下载公开文件，无需 Earthdata 账户。先在本地生成配置。

```sh
python -m s1grits init my_run.yaml
```

以下示例选择瓦片 `17MPU`、升轨方向和 2026 年 1 月。**替换整个 `roi`、`time` 和 `output` 段**，移除模板中 `time` 下的 `full`，其余配置保持不变。一个方向可能包含多条相对轨道。

```yaml
roi:
  manual_mgrs_tiles: ["17MPU"]
  flight_direction: "ASCENDING"
  polarization: "VV+VH"
time:
  years: [2026]
  months: [1]
output:
  base_dir: "./my-cube"
  existing_store: "resume"
  existing_month: "skip"
  formats: {cog: true, preview: true}
```

模板默认输出月合成产品。若要同时保留逐景观测，设置 `processing.monthly.only: false`。先检查配置。

```sh
python -m s1grits doctor --config my_run.yaml
```

**下面的命令会联网下载真实影像。** 即使只取一个月，也请先预留缓存和产品空间。完成后检查退出码、任务摘要及 `my-cube/` 下的目录。

```sh
python -m s1grits process_scenes --config my_run.yaml
```

在兼容的配置下，`existing_store: resume` 沿用已有网格，`existing_month: skip` 保留已写入月份。修改波段或处理方法时请先核对[配置指南](docs/configuration.md)与[输出结构](docs/outputs.md)。也可用[本地 Web 界面](docs/webapp.md)配置任务和浏览目录。

## 使用 Coding Agent

安装后，在源码目录用有终端权限的助手尝试下面的请求。

> 阅读 `agents/skills/s1grits-analysis/SKILL.md`。在全新的 `agent-demo` 目录离线运行四期合成示例，生成月均值、Ratio 和 RVI。列出执行命令、输出位置和三个月的数值及观测数。不要下载卫星数据。

新建或续跑 Cube 使用 [s1grits-cube](agents/skills/s1grits-cube/SKILL.md)，提供区域、日期、轨道方向和输出目录。读取已有数据使用 [s1grits-analysis](agents/skills/s1grits-analysis/SKILL.md)。两者都调用相同的 CLI 或 Python 接口，见 [Agent 工作流](docs/agent_workflows_ZH.md)。

## 核心特性

- 逐景 `scenes` 与月合成 `smonthly` 产品分轨道存储，配套的 `static` 层记录成像几何。
- 可选 TV/NLM 滤波、Ratio/RVI/GLCM 特征、月均值或中位数合成与时间插值。
- 可组合兼容的多轨月产品、镶嵌相邻瓦片，按需导出 COG 和 STAC。
- 分析可选本地 LandTrendr 和 CUSUM 后端。单点分段可显式选择 Earth Engine，香港示例只读取本地数据。

> **V4.1.0**　增量更新后，瓦片和全局目录都保留同方向的不同轨道。下载重试耗尽后，任务摘要和退出码会报告失败。已有静态 COG 时也可补建缺失的 Zarr。查看[相对 4.0.0 的更新](CHANGELOG.md)、[按任务查找命令](docs/entry_points.md#tasks)和[升级说明](docs/migration_v4.md)。

## 复现论文

[论文复现指南](https://github.com/ottoKae/S1-GRiTS/blob/v4.1.0/manuscript_analysis_review1/docs/PAPER_REPRODUCTION.md)列出图表对应的数据、环境、命令和预期结果。可以先复现 Figure 9 与 Tables 3、6、7。Figure 9 的最终排版使用当前仓库中的绘图入口。

[分析代码](https://github.com/ottoKae/S1-GRiTS/blob/v4.1.0/manuscript_analysis_review1/README.md) · [公开数据](https://github.com/ottoKae/S1-GRiTS/blob/v4.1.0/manuscript_analysis_review1/DATA_RELEASES.md)

## 文档

[文档索引](docs/README.md)按安装、生产、数据读取、可选工具和维护组织使用指南。

[CLI](docs/cli.md) · [Python API](docs/python_api.md) · [示例](docs/examples.md) · [FAQ](docs/faq.md) · [数据交接](docs/DATA_HANDOFF_ZH.md)。

## 许可与引用

**[GRiTS 非商业软件许可 1.0](LICENSE)**　自有代码从本版（`4.1.1`）起免费用于非商业科研、教学和个人项目。**禁止商用及有偿交付**，包括高校承接的有偿委托项目、企业内部商业运营和收费 API。旧版及第三方材料保留原有条款。 [适用示例](LICENSE-COMMERCIAL.md)

研究中使用 S1-GRiTS 时，请引用实际使用的软件版本及配套论文。论文目前处于审稿阶段。引用信息见 [CITATION.cff](CITATION.cff)。

软件许可仅适用于软件。OPERA 产品、原始卫星数据与衍生图件按各自来源条款使用和署名。
