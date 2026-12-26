[← Back to README](../README.md)

## Configuration Reference

Create a production YAML with `s1grits init my_run.yaml`, then edit its region, time range and output directory. Run `s1grits doctor --config my_run.yaml` before `s1grits process_scenes --config my_run.yaml`. The source checkout also includes the full [scenes template](../config/s1grits_scenes.yaml).

### Configuration Templates

| File | Workflow | Description |
|------|----------|-------------|
| `s1grits_scenes.yaml` | Per-scene processing (+ monthly composites) | High-temporal-resolution outputs; enable `processing.monthly` for composites |
| `s1grits_scenes.yaml` → `static_layers` | Raw static companions | Time-invariant reference layers |

### Optional monthly production records

The [provenance example](../config/provenance_monthly.example.yaml) enables records
alongside S1 imagery. Existing configurations keep this option disabled.

```yaml
metadata:
  provenance:
    enabled: true
    dataset_id: ecuador-s1-monthly
    run_id: append-202501-v1
```

`metadata.provenance.enabled` enables exact loader-source binding, generation
records and coordinated tile/global Catalog recovery. `metadata.provenance.dataset_id`
is stable across batches. Keep `metadata.provenance.run_id` unchanged for a retry;
use a new value for new dates, replacement, inputs or processing parameters.
IDs use letters, digits, dot, underscore or hyphen, start with a letter or digit,
and contain at most 128 characters.

The supported route is serial tiles, one explicit orbit direction,
VV/VH, monthly-only ARDC, monthly batches and one blockwise thread. Disable
spatial despeckling, derived features/exports, static post-processing, prefetch,
lazy/windowed reads and spill. Use explicit years/months or a fixed date interval;
`time.full` is rejected before queries. Incompatible-store rebuild is not supported.
Existing Catalogs must validate against the canonical schema. See the
[workflow guide](PROVENANCE_WORKFLOW_ZH.md) for append, replacement and recovery.

### ROI Configuration

Two modes supported — choose one in your YAML:

#### Mode A: WKT Polygon (Auto-Detect Tiles)

System calculates all MGRS tiles intersecting the polygon.

**Coordinates:** EPSG:4326 (WGS84 lat/lon)

