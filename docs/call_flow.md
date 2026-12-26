# Runtime call paths / 功能调用关系

This map describes the V4 implementation. Commands, defaults and support limits
remain in [entry points](entry_points.md); this page identifies the code owners.
Analysis tools use CLI/Python. The Chinese Web uses the production handlers
through its local job queue; see the [Web guide](webapp.md) for available routes.

```mermaid
flowchart TD
    U["CLI / python -m s1grits"] --> C["cli.main → cmd_*"]
    W["Retained Web production routes"] --> P["Existing production plan"]
    P --> J["JobManager → saved argument list"]
    J --> C
    C --> S["workflow_scenes → scenes.pipeline"]
    S --> O["scene/monthly writers + provenance/catalog"]
    C --> A["analysis functions / catalog registration"]
    A --> R["CubeResolver: item → asset path/group or view"]
    R --> D["Existing products"]
    A --> N["Explicit new product / view / analysis receipt"]
```

Web uses argument lists with `shell=False`, not generated shell programs.
Read-only catalog queries go directly to `webapp.catalog_api.Workspace`;
existing production tasks use the queue and CLI handlers. This does not expose
all new CLI handlers through Web. Python callers can invoke the analysis functions directly.

| Operation / 操作 | Entry → implementation / 入口与实现 | Result / 输出 |
| --- | --- | --- |
| Setup | `cmd_init` → `templates.DEFAULT_SCENES_CONFIG`, `cmd_doctor` → `doctor.run_doctor` | YAML template or environment report |
| New/resumed scenes and monthly production | `cmd_process_scenes` → `workflow_scenes.run_scenes_workflow` → `scenes.pipeline` → scene/monthly writers | Stores and configured provenance. Exhausted downloads fail the tile and reach `run_summary.json` and the CLI exit status |
| Static layers | `cmd_static_ensure` → `workflow_static.ensure_static_from_catalog` or the scene post-stage → `process_static_for_tile` | Static COG/Zarr layers aligned with the dynamic grid |
| Catalog updates | Scene, static and monthly writers → `canonical_catalog_schema.deduplicate_catalog` | Per-tile and root Parquet records keyed by geometry, asset, group and time |
| Coverage | `cmd_catalog_inspect` and `cmd_tile_inspect` → `analysis.reporting.generate_coverage_report` | Dynamic record dates, gaps and inventory. No Zarr scan |
| Catalog checks and rebuild | `cmd_catalog_validate`, `cmd_catalog_doctor`, `cmd_catalog_resync` → `catalog_validator` / `analysis.catalog` | Validation reports or explicit catalog and STAC updates |
| Spatial access | `stand_grid.register_cli` and `spatial.register_cli` | Spatial index, point extracts and region exports |
| Filters, features, monthly derivatives and interpolation | `cmd_derive_cube` → `analysis.derive.derive_cube` → `cube_ops` / `interpolation` | New product plus derivation receipt; parent read-only |
| Selection/feature views | `cmd_view` → `views.define_view` + `register_view` | Definition and registered reference, no imagery copy |
| Multi-track monthly view | `cmd_view` → `multitrack.define_multitrack_view` → `views.register_view` | Ordered parent references and explicit combination method |
| Materialization | `cmd_view` → `views.materialize_view` | Explicit new physical product; shared block writers |
| Product registration | `cmd_catalog_register` → `catalog_registration.register_product` | Catalog/registration records pointing to existing assets |
| CUSUM | `cmd_analyze_cusum` → `analysis.cusum.analyze_cusum` → separately installed nrt | Independent analysis maps and receipt; no Web endpoint |
| LandTrendr / explicit GEE point segmentation | `cmd_analyze_segments` → `analysis.segmentation.analyze_segments` | Point analysis files; explicit backend |
| Local LandTrendr point set/window | `cmd_analyze_segments_batch` → `segmentation_batch.analyze_segments_batch` | Per-point status and batch receipt |
| Inter-tile mosaic | `cmd_mosaic_grid` → `analysis.mosaic` | VRT/COG and receipt from explicitly selected inputs |
| Monthly or per-pass COGs | `cmd_mosaic` → `analysis.mosaic.create_mosaic_vrt`, `cmd_mosaic_scenes` → `scene_mosaic_groups` → `write_scene_mosaic` | Monthly or acquisition-minute VRT/COG outputs |
| Maintenance and service | `cmd_cache_prune` → `burst_cache.prune`, `cmd_serve` → `webapp.server.serve` | Cache preview or eviction, local Web workspace |

From the Git checkout, run `python scripts/validate_static_batch.py ROOT`
to check monthly/static pairs, or `python scripts/audit_static_quality_ml.py ROOT --group GEOMETRY_ID`
to sample a geometry group. Both use `CubeResolver` and print JSON. A batch
with no applicable monthly records fails validation. 独立脚本只读取现有产品，
缺记录时请先查明原因，再决定是否补建。

三个镶嵌操作分属不同层：同次获取的 burst 策略在生产 `scenes` 路径；多轨月度组合
在 `analysis.multitrack`；邻格 VRT／COG 在 `analysis.mosaic`。它们不互相替代。
新增策略只通过相应参数显式启用，不绕过现有生产分组或写入流程。

`CubeResolver` 负责确定实例、资产与 group。读取虚拟实例时按需导入
`analysis.views.open_view`；view 再读取其父资产。这个按需读取关系不应误解为
重新运行生产。派生和物化复用现有 block writer／回滚辅助函数，
因此修改 writer 时应一起运行对应派生、视图与生产测试。

Regression tests live in `tests/`; runtime modules do not import tests, tools
or benchmarks. See [test/artifact placement](../tests/README.md). The practical
cross-entry checks are `test_onboarding`, `test_skill_replay`,
`test_multitrack_views`, `test_resolver_selection` and
`test_workflow_scenes_monthly_only`.
