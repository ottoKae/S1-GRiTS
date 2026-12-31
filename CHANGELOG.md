# Changelog

Notable changes to S1-GRiTS. Format follows [Keep a Changelog](https://keepachangelog.com/);
versions follow the tags on this repository. Entries before this file was
introduced are summarised from the merged pull requests; see `git log` for
the full history.

## Unreleased

- Apply the [GRiTS Noncommercial Software License 1.0](LICENSE) to project-owned
  code starting with `4.1.1`. Commercial use and paid delivery are
  prohibited. Prior grants and third-party terms remain in force.

## 4.1.0 — 2026-12-27

This update improves recovery after interrupted production and preserves
track identity during incremental writes. Start with the [task index](docs/entry_points.md#tasks)
or the [4.0.0 upgrade notes](docs/migration_v4.md).

### Production and recovery
- The default interior NoData threshold now matches the scenes template
  (`0.10`). Set `processing.interior_hole_max_frac: 0.005` to retain the
  previous implicit threshold. Existing explicit settings still apply.
- Scene QC and monthly products use the loaded source rows. Bursts acquired
  in the same second count once each, and a scene's later bursts contribute
  to its monthly composite when writing both products. A skipped month
  keeps its original burst count after an incomplete download. Resuming a FIRST
  scene with a different recorded source list stops before relabeling existing pixels.
- Newly created Zarr stores and catalog records use the same grid ID.
  Existing stores retain their IDs. Static builds, Catalog validation and
  read-only scene inventories recognize legacy IDs only when they match
  the same grid.
- Scene queries retry incomplete ASF responses. A failed date range now fails
  the tile before downloads begin. A failed empty provenance plan is queried
  again on restart. Separate month selections exclude intervening months and
  date-only limits include the last UTC day.
- A download batch that exhausts its retries now fails the tile and returns
  a nonzero CLI status. Earlier completed batches remain available on retry.
  An up-to-date tile with no new observations can still succeed.
- Tile and global Catalog updates preserve distinct tracks in the same orbit
  direction, product variants and Zarr groups. Repeating a write replaces the
  matching record without dropping its neighbours. An unreadable input
  Catalog blocks replacement of the affected index.
- Static processing checks individual layers against the reference grid.
  A completed COG or Zarr layer can supply a missing companion. New writes
  record completion so an interrupted layer can be retried. An incomplete
  ASF query or a network error on one burst prevents publishing the affected
  static group. Resampling and processing signatures follow each track's
  actual reference grid.
- Automatic worker limits now reach the scene workers and static processing.
  Scene downloads use the active dual-polarization quality checks throughout.
- Cache pruning targets recognized burst entries and partial files. Dry runs
  report estimates. Failed deletions no longer count as freed space.
- Blockwise monthly writes align only the required sources for each track
  and month. Monthly-only builds without provenance tracking reuse the
  VV alignment from acquisition QC. Windowed reads verify a cached GeoTIFF
  once, streaming its checksum.

### Inspection, mosaics and maintenance
- The local monthly derivation tutorial works with the base installation.
  Virtual views still require the optional Dask dependency.
- Catalog and tile inspection use the dates of dynamic Catalog records.
  Static entries remain in the inventory. Inspect the Zarr time axis for
  dates inside a multi-date store.
- The two static audit scripts use the same product and group selection as
  the Cube reader. Batch validation returns nonzero if no monthly record
  can be checked.
- `mosaic_scenes` includes both UTC date boundaries, resolves legacy and
  current COG locations, rejects ambiguous selections and reports skipped
  groups. Producing no mosaic returns a nonzero status.
- The bilingual command index groups the existing interfaces by task and
  identifies their implementation, dependencies and write effects.

Existing YAML files and data layouts remain supported. Check the interior
NoData threshold above before extending an existing series.
Upgrading does not repair old Catalogs or rewrite stored observations.

## 4.0.0 — 2026-11-30

See the [migration guide](docs/migration_v4.md) and
[supported interfaces](docs/entry_points.md).

### Data Cube tools and access
- Keep the existing production framework and default first-valid-pixel
  mosaicking. Add explicit intra-pass average, burst-center and looks-weighted
  choices, with method-specific parameters and provenance.
- Derive independent filtered, Ratio/RVI/GLCM and mean/median monthly products
  from existing Cubes. Add explicit linear temporal interpolation with observed
  masks and a maximum gap; analysis does not require rebuilding the parent.
- Select product instances and Zarr groups explicitly. Register existing assets,
  read virtual selection/feature views and explicitly materialize new outputs.
  Ordered multi-track monthly first-valid/mean combination and inter-tile
  VRT/COG mosaics remain distinct operations with distinct input contracts.
- Add local experimental LandTrendr point, point-set and small-window adapters.
  Ship the experimental CUSUM adapter and instructions, with nrt separately
  installed by the user; exclude backend bundles and Web/SaaS delivery.
  GEE CCDC/LandTrendr is explicit and point-only;
  local CCDC is not implemented. No automatic cloud fallback is introduced.
- Document CLI, Python, production YAML and the two generic Agent workflows through one
  [entry/support matrix](docs/entry_points.md). Skills are separate from the wheel.
  Generated Cube/analysis skill exports accompany the repository and source
  distribution, with package-version and source-hash records; their editable
  canonical source remains unique.

### Data integrity and delivery
- Resolve external asset paths before reading from a new, not-yet-created
  collection directory, so relative registration works on Linux and macOS as
  well as Windows without creating output directories during validation.
- Reject incompatible grid identity during resume and preserve monthly method
  identity before replacement or provenance writes.
- Retain the existing Chinese Web interface. Defer the bilingual console,
  optional-tool forms and Web log fixes to `feature/web-console-v4` for a later release.
- Keep manuscript files, research data and private operational artifacts out
  of Python distributions. Existing products are not migrated by installation.

### Fixed
- Nearest-neighbour reprojection now uses exact coordinate transformations
  (`tolerance=0`) in burst prealignment, scene/monthly blocks, full-frame
  mosaics and band alignment. Cross-UTM nearest-pixel selection no longer
  depends on the approximation used for a particular warp window.
- The 30 m `auto` route remains nearest-neighbour in linear power; aligned
  inputs retain direct-copy handling. The 10 m `auto` bilinear route and
  preview averaging retain their existing interpolation/approximation settings.
- Require Rasterio 1.4.4 or newer, which supports the transformation-tolerance
  argument. Existing products are not rewritten; affected cross-grid outputs
  must be regenerated to adopt the new mapping.

### Candidate 3.0.1rc1 — 2026-10-28
- Add opt-in monthly processing receipts: exact source membership, numeric
  operations, append/replace generations and coordinated Catalog recovery.
- Add read-only historical metadata export/attachment and generation-scoped
  release v2. Tables/data-revision stay v1; use GRiTS-Resolver 0.3.1rc1 for v2.
- Fix finite source-nodata handling and per-polarization observation counts
  in the monthly writer; historical imagery is never rewritten by upgrading.
- Tracking remains off by default. Large incremental batches still incur
  repeated metadata checks and evidence copies; this candidate is for bounded
  trials, not a claim of full-year performance acceptance.

### Added
- `s1grits init [FILE]` writes the package-owned starter scenes/monthly YAML,
  so PyPI users no longer need a repository checkout to begin.
- `tools/release_check.py` provides offline candidate and strict-tag release
  gates for version, package assets, canonical frontend and Git state.

### Changed
- The single canonical frontend now switches between Chinese and English on
  the same page. Retired Streamlit/English prototypes remain absent from
  source and wheels.
- Quick starts install `s1grits[web]` when they instruct users to run
  `s1grits serve`, and document the complete wheel-first setup path.

## [3.0.0] - 2026-08-11

The **development → stable** release retires deprecated paths, completes the
catalog-backed dynamic/static data-cube contract, and standardizes lossless
Zarr compression now that the bounded-memory scenes pipeline is validated in
production.

### Added
- Scenes YAML can set `static_layers.run_after_scenes: true` to create the six
  matching raw RTC-STATIC layers as a lock-safe post-stage.
- `s1grits static ensure` fills missing static products for an existing cube;
  reruns skip complete geometry groups.
- A Chinese README (`README.zh-CN.md`) mirrors the English project overview.

### Changed
- All newly created scenes, smonthly, static, and materialized training-cube
  Zarr v3 arrays use lossless Zstandard level-7 compression without shuffle.
  Existing stores retain their original codec and remain append-compatible.
- Static and dynamic products now share one base directory, root catalog, exact
  pixel grid, and track-level `geometry_group_id`, including multi-track tokens
  such as `TK18-19`.
- Static production is restricted to the scenes YAML post-stage and the
  catalog-backed `static ensure` command. The error-prone standalone static
  YAML workflow has been removed.
- Resolver access preserves static arrays as 2-D data and broadcasts them only
  for requested model windows.

### Fixed
- Catalog resync and static discovery preserve exact grid identity per tile,
  direction, and track.
- Resolver stacking and training-cube materialization reject ambiguous tracks
  and non-integer pixel-grid offsets instead of silently pairing or resampling.

### Added
- **Analysis-ready training cubes** — `CubeResolver.materialize_training_cube`
  writes a single Zarr store combining a dynamic `(time, y, x)` product with its
  **geometry-correct** static layers (matched on `geometry_group_id`, so the
  incidence-angle/LIA field belongs to the same acquisition geometry as the
  backscatter) under a `static/` subgroup of `(y, x)` arrays — stored once,
  never tiled over time, co-registered onto the dynamic grid by an exact
  reindex. `open_training_cube` reads it back as one merged Dataset (static
  broadcasts over time on use). Purpose-built for DL training / pixel sampling
  with geometry channels, without duplicating static per timestep or per
  variant; the canonical archive stays the independent scenes/static stores.
- **Catalog linkage for static auxiliary layers** — static now shares a
  **track-level** `geometry_group_id` with its scenes/smonthly cube (the
  per-scene burst count `_N{nn}` stays in `item_id`/`n_bursts` as provenance),
  so `static ⋈ scenes ON (tile_id, geometry_group_id)` is a direct join; STAC
  items expose `s1grits:geometry_group_id` and mark static
  `s1grits:role="auxiliary"`. `catalog resync` also emits STAC `related`
  cross-links between the products of a geometry group (one per product_type),
  so static auxiliary geometry is navigable from the scenes/smonthly cube and
  back.

### Fixed
- **Static products are now discoverable by `catalog resync`.** The static
  workflow always writes its per-track Zarr store (previously gated behind
  `output.formats.zarr`, off by default), so `resync_catalog_from_filesystem` —
  which discovers products by scanning Zarr stores — indexes static layers into
  the catalog/STAC alongside scenes/smonthly instead of dropping COG-only runs.
  Locked by a grid-alignment invariant test (static's MGRS-tile grid is the
  pixel-aligned sub-window of the scenes burst-union grid) and a resync
  discovery test. First step of static↔scenes production compatibility.
- **Static layers now pair with the S1 time series through the resolver.**
  `CubeResolver.get_aligned_products` no longer drops static as a minority
  `grid_id` (static sits on the tile grid, a co-registered sub-window of the
  larger dynamic grid); `open_stack` windows the static grid onto the dynamic
  grid by an exact nearest-within-half-a-pixel reindex before merging, so
  `open_stack(tile, ["scenes", "static"])` returns one pixel-registered
  `(time, y, x)` Dataset (static finite inside the tile, NaN in the beyond-tile
  margin). Also makes `CubeResolver.open` resolve tile-relative asset paths from
  the global catalog. Locked by end-to-end pairing tests.

### Removed
- **Legacy monthly-composite workflow** (`s1grits process` /
  `process_monthly`, `run_multi_mgrs_monthly_workflow`,
  `process_single_mgrs_tile`) and the dead `cli_legacy.py`. Superseded by the
  bounded-memory scenes pipeline (`s1grits process_scenes`, with
  `processing.monthly` for composites). Historical `monthly` products remain
  readable — the `monthly` product type and its writers/STAC handling are
  retained. Config keys read only by this workflow (`processing.group_mode`,
  `processing.min_valid_lin`, `processing.eps_lin`) are gone.
- **Streamlit GUI** (`src/gui/`, the `s1grits-gui` entry point, the `gui`
  install extra) — superseded by the v2.3 web interface (`s1grits serve`,
  see `docs/webapp.md`). Deprecated since v2.3.3 (#21).
- **Full-frame scenes writer opt-out** (`processing.scenes_blockwise: false`).
  The bounded-memory blockwise writer, default and byte-validated in
  production since v2.3.3, is now the only per-acquisition scenes path; the
  `processing.scenes_blockwise` config key is gone.
- **CWD auto-load of `config/s1grits_products.yaml`** — the product registry
  no longer probes the current working directory. The effective registry is a
  pure function of the package version plus the workflow config; use
  `metadata.product_config` (file overlay) or `metadata.products` (inline)
  to customise it. Built-in defaults ship in the package.

### Added
- **Positive-Unlabeled learning** (`s1grits.analysis.pu_learning`, `ml`
  extra): Elkan-Noto PU classifier (`PUClassifier`, calibrated + weighted
  methods, label-frequency and class-prior estimation) with Data Cube
  helpers `pu_training_set` / `predict_proba_map` that turn a
  `(time, band, y, x)` cube plus a 2-D positive mask into per-pixel
  temporal-feature training data and calibrated probability maps.
- **Layered product registry** — the Data Cube design layer is decoupled
  from the repository: built-in defaults ship inside the package
  (`s1grits.product_registry.DEFAULT_REGISTRY`), `metadata.product_config`
  overlays a registry file with per-product merge semantics (top-level
  `replace: true` keeps the legacy wholesale replacement), and the new
  inline `metadata.products` block lets a workflow YAML define a fully
  custom Data Cube self-contained, with no dependency on
  `config/s1grits_products.yaml`.
- `s1grits cache prune --max-gb N` — LRU size cap for the burst cache
  (evicts least-recently-used entries as `.bin`+`.sha256` pairs; also removes
  stale `.part` temp files). Safe to run alongside active workers (#25).
- `doctor` now reports **orphaned spill directories** (PID-liveness checked)
  with the exact `rm -rf` remediation, and the **burst-cache size** with the
  prune command attached (#25).
- Per-tile **peak-RSS watermark**: sampled at batch boundaries, logged at
  tile completion and returned as `peak_rss_mb` in the tile result — an
  auditable record of the bounded-memory model in production (#25).

### Changed
- `workflow_scenes.py` split into the `s1grits.scenes` package (ten
  single-responsibility modules: `blocks`, `mosaic`, `cog`, `stac_items`,
  `store`, `qc`, `scene_writer`, `smonthly_writer`, `pipeline`, `support`);
  `workflow_scenes` remains a full backward-compatible facade (7,152 → 499
  lines) (#22, #23, #24).
- GUI consolidation groundwork ahead of removal: the duplicated GUI tree was
  merged to `src/gui` — fixing a bug where the packaged copy emitted the
  obsolete `post_processing` config key so the despeckle toggle was silently
  ignored (#21). (`src/gui` itself is removed in this release; see Removed.)
- CI hardened: required lint job (ruff + mypy), coverage reporting,
  macOS/Windows promoted to required checks, deduplicated triggers (#20).

### Fixed
- **COG export "dirty block" failure** on large multi-band products
  (`GDALRasterBand::IRasterIO` on e.g. 6608×5620×12): the writers now write
  all bands of each tile-row strip in one call, so no compressed tile is
  revisited after being flushed; plus a disk-space preflight warning and an
  actionable error with free-space context (#19).

## [2.3.3] - 2026-07

### Added
- **Bounded-memory scenes pipeline** — peak memory now scales with block
  size, halo, dtype, and worker count instead of scene dimensions:
  - Phase 1: footprint-window despeckle (`processing.despeckle.window`) (#15)
  - Phase 2: blockwise scenes writer — per-block mosaic/dB/Ratio/RVI/clip,
    halo GLCM, streamed COG (`processing.scenes_blockwise`, default on) (#17)
  - Phase 3: spill-to-memmap batch sources (`memory.batch_spill`) (#16)
  - Phase 3.2: windowed burst reads straight from the on-disk burst cache
    (`memory.windowed_burst_reads`, requires `memory.burst_cache_dir`) (#18)
  All byte-identical to the legacy paths (locked by parity tests).
- `n_obs` uint8 valid-observation-count band in smonthly stores (Zarr-only).
- v2.3 web interface: `s1grits serve` (FastAPI + zero-build SPA), job
  manager, catalog/timeseries APIs (see `docs/webapp.md`).
- Download performance: persistent download pool, one-batch download
  prefetch (`memory.download_prefetch`), demand-aware `auto` batch strategy.
- GLCM entropy zero-pair skipping (bit-identical, large speedup on sparse
  quantised imagery); despeckle pipelining (`processing.despeckle.pipeline`).

### Fixed
- Store-identity fragmentation: Zarr/COG/preview names key on the track only
  (`_TK{token}`); the time-varying `n_bursts` no longer splits one track's
  time series across stores.
- Despeckle value fidelity: no upper linear clip (bright scatterers above
  0 dB preserved) and nearest-valid NaN padding (the constant −23 dB padding
  darkened mosaic edges).
- Master grid: fresh grids grow to at least the MGRS tile bounds
  (era-independence guard), preventing later-era in-tile data from being
  cropped by an early sparse batch's footprint union.

## [2.3.2] and earlier

See the release tags and `git log` — this file starts at the 2.3.3 cycle.
