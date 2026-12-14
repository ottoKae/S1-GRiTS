# Upgrading S1-GRiTS / S1-GRiTS 升级说明

## 4.0.0 → 4.1.0

Use the [4.1.0 source checkout](installation.md) until publication. Existing YAML
files remain valid. The default interior NoData fraction limit changed from
`0.005` to `0.10`. Set `processing.interior_hole_max_frac: 0.005` explicitly
to reproduce the previous implicit screening. Installing the update leaves all stores and
Catalogs in place. Check both tracks and their static layers before resuming a
previously interrupted job. A previously missing record still needs verification.
For legacy static arrays without a completion marker or a companion COG,
an unwritten array can look like a valid all-nodata layer. The workflow keeps
the existing array in this case. Check its production log before relying on it.

- Scene queries include the entire last UTC day and omit gaps in the requested
  month list. If a query exhausts its retries, rerun the same request after
  service recovers. Empty plans left by failed tracked runs are queried again.
- If a Catalog cannot be read, restore read access or a verified backup before
  retrying. A static group with a recorded resampling mismatch requires a
  deliberate rebuild. Check the target grid and existing data first.
- Automation should check the process exit code and the per-tile summary. A batch
  that exhausts its allowed retries fails the tile. A completed rerun with no new
  data can still succeed.
- Static batch validation returns a failure when no monthly records can be checked.
  Run it on a Cube with paired monthly and static products.
- Scene mosaics include the full UTC day on both date boundaries. Empty output
  fails. Timestamp limits on analysis commands are unchanged.

### 从 4.0.0 升级后有哪些变化

