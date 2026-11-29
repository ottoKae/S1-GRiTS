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
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.12+-blue.svg" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-PolyForm%20NC-green.svg" /></a>
  <a href="https://github.com/ottoKae/S1-GRiTS"><img src="https://img.shields.io/badge/version-3.0.1rc1-orange.svg" /></a>
</p>

---

<p align="center">
  S1-GRiTS（Sentinel-1 Gridded RTC Time Series）是一个 Python 软件包，用于从 ASF OPERA RTC-S1 产品构建可直接分析的 Sentinel-1 SAR 时序数据立方体。它将 burst 级观测转换为按 MGRS 对齐、时间一致的 Zarr 数据立方体，并可按需导出 COG。
</p>

## 已有数据的实验使用与交接

收到 Zarr 后，先核对这一批数据实际使用的处理流程、数值单位、合成域及来源映射；当前源码和变量名不能替代历史生产证据。参见[数据交接说明](docs/DATA_HANDOFF_ZH.md)和[交接 skill](agents/skills/s1-data-handoff/SKILL.md)。按[只读元数据导出指南](docs/PROVENANCE_READONLY_ZH.md)使用 `python -m s1grits.provenance build` / `verify`，或按[可选月度生产记录指南](docs/PROVENANCE_WORKFLOW_ZH.md)及 [YAML 示例](config/provenance_monthly.example.yaml)记录来源、追加／替换及提交恢复。生产留痕默认关闭，支持范围、可复现检查与局限直接写在使用指南中。每批数据的覆盖、处理证据和未知项应随数据交付。元数据导出不改写影像；已有库可按 [`attach` 入库说明](docs/PROVENANCE_READONLY_ZH.md#attach-historical-metadata)附入经核验的历史 release。完整影像交付尚无自动复制／打包入口。

3.0.1rc1 对带逐代次历史说明的新包采用发布语义 v2，配套使用 GRiTS-Resolver 0.3.1rc1；旧 v1 仍可读取，表契约和 data_revision 算法不变。当前历史库无需为软件更新立即重发。大批次生产前请先查看[月度工作流与性能边界](docs/PROVENANCE_WORKFLOW_ZH.md)。

文档分工：`docs/` 保存随仓库发布的使用说明、接口与维护指南；`docs/_work/` 保存本地实施计划、执行记录和阶段验收报告，整个目录不进入 Git 和源码发行包。公开说明必须独立可用，不链接本地过程材料。可复用测试仍放 `tests/`；证明实际处理过程的批次证据仍须随数据交付，不能只保存在本地过程目录。

## 复现论文

从[英文复现指南](manuscript_analysis_review1/docs/PAPER_REPRODUCTION.md)开始：下载四个公开附件，
安装轻量 Python 环境，即可使用当前绘图入口重绘最终 Figure 9，或核验 Tables 3、6、7。
指南逐项列出当前论文图表对应的数据、命令与预期输出。

[代码与实验记录](https://doi.org/10.5281/zenodo.24622165) |
[全部公开数据](manuscript_analysis_review1/DATA_RELEASES.md) |
[研究代码](manuscript_analysis_review1/README.md)

快速体验使用归档测量结果。完整影像处理和地图重绘所需的额外输入及环境，见复现指南。

## 功能特点

S1-GRiTS 面向需要开展大范围、长时序 SAR 分析，同时希望避免重复处理原始数据的科研和业务用户。

**三类数据产品：**

- **月度合成数据**：多年、月尺度时序数据。
- **逐景数据**：适用于事件检测的高时间分辨率产品。
- **静态图层**：与动态数据逐像素对齐、时间不变的成像几何参考变量。

**核心能力：**

1. **Zarr 优先的数据立方体架构**：Zarr 是主要时序产品，新建 store 统一采用 Zstandard level 7 无损压缩；COG 和预览图为可选衍生输出。
2. **云原生 S3 流式处理**：从 ASF S3 直接读取，无需将源数据落盘。
3. **MGRS 格网对齐**：产品按原生 UTM 投影对齐至 100 km MGRS 瓦片。
4. **升降轨分离**：保证成像几何一致性。
5. **成像组策略**：按轨道、轨迹和帧组织 burst，保持时间一致性。
6. **标准化 Gamma0 辐射量**：基于经过辐射地形校正的 OPERA RTC-S1。
7. **双重斑点抑制**：时间中值合成与可选 TV-Bregman 空间滤波。
8. **时序增量更新**：新数据追加到 Zarr，无需重建历史数据。
9. **STAC 1.1.0 元数据**：配合 Parquet 目录实现快速检索。
10. **分析 API**：提供数据读取、时间序列提取、可视化和验证等模块。

**典型应用：** 长期形变监测、农作物分类、森林变化检测、洪涝灾害评估、土地利用与覆盖制图。

![MGRS 镶嵌示例](notebooks/S1-GRiTS-f1-exmaple.png)
**图 1：** 中国武汉地区的 burst 优先 MGRS 格网镶嵌。

![瓦片合成示例](notebooks/S1-GRiTS-f12-tile.jpg)
**图 2：** 厄瓜多尔大陆及其 17MPU 瓦片，展示去斑后的空间一致性和无接缝拼接效果。

![时间序列示例](notebooks/S1-GRiTS-f2-TS-exmaple.jpg)
**图 3：** 代表性地物在 2017—2025 年的 Sentinel-1 后向散射时间序列。

---

## 快速开始

```bash
# 1. 安装并包含正式中文 Web 控制台（Python 3.12）
pip install "s1grits[web]"

# 2. 可选：为 ASF 下载配置 Earthdata 认证
#    在 ~/.netrc 中填写 urs.earthdata.nasa.gov 凭据，详见 docs/installation.md

# 3. 从已安装 wheel 生成配置，不需要克隆 GitHub 仓库
s1grits init my_run.yaml

# 4. 检查环境和配置，然后运行
s1grits doctor --config my_run.yaml
s1grits process_scenes --config my_run.yaml

# 5. 在网页界面浏览结果
s1grits serve --root /path/to/output --port 5556
```

当前随 Python 包发布的是 **v3 中文控制台**。已经移除的
Streamlit/英文原型不再打包或跟踪；以后需要英文界面时，应从同一套中文前端做国际化，
不再维护第二套相互漂移的页面代码。

conda、源码安装、可选依赖、认证和首次运行说明见 **[安装文档](docs/installation.md)**。

## static 静态图层

static 是 scenes 或月度立方体中不随时间变化的配套数据。S1-GRiTS 按 `瓦片 + 轨道方向 + 轨道` 保存一次六个 OPERA RTC-STATIC 变量：局部入射角、入射角、叠掩/阴影掩膜、视数以及 β0/σ0 面积归一化因子。static 与动态产品共用完全一致的像素网格、瓦片目录、根 catalog 和 `geometry_group_id`。static 数值不进行去斑、空间滤波、归一化或时间合成，也不会沿时间轴重复存储。

新建任务时，在同一个 scenes YAML 中启用后处理：

```yaml
static_layers:
  run_after_scenes: true
  grid_reference: required
  reference_product_type: smonthly   # 逐景立方体改为 scenes
  on_failure: fail
```

随后照常运行：

```bash
s1grits process_scenes --config my_run.yaml
```

如果动态立方体已经存在，可在同一个根目录中补齐缺失的 static。`--product-label` 必须填写 `catalog.parquet` 中准确的动态产品标签；只有 catalog 缺失或过期时，才需要先执行 `catalog resync`。`static ensure` 支持幂等重跑：完整的配对产品会被跳过，只创建缺失的成像几何组。

```bash
# 仅当 catalog.parquet 缺失或过期时执行：
s1grits catalog resync --output-dir /path/to/output
s1grits static ensure --output-dir /path/to/output --product-label smonthly_ASCENDING
# 可选：使用 --tile 17MPU 限定瓦片；多个瓦片可重复传入 --tile
```

系统有意不支持独立 static YAML，因为 static 必须从权威动态产品取得成像几何和像素网格。详细规则见 **[static/scenes 对齐说明](docs/workflows.md#static-alignment)**。

## 文档

先按要完成的任务进入，需要时再查详细参数。

| 要做什么 | 阅读入口 |
|---|---|
| 安装并完成首次检查 | [安装](docs/installation.md) |
| 下载逐景／月度影像及配套 static | [工作流](docs/workflows.md)、[网页界面](docs/webapp.md)、[配置参考](docs/configuration.md) |
| 理解并交接已有数据 | [输出结构](docs/outputs.md)、[数据交接](docs/DATA_HANDOFF_ZH.md) |
| 记录或核查处理过程 | [月度生产留痕](docs/PROVENANCE_WORKFLOW_ZH.md)、[历史元数据导出](docs/PROVENANCE_READONLY_ZH.md) |
| 读取数据、准备分析输入 | [Python API](docs/python_api.md)、[示例](docs/examples.md) |
| 排查问题 | [常见问题](docs/faq.md) |

技术与维护参考：[命令行](docs/cli.md)、[目标格网与插值](docs/target-grid-resampling-v1.md)、
[架构](docs/architecture.md)、[分块内存](docs/scenes_blockwise_architecture.md)、
[发布流程](docs/release.md)和[更新日志](CHANGELOG.md)。

## 许可证与引用

### 许可证

版权所有 2026 KaeRao。

S1-GRiTS 采用双重许可：

- **非商业用途**（学术研究、教育、个人项目、政府或非营利研究、评估）：遵循 **[PolyForm Noncommercial License 1.0.0](LICENSE)**，保留署名后可用于非商业目的的使用、修改和再分发。
- **商业用途**（用于营利性产品、服务或运营）：需要单独取得商业许可，请阅读 [LICENSE-COMMERCIAL.md](LICENSE-COMMERCIAL.md) 并联系作者。

许可证只规定分发和使用条件，不限制本地技术执行。v2.3.0 之前发布的版本仍按其原 Apache-2.0 条款提供给当时的接收者。

### 引用

在研究中使用 S1-GRiTS 时，请同时引用论文和软件。

**论文（审稿中）：**

```text
Rao, K., Lei, L., Dong, S., Alvarez, C. I., Zou, L., Hu, Z., & Wu, Z. (2026).
Sentinel-1 Gridded Time Series (S1-GRiTS): Geometry-traceable SAR Data Cubes
for decadal vegetation monitoring in cloud-prone regions. (under review).
```

**软件：**

```text
KaeRao. (2026). S1-GRiTS: Sentinel-1 Gridded RTC Time Series Data Cube (Version 3.0.0).
GitHub: https://github.com/ottoKae/S1-GRiTS
```

**BibTeX：**

```bibtex
@article{rao2026s1grits,
  author  = {Rao, Keyi and Lei, Lei and Dong, Shixin and Alvarez, Cesar Ivan
             and Zou, Linxin and Hu, Zhongwen and Wu, Zhaocong},
  title   = {Sentinel-1 Gridded Time Series (S1-GRiTS): Geometry-traceable SAR
             Data Cubes for decadal vegetation monitoring in cloud-prone regions},
  year    = {2026},
  note    = {under review}
}

@software{s1grits2026,
  author       = {KaeRao},
  title        = {S1-GRiTS: Sentinel-1 Gridded RTC Time Series Data Cube},
  year         = {2026},
  version      = {3.0.0},
  url          = {https://github.com/ottoKae/S1-GRiTS},
  note         = {A companion paper is under review}
}
```

## 致谢

**[@ottoKae](https://github.com/ottoKae)** 负责 S1-GRiTS 的整体设计与规划、真实数据测试和验证、最终用户可用性以及全部交付物的质量保证。

burst 到 MGRS 瓦片的枚举和空间滤波方法大量参考了 **OPERA/JPL** 的 [dist-s1-enumerator](https://github.com/opera-adt/dist-s1-enumerator) 项目，感谢其基础工作。

S1-GRiTS 建立在 NASA OPERA（Observational Products for End-Users from Remote Sensing Analysis）RTC-S1 产品之上，感谢 JPL OPERA 团队提供可直接分析的 SAR 数据。

代码优化和生产化实现得到 **[@claude](https://claude.ai)**（Anthropic）的协助。

## 参与贡献

S1-GRiTS 正在持续开发，欢迎通过 GitHub Issues 提交代码、错误报告和功能建议。

```bash
# 克隆仓库
git clone https://github.com/ottoKae/S1-GRiTS.git
cd S1-GRiTS

# 创建开发环境
conda env create -f environment.yml --solver=libmamba
conda activate py312_s1grits

# 以可编辑模式安装
pip install -e .
```

问题或功能建议请提交至：https://github.com/ottoKae/S1-GRiTS/issues

---

*README 最后更新：2026-08-11 | 版本 3.0.0*
