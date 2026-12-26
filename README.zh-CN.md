<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/logo-dark.png">
    <img src="assets/logo/logo.png" width="200" alt="S1-GRiTS 标志">
  </picture>
</p>

<p align="center">
  <em>面向智能体直接调用的 Sentinel-1 遥感时空数据立方体。</em>
  <br>
  <em>每个像素来源可追溯，成像几何不丢失。</em>
</p>
<p align="center"><a href="README.md">English</a> | <strong>简体中文</strong></p>
<p align="center">
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&amp;logoColor=white" alt="Python 3.12"></a>
  <a href="https://github.com/ottoKae/S1-GRiTS/releases/tag/v4.1.0"><img src="https://img.shields.io/badge/version-4.1.0-orange" alt="Version 4.1.0"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-PolyForm%20NC-green" alt="License: PolyForm Noncommercial"></a>
</p>
<p align="center">
  <a href="docs/installation.md"><img src="https://img.shields.io/badge/Windows-0078D4?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI%2BPHBhdGggZmlsbD0id2hpdGUiIGQ9Ik0xIDFoMTB2MTBIMXptMTIgMGgxMHYxMEgxM3pNMSAxM2gxMHYxMEgxem0xMiAwaDEwdjEwSDEzeiIvPjwvc3ZnPg%3D%3D" alt="Windows"></a>
  <a href="docs/installation.md"><img src="https://img.shields.io/badge/Linux-FCC624?logo=linux&amp;logoColor=black" alt="Linux"></a>
  <a href="docs/installation.md"><img src="https://img.shields.io/badge/macOS-000000?logo=apple&amp;logoColor=white" alt="macOS"></a>
</p>

---

把零散的 Sentinel-1 OPERA RTC burst 整理到统一的 MGRS 格网上，构建**可查询、可增量追加的 Zarr Data Cube**。一次建库，后续直接复用数据进行特征提取与时序分析。

S1-GRiTS 读取 ASF 公开提供的 OPERA RTC-S1 数据，区分轨道与处理变体，通过层级 Catalog 记录数据来源，并支持按需导出 COG 和 STAC。

![S1-GRiTS 工作流程](assets/workflow.png)

*S1-GRiTS 工作流程，见配套论文 Figure 1。*

Sentinel-1 时间序列表达的变化既受地表动态影响，也受观测获取条件及数据组织方式影响。不同轨道之间存在可重复的后向散射偏移，同一轨道内部的来源选择与融合也会改变像元时间序列。保留获取身份和原始观测，使这些影响能够被识别、量化和追查，并允许用户根据研究目标重新构建时间序列。