4.1.0 发布前请从[对应源码](installation.md)安装。沿用已有 YAML、默认 FIRST 选源和原有产品目录。
内部空洞比例的缺省上限由 `0.005` 调整为 `0.10`，可能改变通过质控的过境。
复现原缺省筛选时，请显式设置 `processing.interior_hole_max_frac: 0.005`。
命令按[八类任务](entry_points.md#tasks)整理，脚本路径不变。

| 使用场景 | 4.1.0 的变化 |
| --- | --- |
| 元数据检索 | 仅查询指定月份，包含截止日期的整个 UTC 日。某个时段的查询重试耗尽时，受影响瓦片会在下载前失败。服务恢复后可按原配置重跑，失败遗留的空计划将重新查询。 |
| 增量更新 | 瓦片目录与全局目录保留同方向不同轨道的记录。同一实例重复写入时更新原记录，区分不同产品和 Zarr 组。输入目录读取失败时停止相应合并，恢复权限或核实备份后再重试。 |
| 下载与续跑 | 批次下载重试耗尽后，任务摘要记录失败，命令返回非零。未启用来源追踪时可续用先前成功批次。启用追踪时，失败批次不会标记为已完成。无新增数据仍可正常结束。 |
| 静态图层 | 按各轨实际格网解析重采样方法。已记录的方法冲突时，先核实格网，再决定是否覆盖重建。部分 burst 网络失败的图层可重试。已有完整 COG 或 Zarr 时可补建另一种格式。批量校验无适用月产品时返回非零。 |
| 并发与缓存 | 自动并发设置传递到逐景及静态处理。缓存清理仅匹配本工具的缓存文件名，删除失败不计入释放容量，可用 `cache prune --dry-run` 预览。 |
| 查询与镶嵌 | 目录统计按动态记录日期计算。要确认单个产品内的全部月份，请查看 Zarr 时间轴。逐景镶嵌按 UTC 包含起止两天，遇到轨道或处理版本歧义会提示明确选择，无任何输出时返回非零。 |

升级不会改写历史 Cube 或自动找回旧目录中遗漏的记录。恢复旧任务前，先核对各轨道的
Catalog 记录和静态图层。分析命令的时间戳边界保持不变。
旧静态数组如既无完成标记也无对应 COG，未写入和合法全缺测可能呈现相同结果。
程序保留此类数组，使用前请核对原生产日志。

## V3 to V4 migration / V3 至 V4 使用迁移

This guide covers upgrading from V3 to V4.0.0. Check the interpreter, imported
package and command help after installation. Installing a new version
does not rewrite, relocate or regenerate an existing Cube.

本文对应 V3 至 V4.0.0 的升级。升级软件不会自动修改历史 Cube，也不会把旧数据
标记成新算法的结果。安装后核对实际版本与命令入口。

## 1. Keep the old environment and verify the new one / 保留环境，核对入口

Keep the working V3 environment, YAML and dataset provenance. Prepare a separate
Python 3.12 environment using the [installation guide](installation.md); install
`s1grits==4.0.0` there. Optional backends have separate dependencies.

保留可工作的 V3 环境、原 YAML 和来源记录，按安装指南在独立 Python 3.12 环境安装
V4.0.0 软件包。需要 Web／视图时选择相应的 web／views 可选依赖；
LandTrendr、CUSUM 和 GDAL 的安装条件见各自指南。中文 Web 用于生产与 Catalog 浏览，
V4 可选分析工具使用 CLI／Python，具体范围见[入口支持矩阵](entry_points.md)。

```sh
python -c "import s1grits; print(s1grits.__version__); print(s1grits.__file__)"
python -m s1grits --help
python -m s1grits derive_cube --help
```

For a new production job, use `init` → edit YAML → `doctor` → `process_scenes`.
For an existing Cube, start with `catalog inspect` and an explicit item ID.
See [entry points](entry_points.md) for exact commands and supported interfaces.

新建 Cube 使用生产 YAML；已有 Cube 可以直接读取和派生。Agent skill 负责组织调用，
不替代 YAML、不包含另一套计算算法；无需 Agent 也可以执行同一 CLI／Python 流程。

## 2. Inspect before continuing production / 续跑前核对

The production framework, default first-valid-pixel rule and date/orbit grouping
remain. A 30 m auto warp uses exact coordinate transformation plus nearest
neighbour; aligned grids retain direct-copy handling. The 10 m auto continuous
route remains bilinear. This is not a guarantee of bitwise equality with every
historical V3 output.

默认生产流程保持，但精确坐标变换属于已明确的正确性更新。过去使用近似变换的跨格网
结果不会因安装而改变。需要采用新映射时，将选定范围重新生成到独立目标，保留旧产品
及其处理证据；不要把新旧映射结果无说明地混成同一历史序列。

Before resuming, compare the original YAML and recorded grid, method and product
identity with the requested run. Same array dimensions alone are insufficient:
CRS, transform and coordinates must also agree. Monthly mean and median are
different processing definitions. A rejected resume requires inspecting the
actual mismatch, not editing metadata to bypass it.

续跑必须沿用相容的网格与处理约定。改变分辨率、镶嵌／滤波／月合成方法时，应选择新的
产品输出并保留父来源。无法从历史记录确认参数时，明确保留未知项，不凭当前默认值补造。
只有需要重新计算的产品才重建；普通读取和已有 Cube 分析不需要重新下载 burst。

## 3. Connect existing products / 接入已有产品

Select the exact product instance and, where present, Zarr group. One catalog row
can reference a whole store containing multiple timestamps; catalog row counts
do not establish per-pixel coverage. Check values, masks and the internal time
axis before analysis.

需要将已有资产接入新集合时，按[旧 Catalog 接入说明](entry_points.md#older-catalogs--旧-catalog-的接入)
使用 CLI 将经核验的完整产品记录登记到新集合，保留资产原位及正确的 source root。
不要手工虚构签名或改影像来满足字段要求。新实例、group 和虚拟视图通过 Resolver
读取；Web 对这些表示的支持范围见[Web 指南](webapp.md)。

Registration and a virtual view do not copy imagery. A view retains its source
dependencies; materialization explicitly writes a new product. Preserve parent
paths and provenance when moving or sharing outputs. The catalog supports
hierarchical metadata and provenance; this release does not claim every output
is strictly compliant with all STAC schemas and extensions.

## 4. Verify a small independent output / 先验证小输出

Use the [existing-Cube tutorial](getting_started_existing_cube_ZH.md) for a
deterministic 4-date, 4×5 sample with expected mean/median, Ratio/RVI and missing
month results. For real data, begin with a small window and an explicit time
range. Save the command, selected item, parameters and native receipt.

派生／视图物化／分析／格网镶嵌重放时使用新的独立输出路径；它们不是生产续跑接口。
检查数值、缺测、坐标、时间、观测数量和父身份。输出 generation、路径和时间戳可以不同，
不应据此认定科学结果不同。失败、样本不足和无拟合不能解释成零变化。

## 5. Know the analysis boundaries / 明确分析边界

The [support matrix](entry_points.md) is the canonical interface list. Local
LandTrendr remains experimental and is not numerically equivalent to GEE by
assumption. CUSUM requires its separately installed backend and its distribution
scope is limited to the adapter and instructions, without redistributing nrt.
Local CCDC is unavailable; GEE must be explicitly selected
and currently supports single-point segmentation only.

保留分析后端、版本、单位与参数。软件适配测试不代表 SAR 检测精度，也不代表跨平台、
在线 GEE 或大洲规模验收。若 V4 不满足当前任务，继续使用保留的 V3 环境及原产品；
不要让旧软件覆盖V4 生成的新产品或元数据。