**Sources:** [ASF Vertex](https://search.asf.alaska.edu), [geojson.io](https://geojson.io)

```yaml
roi:
  wkt: "POLYGON((113.587 30.0001,114.8881 30.0001,114.8881 30.9441,113.587 30.9441,113.587 30.0001))"
  flight_direction: "ASCENDING"   # ASCENDING | DESCENDING
  polarization: "VV+VH"           # VV+VH | HH+HV
```

#### Mode B: Manual MGRS Tile List (Faster Startup)

Explicit tile list — no geometry processing needed.

```yaml
roi:
  manual_mgrs_tiles:
    - "50RKV"
    - "50RLV"
    - "17MPV"
  flight_direction: "DESCENDING"
  polarization: "VV+VH"
```

**Orbit Direction Note:**

ASCENDING and DESCENDING are processed separately, with products such as `17MPV/scenes_ASCENDING/` and `17MPV/scenes_DESCENDING/` under the same output root. Product labels can also include feature or method suffixes. To produce both directions, run the workflow twice with different `flight_direction` values.

### Time Range Configuration

Two modes supported:

#### Mode A: Specific Years (Recommended)

```yaml
time:
  years: [2024, 2025]    # Single or multiple years
  months: [6, 7, 8]      # Optional; omit for all 12 months
```

Only the listed months are requested. For example, `[1, 3]` selects January
and March, including the full last UTC day of each month. A failed metadata
request exhausts its retries before the tile fails. A completed query with
no matching records for one interval does not block other intervals.

#### Mode B: Full Archive (Auto-Detect Start Date)

```yaml
time:
  full: 2026    # Through 2026 or the last completed month, whichever comes first
```

If the earliest-date probe fails, the workflow searches from 2014 to avoid
skipping early acquisitions.

#### Future-Month Guard

System automatically skips future/incomplete months with WARNING messages:

| Month Type | Condition | Behavior |
|------------|-----------|----------|
| Past month | `(year, month) < (today.year, today.month)` | Processed normally |
| Current month (incomplete) | `year == today.year AND month == today.month` | Skipped + WARNING |
| Future month | `(year, month) > (today.year, today.month)` | Skipped + WARNING |

**Example** (today = 2026-04-14, config `years: [2026], months: [3, 4, 5]`):

```text
WARNING  Skipping 2026-04: month is current (incomplete) or future (today is 2026-04-14)
WARNING  Skipping 2026-05: month is current (incomplete) or future (today is 2026-04-14)
```

In `full` mode, end date auto-clips to last completed month:

```text
WARNING  Clipping end date from 2026-12-31 to 2026-03-31 (last fully completed month; today is 2026-04-14)
```

### Output Configuration

```yaml
output:
  base_dir: "./output"   # Output root (subdirectory structure auto-created)

  # v3 output policies (scenes workflow) — store level vs month level:
  existing_store: "resume"   # "resume": adopt an existing store's locked grid
                             #           and append (incremental, default)
                             # "rebuild-incompatible": rebuild any store whose
                             #           grid/bands are incompatible; compatible
                             #           stores are still resumed, never wiped
  existing_month: "skip"     # "skip": keep an already-written month
                             # "overwrite": delete + recompute that month

  formats:
    cog: true            # Generate COG files (optional)
    preview: true        # Generate preview PNGs (optional)
                         # Note: Zarr is ALWAYS generated (cannot be disabled)

preflight:
  disk:
    mode: "warn"         # warn | fail | off — checked BEFORE downloads start
    min_free_gb: 50
```

> **Deprecated v2 keys** — `output.overwrite` (== `existing_store:
> rebuild-incompatible` when true) and `output.on_time_conflict` (==
> `existing_month`) are still accepted with a deprecation warning; explicit
> v3 keys win. Use the current keys for new production YAML files.

> **Important — Zarr Band Schema is Fixed at Creation**
>
> Each backscatter or feature variable has dimensions `(time, y, x)`. The production writer checks the variable set when opening an existing store:
>
> - Zarr created with `features_ratio: false, features_rvi: false, features_glcm: false` → **2 bands** (VV_dB, VH_dB)
> - Zarr created with `features_ratio: true, features_rvi: true` → **4 bands** (VV_dB, VH_dB, Ratio, RVI)
> - Zarr created with `features_glcm: true` → **12 bands** (4 core + 8 GLCM texture)
>
> `existing_month: "overwrite"` re-processes existing months **within the existing schema** — it does NOT change band count.
>
> **To add GLCM bands to existing 4-band Zarr:**
> You must use a **separate output directory**:
>
> ```yaml
> output:
>   base_dir: "./output_glcm"   # New directory — do not reuse existing output
> processing:
>   features_glcm: true
> ```

### Parallel and Memory Configuration

```yaml
parallel:
  enabled: true
  max_workers: 4         # Concurrent MGRS tiles; "auto" sizes from CPU cores
                         # and RAM / the ~12 GB blockwise per-tile working set.
                         # Manual guide: ≤16GB RAM: 2 | 32GB: 4 | ≥64GB: 6-8

memory:
  max_memory_gb: 'auto'  # RAM assumed by the 'auto' batch estimator ('auto' =
                         # detect via psutil). NOT a hard cap; ignored when
                         # batch_strategy is set explicitly.
  batch_strategy: 'auto' # auto | yearly | quarterly | monthly. An explicit
                         # value is honored as-is, including in parallel mode
                         # (the per-worker RAM budget only tunes 'auto').
  burst_cache_dir: null  # Optional on-disk burst cache shared across tiles/runs
  max_download_workers: 4
  scene_retry_timeout_seconds: 600   # Per-scene retry budget
  batch_max_retries: 2               # Batch-level retry count
  max_failed_ratio: 0.0              # Max allowed failed scene fraction (0 = zero tolerance)
  clear_cache_per_batch: true
  scene_max_retries: 3
```

The scenes workflow also supports per-worker runtime limits. These are applied
in the parent process before the process pool is created, then re-applied by
each worker initializer before task work begins.

```yaml
runtime:
  enabled: true
  gdal_cachemax_mb: 512       # Per-process GDAL cache cap
  gdal_num_threads: 1         # GDAL internal threads per worker
  omp_num_threads: 1          # OpenMP-backed kernels
  openblas_num_threads: 1     # OpenBLAS-backed NumPy/SciPy kernels
  mkl_num_threads: 1          # MKL-backed NumPy/SciPy kernels
  blis_num_threads: 1
  veclib_maximum_threads: 1
  numexpr_num_threads: 1
```

### Processing Configuration

### Static workflow configuration

Run static against the same output root after scenes so every static track can
adopt its dynamic grid:

```yaml
roi:
  track_numbers: [40]             # Optional relative-orbit filter

output:
  formats:
    zarr: true                    # Canonical catalogued static asset

static_layers:
  enabled: true
  run_after_scenes: false          # true: integrated post-stage in scenes YAML
  on_failure: fail                # fail | warn for the integrated post-stage
  grid_reference: required        # required | auto | tile
  reference_product_type: auto    # auto | smonthly | scenes
  reference_product_label: null   # Pin a scenes_* variant if grids differ
  layers:
    local_inc_angle: true
    inc_angle: true
    ls_map: true
    number_of_looks: true
    rtc_anf_beta0: true
    rtc_anf_sigma0: true
  target_resolution: 30.0
  zarr_chunks: {y: 512, x: 512}
  cog_block_size: 256

  # ASF RTC-STATIC query controls
  query_batch_size: 50
  query_max_results: 5000   # Cap per batch, before deduplication
  query_max_retries: 5      # Total static query attempts, including the first
  query_retry_base_delay: 2.0
```

Keep `query_max_results` high enough for all product versions in a batch.
ASF can report a successful search when it reaches this limit.

`grid_reference: required` is recommended for machine learning: a matching
dynamic Zarr must exist for every direction/track, and static adopts its CRS,
affine transform, shape, coordinates, and `grid_id`. Use
`reference_product_type: smonthly` for monthly-only archives. See
[the pixel-exact static/scenes workflow](workflows.md#static-alignment).

In a scenes YAML, set only `static_layers.run_after_scenes: true` to enable the
post-stage. When `layers` is omitted, all six RTC-STATIC layers are downloaded.
Only tracks that produced scenes Zarr stores are queried. `on_failure: fail`
makes the combined command unsuccessful if static output is incomplete;
`warn` preserves successful scenes results and records the static failure.

#### Grid and Storage Options

```yaml
processing:
  target_resolution: 30.0          # Fixed choices: 30 or 10 metres
  resampling_method: auto          # auto | nearest | bilinear
  tile_clip: true                  # Clip outputs to MGRS tile boundary
  
  zarr_chunks:
    y: 512                         # Chunk size in pixels (cloud-optimized)
    x: 512
  
  cog_block_size: 256              # COG internal tile size
```

`auto` uses exact coordinate transformation plus `nearest` at 30 m when mapping is needed; aligned grids use direct copying. At 10 m, continuous arrays use NoData-aware `bilinear`. Backscatter is
interpolated in linear-power space before conversion to dB. The categorical
`ls_map` static layer always uses nearest-neighbour resampling. A 10 m grid has
nine times as many pixels as the same 30 m extent; use a separate output root
when both resolutions must be retained. See
[Target Grid and Resampling v1](target-grid-resampling-v1.md).

#### Monthly Products

Monthly products use the same `workflow: scenes` and `process_scenes` command.
The three production choices are:

| Products | `processing.monthly.enabled` | `processing.monthly.only` |
| --- | --- | --- |
| Scenes | `false` | `false` |
| Scenes and monthly | `true` | `false` |
| Monthly only | `true` | `true` |

```yaml
processing:
  monthly:
    enabled: true
    only: true
    composite_method: median
    trim_fraction: 0.15       # Used only by trimmed_mean
    generate_cog: false
    generate_preview: false
    blockwise_threads: 1
```

Reducers are `median`, `mean`, `min` and `trimmed_mean`; `nanmedian`, `nanmean`
and `nanmin` are accepted aliases. Aggregation uses valid linear-power values
from acquisitions passing quality control, independently for each track.
Use a separate output root when changing the reducer of an existing monthly
product. To derive monthlies from an already saved scenes Cube, use
[`derive_cube --monthly`](cube_derivatives.md).

#### Scenes Workflow Processing Options

`spatial_despeckle` applies only to the per-acquisition scene product.
TV-Bregman and NLM accept linear-power arrays, filter internally in dB,
and return linear power before the output-band conversion. Disabling the
option leaves scenes unfiltered. The `smonthly` writer independently
composites unfiltered acquisition mosaics in linear power; enabling scene
despeckling does not make it composite filtered scenes. Its STAC metadata
reports the selected reducer rather than a
fixed median label. Existing products are not relabelled in place.

```yaml
processing:
  spatial_despeckle: false         # Per-scene spatial TV-Bregman filtering
  
  # Feature toggles (independent)
  features_ratio: true             # Generate Ratio = VH/VV
  features_rvi: false              # Generate RVI = 4*VH/(VV+VH)
  features_glcm: false             # Generate GLCM texture bands
  
  despeckle:
    method: "tv_bregman"
    kwargs:
      reg_param: 5.0

  # Optional: Generate monthly composites from scenes
  monthly:
    enabled: false                 # Set true for monthly output
    only: false                    # Keep scenes output when monthly is enabled
    composite_method: "nanmedian"
    generate_cog: true
    generate_preview: true
```

> Month skip-vs-recompute is controlled by `output.existing_month`, **not** a
> processing-level key — a `processing.on_time_conflict` entry is ignored and
> the workflow warns if it finds one.

**Scenes Workflow Feature Bands:**

Based on `features_*` toggles, output bands vary:

| Configuration | Bands | Total Count |
|---------------|-------|-------------|
| All features disabled | VV_dB, VH_dB | 2 |
| `features_ratio: true` | VV_dB, VH_dB, Ratio | 3 |
| `features_ratio: true, features_rvi: true` | VV_dB, VH_dB, Ratio, RVI | 4 |
| `features_glcm: true`, Ratio and RVI disabled | VV_dB, VH_dB + 8 GLCM | 10 |
| All three feature toggles enabled | VV_dB, VH_dB, Ratio, RVI + 8 GLCM | 12 |

#### Static Workflow Processing Options

Use the [static configuration above](#static-workflow-configuration) in the
scenes YAML. Dynamic and static products share `output.base_dir`; existing
dynamic data can instead be supplemented with `s1grits static ensure`.

### Logging Configuration

```yaml
logging:
  file_level: 'DEBUG'              # DEBUG | INFO | WARNING | ERROR
  console_level: 'WARNING'
  suppress_third_party: true
  log_file: './logs/s1grits_{workflow}_{timestamp}.log'
```

### Complete Configuration Examples

#### Minimal Monthly Config

```yaml
workflow: "scenes"

roi:
  manual_mgrs_tiles: ["50RKV"]
  flight_direction: "ASCENDING"
  polarization: "VV+VH"

time:
  years: [2024]
  months: [1, 2, 3]

output:
  base_dir: "./output"
  formats: {cog: false, preview: false}

processing:
  spatial_despeckle: false
  monthly:
    enabled: true
    only: true
    composite_method: median
    generate_cog: false
    generate_preview: false
```

#### Minimal Scenes Config

```yaml
workflow: "scenes"

roi:
  manual_mgrs_tiles: ["17MQV"]
  flight_direction: "DESCENDING"
  polarization: "VV+VH"

time:
  years: [2026]
  months: [1]

output:
  base_dir: "./output"
  
processing:
  features_ratio: true
  features_rvi: false
  features_glcm: false
  spatial_despeckle: false
  
  monthly:
    enabled: false               # Set true to also generate monthly composites
    only: false
```

#### Add Static to the Scenes Config

```yaml
static_layers:
  run_after_scenes: true
  grid_reference: required
  on_failure: fail
```

Keep the scenes configuration's existing `output.base_dir`. The complete
production order and pairing rules are in the [workflow guide](workflows.md#static-alignment).

---

## Additional Configuration Keys

The recognized-key list is in `src/s1grits/config_schema.py`; `s1grits doctor` flags unknown keys. Some recognized fields are retained for historical/static compatibility and do not control the scenes writer. `tests/test_config_reference_docs.py` checks reference coverage against that list.

### Metadata — layered product registry

Product definitions (STAC collection ids, dimension layouts, guaranteed
bands, variant fields) resolve through three layers; the effective registry
is a pure function of the package version + the workflow config, never of
the current working directory:

1. **Built-in defaults** ship inside the package
   (`s1grits.product_registry.DEFAULT_REGISTRY`) — official workflows need
   no registry file at all.
2. `metadata.product_config` — optional path to an overlay YAML whose
   `products:` entries are **merged per product** over the built-ins: an
   unknown product type is added (must define at least `collection_id`), a
   known one is field-merged (e.g. tweak `variant_fields` of `scenes`
   without restating the rest). A file declaring top-level `replace: true`
   replaces the registry wholesale instead (the legacy semantics).
3. `metadata.products` — the same `products:`-shaped mapping **inline** in
   the workflow YAML, merged last. This is the recommended way for external
   projects to define a custom Data Cube: one self-contained config file,
   no dependency on this repository's config tree.

```yaml
metadata:
  products:
    my_flood_cube:            # new product type
      collection_id: myproj-flood
      derived_from: ["VV_dB"]
    scenes:                   # tweak a built-in product
      variant_fields:
        - processing.spatial_despeckle
        - processing.features_ratio
```

The registry does not auto-load a `config/s1grits_products.yaml` from the working directory. Supply an overlay explicitly when one is needed.

### ROI

- `roi.min_tile_coverage_frac` — minimum fraction of an MGRS tile the ROI must
  cover for the tile to be processed (filters slivers on ROI boundaries).

### Time (legacy forms)

- `time_range` — legacy alias for the `time` section, still accepted.
- `time.full_mode`, `time.years_mode` — legacy verbose forms of
  `time.full` / `time.years`.

### Output (legacy / deprecated)

- `output.disk_warn_gb` — deprecated; use `preflight.disk` (`mode`,
  `min_free_gb`).
- `output.layout_mode` — legacy monthly workflow only.

### Query (CMR/ASF metadata search)

- `query.cmr_timeout_seconds` — per-request CMR timeout.
- `query.max_retries` / `query.retry_backoff_seconds` — metadata-query retry
  policy (exponential backoff).
- `query.max_workers` — parallel metadata queries.
- `query.footprint_lookback_months` — how far back the track-footprint query
  looks when establishing each track's full burst set.
- `query.footprint_cache_ttl_days` — on-disk footprint cache lifetime.

### Memory

- `memory.download_prefetch` — download batch N+1 on a background thread while
  batch N is processed. Holds ONE extra batch resident; the demand-aware
  `auto` batch strategy accounts for this automatically.
- `memory.batch_spill` — spill each batch's decoded burst arrays to
  per-process `.npy` files and use read-only memmaps: byte-identical values,
  and the batch's dominant memory term becomes file-backed/reclaimable
  instead of anonymous RSS. Needs ~one batch of disk in `memory.spill_dir`.
- `memory.spill_dir` — spill location (default `{output.base_dir}/.spill`;
  point it at fast local scratch). Interrupted runs may leave orphan dirs —
  `s1grits doctor` detects them.
- `memory.windowed_burst_reads` — bursts held in the on-disk burst cache are
  window-read straight from the cached GeoTIFF (no full decode, no `.npy`
  copy). Requires `memory.burst_cache_dir`; warns and no-ops otherwise.

### Processing

- `processing.intra_pass_mosaic.method` — `first_valid_pixel` (default),
  opt-in [average](intra_pass_average.md),
  [bursts_center](intra_pass_center.md), or
  [nlooks_weighted](intra_pass_looks.md). The weighted strategy requires a pinned
  local `processing.intra_pass_mosaic.looks_directory`. Each optional strategy has a separate
  output root, processing identity and documented provenance contract.
- `processing.incomplete_acquisition` — policy for acquisitions with a genuine
  interior gap: `skip` (default), `write` (keep with NoData gap), `abort`.
- `processing.interior_hole_max_frac` — interior-NoData fraction of the tile
  above which an acquisition counts as incomplete (default `0.10`, matching
  the scenes template). Set `0.005` explicitly to reproduce the earlier
  implicit threshold. The separate missing-interior-burst check still applies.
- `processing.require_complete_bursts` — back-compat alias for the `abort`
  policy.
- `processing.monthly.only` — produce monthly composites without writing the
  per-scene product.
- `processing.monthly.blockwise_threads` — threads per tile worker for
  blockwise writes (`auto` divides cores across `parallel.max_workers`); the
  scenes writer reuses this knob.

### Historical and Static Compatibility Fields

- `processing.target_crs` — fallback CRS for the static tile-grid route; paired static adopts its dynamic grid, and scenes derives its grid from MGRS.
- `processing.texture_features`, `processing.use_roi_mask` and `processing.trim_fraction` — recognized compatibility fields, not controls for current scenes production. Enable scene GLCM with `processing.features_glcm`; set a monthly trimmed-mean fraction through `processing.monthly.trim_fraction`.

The old `post_processing`, `mosaic_strategy` and `zarr_time_fix` blocks do not belong in a current scenes configuration.