> **V4.1.0**　增量更新后，瓦片和全局目录都保留同方向的不同轨道。下载重试耗尽后，任务摘要和退出码会报告失败。已有静态 COG 时也可补建缺失的 Zarr。查看[相对 4.0.0 的更新](CHANGELOG.md)、[按任务查找命令](docs/entry_points.md#tasks)和[升级说明](docs/migration_v4.md)。

## 核心特性

- **Cube 生产**：逐景与月度产品、配套静态几何图层，以及相容配置下的增量更新。
- **可选处理策略**：同次获取内的 burst 拼接、TV/NLM 滤波、Ratio/RVI/GLCM 特征、月度 mean/median 合成与时间插值。
- **灵活读取与派生**：通过 Catalog 选择产品实例，读取虚拟视图、保存派生产品、组合相容的多轨月产品，或镶嵌相邻瓦片。
- **时序分析**：可选的本地 LandTrendr、CUSUM 后端，以及需明确选择的 Earth Engine 单点分段分析。

## 从哪里开始

- **没有数据，想先体验**：运行下面的本地小样本。
- **已经有 Cube**：[选择并读取已有产品](#读取已有-cube)。
- **需要真实观测**：[配置生产任务](#从-asf-数据构建-cube)。
- **熟悉 Coding Agent**：[直接从 skill 开始](#使用-coding-agent)。

## 快速本地体验

用一个包含 4 个日期、4×5 个像元的合成 Cube，完成月度合成并查看结果。

### 1. 安装

在 **4.1.0 源码根目录**使用 Python 3.12 执行以下命令。获取已发布的软件包或带版本标签的源码见[安装指南](docs/installation.md)。

```sh
python -m pip install -e .
python -m s1grits --version
```

Windows、Linux 和 macOS 的环境准备方法见[安装指南](docs/installation.md)。

### 2. 生成小样本

```sh
python tools/create_demo_cube.py --output demo-run/input
```

### 3. 派生月度产品

```sh
python -m s1grits derive_cube --catalog-root demo-run/input --item-id demo-scenes --output demo-run/monthly-mean --start 2026-01-01 --end 2026-03-31T23:59:59Z --features ratio rvi --filter none --monthly mean
```

### 4. 查看结果

```sh
python -c "from s1grits.resolver import CubeResolver; r=CubeResolver('demo-run/monthly-mean'); ds=r.open(r.catalog.iloc[0]); print(ds[['VV_dB','Ratio','RVI','n_obs']].isel(x=2,y=2).to_dataframe().to_string()); ds.close()"
```

该像元的预期结果为：

| 月份 | VV_dB | Ratio | RVI | n_obs |
| --- | ---: | ---: | ---: | ---: |
| 2026-01 | 6.020600 | 0.25 | 0.8 | 3 |
| 2026-02 | NaN | NaN | NaN | 0 |
| 2026-03 | 6.020600 | 0.25 | 0.8 | 1 |

均值在线性功率域计算，再转换为 dB；2 月没有观测。输出目录包含 Zarr 产品、Catalog 和记录父数据及处理参数的 `derivation.json`。月度中值合成和更多结果检查见[完整教程](docs/getting_started_existing_cube_ZH.md)。

## 读取已有 Cube

先查看产品列表，再选择一个 `item_id`：

```sh
python -m s1grits catalog inspect --output-dir my-cube
```

```python
from s1grits.resolver import CubeResolver

cube = CubeResolver("my-cube")
print(cube.catalog[["item_id", "tile_id", "product_type", "track", "processing_signature"]])
row = cube.catalog.loc[cube.catalog.item_id.eq("YOUR_ITEM_ID")].iloc[0]
with cube.open(row) as ds:
    print(ds)
```

选定产品后，可直接进行[特征与滤波](docs/cube_derivatives.md)、[虚拟视图](docs/cube_views.md)、[时间插值](docs/temporal_interpolation.md)或[时序分析](docs/segmentation.md)。这些工具读取已有数据，并写出独立结果。

## 从 ASF 数据构建 Cube

先生成配置：

```sh
python -m s1grits init my_run.yaml
```

按任务修改 `my_run.yaml` 的 `roi`、`time` 和 `output`。下面选择一个瓦片、一个轨道方向和 2026 年 1 月。**请替换整个 `time` 段，包括默认的 `full` 项**：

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

生成的模板默认输出月度产品。如需同时保留逐景产品，设置 `processing.monthly.only: false`。然后检查并运行：

```sh
python -m s1grits doctor --config my_run.yaml
python -m s1grits process_scenes --config my_run.yaml
```

当前公开 OPERA RTC 下载无需 Earthdata 登录。空间处理、月合成和内存设置见[配置指南](docs/configuration.md)，生成的目录见[输出说明](docs/outputs.md)。

偏好图形界面时，可按 [Web 指南](docs/webapp.md)配置任务、运行生产并浏览 Catalog。

## 使用 Coding Agent

在仓库中向 Agent 发送：

> 读取 `agents/skills/s1grits-analysis/SKILL.md`，跑通合成 Cube 示例，在 `agent-demo` 下生成月度 mean 的 Ratio/RVI 产品，并展示执行命令、结果位置和三个月的数值表。

新建或续跑 Cube 时，使用 [`s1grits-cube`](agents/skills/s1grits-cube/SKILL.md)，提供区域、时段、轨道方向和输出目录；使用已有数据时，选择 [`s1grits-analysis`](agents/skills/s1grits-analysis/SKILL.md)。

**YAML 保存生产配置，CLI/Python 执行计算，skill 帮助 Agent 选择并调用同一套操作。** 更多例子见 [Agent 工作流](docs/agent_workflows_ZH.md)。

## 复现论文

[论文复现指南](manuscript_analysis_review1/docs/PAPER_REPRODUCTION.md)列出图表对应的数据、环境、命令和预期结果。可以先复现 Figure 9 与 Tables 3、6、7；Figure 9 的最终排版使用当前仓库中的绘图入口。

[分析代码](manuscript_analysis_review1/README.md) · [公开数据](manuscript_analysis_review1/DATA_RELEASES.md)

## 文档

[文档索引](docs/README.md)按安装、生产、数据读取、可选工具和维护组织使用指南。

常用参考：[CLI](docs/cli.md) · [Python API](docs/python_api.md) · [示例](docs/examples.md) · [FAQ](docs/faq.md) · [数据交接](docs/DATA_HANDOFF_ZH.md)。

## 许可与引用

S1-GRiTS 使用 [PolyForm Noncommercial 1.0.0](LICENSE)，商业使用采用单独的[商业许可](LICENSE-COMMERCIAL.md)。

研究中使用 S1-GRiTS 时，请引用实际使用的软件版本及配套论文；论文目前处于审稿阶段。引用信息见 [CITATION.cff](CITATION.cff)。
