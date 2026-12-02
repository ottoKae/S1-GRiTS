# S1-GRiTS documentation / 使用文档

Choose a guide by the task you want to complete. YAML configures Cube production;
CLI and Python run the tools; Agent skills help prepare and execute the same tasks.

按任务选择入口：生产 YAML 保存建库配置，CLI／Python 执行计算，Agent skill 协助组织调用。

## Start here / 开始使用

- **Try without data / 没有数据，先体验** — [Runnable examples (English)](examples.md) · [本地小样本教程（中文）](getting_started_existing_cube_ZH.md).
- **Install / 准备环境** — [Installation](installation.md), including Python 3.12 and optional dependencies.
- **Use an Agent / 通过 Agent 操作** — [Skills](../agents/skills/README.md) · [YAML、命令和 Agent 的配合](agent_workflows_ZH.md).
- **Choose an interface / 选择入口** — [CLI, Python and Web support](entry_points.md) · [Chinese Web interface / 中文 Web](webapp.md).
- **Upgrade / 升级已有环境** — [V3 to V4 migration](migration_v4.md).
- **Find help / 排查问题** — [FAQ](faq.md).

## Build and read a Cube / 建库与读取

- [Production workflows / 生产流程](workflows.md): scenes, monthly products and paired static layers.
- [YAML configuration / 配置参数](configuration.md) · [CLI reference / 命令参考](cli.md).
- [Outputs and Catalog / 输出目录与元数据](outputs.md): locate products, inspect provenance and explicitly export STAC.
- [Python API](python_api.md): select a product with `CubeResolver`, read arrays and call analysis tools.
- [Target grid and resampling / 目标格网与重采样](target-grid-resampling-v1.md): 30 m / 10 m mapping and units.

## Optional tools / 按需启用工具

- **Burst mosaicking / 同次获取 burst 拼接** — [Average](intra_pass_average.md), [burst centre](intra_pass_center.md), [number-of-looks weighting](intra_pass_looks.md); the default remains first-valid-pixel.
- **Derived products / 派生产品** — [Filtering, features and monthly composition](cube_derivatives.md) · [Temporal interpolation / 时间插值](temporal_interpolation.md).
- **Virtual products / 虚拟产品** — [Define, read and materialize views](cube_views.md) · [Multi-track monthly products / 多轨月产品](multitrack_monthly.md).
- **Time-series analysis / 时序分析** — [LandTrendr and CCDC adapters](segmentation.md) · [Public CUSUM](cusum.md) · [Backend availability and distribution](local_backends.md).
- **Neighbouring tiles / 邻接瓦片** — [Fixed-grid VRT/COG mosaics](grid_mosaic.md).
- **Points and regions / 点与区域** — [Extract from existing Cubes](spatial-products.md) · [Independent OPERA access](opera-spatial.md) · [Vector-to-grid indexing](stand-geographic-grid.md).

Each guide describes its input, output and supported combinations. Analysis tools
read existing Cubes; rebuilding or downloading is not a prerequisite.

各工具页说明输入、输出与支持的操作组合。使用已有 Cube 分析时，从产品选择开始即可。

## Share data / 数据交接

- [Dataset handoff / 数据交接说明](DATA_HANDOFF_ZH.md).
- [Read-only metadata export and verification / 只读元数据导出与核验](PROVENANCE_READONLY_ZH.md).
- [Optional production provenance and recovery / 可选生产记录与恢复](PROVENANCE_WORKFLOW_ZH.md).

## Develop and maintain / 开发维护

- [Architecture](architecture.md) · [Runtime call paths / 调用关系](call_flow.md).
- [Blockwise processing and memory / 分块处理与内存](scenes_blockwise_architecture.md).
- [Tests and local artifacts / 测试与本地产物](../tests/README.md) · [Benchmarks](../benchmarks/README.md).
- [Release checks / 发布检查](release.md) · [Change log](../CHANGELOG.md).

Public reusable helpers live in `tools/`; existing standalone audits remain in
`scripts/`. Local tooling and internal work notes are excluded from Git and packages.

公开可复用辅助程序放在 `tools/`，现有独立审计程序保留在 `scripts/`。本地 `tooling/`
与内部工作记录不进入 Git 或分发包。

Keep public guides in `docs/`. Internal design discussions, plans, learning notes
and detailed run records belong in the ignored `docs/_work/` directory.
