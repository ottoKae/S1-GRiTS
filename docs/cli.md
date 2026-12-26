[← Back to README](../README.md)

## CLI Reference

Use `s1grits <command> --help` for the parameters supported by your installation. The same commands are available as `python -m s1grits <command>`.

For a local synthetic Cube walkthrough, see the [existing-Cube quickstart (中文)](getting_started_existing_cube_ZH.md). It uses the V4.1.0 CLI without downloads or cloud services.

### Command Overview

| Command | Purpose | Workflow |
|---------|---------|----------|
| `s1grits init [FILE]` | Write a wheel-bundled starter YAML without cloning the repository | Setup |
| `s1grits process_scenes` | Per-acquisition scene outputs (+ optional monthly composites) | Scenes |
| `s1grits static ensure` | Catalog-matched time-invariant static layers | Static |
| `s1grits catalog resync` | Rebuild catalog + STAC from filesystem (no re-processing) | All |
| `s1grits doctor` | Preflight: environment, config, disk, store-grid consistency, resource plan (`--config`, `--network`) | All |
| `s1grits catalog doctor` | Check catalog/STAC/Zarr consistency (`--strict` to fail on warnings) | All |
| `s1grits catalog validate` | Basic Catalog field/date checks; use `catalog doctor` for asset consistency | All |
| `s1grits catalog inspect` | Catalog coverage summary | All |
| `s1grits tile inspect` | Catalog record months and gaps for one tile | All |
| `s1grits mosaic` | Legacy multi-tile monthly mosaic | Monthly |
| `s1grits mosaic_scenes` | Legacy multi-tile per-scene mosaic | Scenes |
| `s1grits mosaic_grid` | [Explicit input selection and target-grid mosaicking](grid_mosaic.md) | Spatial |
| `s1grits catalog register` | [Register an existing product in a collection](workflows.md) | Access |
| `s1grits derive_cube` | [Existing-Cube features, filters and monthly composites](cube_derivatives.md); [temporal interpolation](temporal_interpolation.md) | Analysis |
| `s1grits view create / materialize` | [Local virtual products and explicit saving](cube_views.md) | Analysis |
| `s1grits view multitrack` | [Ordered single-track monthly product combinations](multitrack_monthly.md) | Analysis |
| `s1grits analyze_cusum` | [Optional public CUSUM backend; local experimental adapter](cusum.md) | Analysis |
| `s1grits analyze_segments` | [Local LandTrendr (default backend), or explicit Earth Engine CCDC/LandTrendr, for one Cube pixel](segmentation.md) | Analysis |
| `s1grits analyze_segments_batch` | [Experimental local LandTrendr for a small native-grid point set or window](segmentation.md#small-local-point-sets-and-windows) | Analysis |
| `s1grits grid build/query` | [Build/query stand and geographic-cell indexes](stand-geographic-grid.md) | Spatial |
| `s1grits points extract` / `s1grits regions export` | [Extract existing local Zarr products](spatial-products.md) | Spatial |
| `python -m s1grits.opera_spatial plan/update/repair` | [Read OPERA assets into independent point or region products](opera-spatial.md) | Spatial |

### Help

```bash
s1grits --help
s1grits init --help
s1grits process_scenes --help
s1grits catalog --help
s1grits mosaic --help
```

---

### First-run configuration

Generate a minimal scenes/monthly configuration directly from an installed
wheel. Existing files are not overwritten unless `--force` is explicit.

```bash
s1grits init my_run.yaml
# Edit the region, time range and output directory in my_run.yaml.
s1grits doctor --config my_run.yaml
```

The starter template uses `time.full`; for a short first job, replace that time block with explicit `years` and `months` as shown in the [configuration guide](configuration.md). Paths under the repository's `config/` directory are available in a source checkout.

---

### Processing Workflows

#### Monthly Composites

> The standalone monthly workflow (`s1grits process`) was removed in v3.0.0.
> Monthly composites are now produced by the scenes workflow — enable
> `processing.monthly` in the `process_scenes` config (`smonthly` product). See
> Per-Scene Processing below. Historical `monthly` products stay readable and
> can be mosaicked with `s1grits mosaic`.

---

#### Per-Scene Processing

Generate per-acquisition scene outputs with optional monthly compositing.

```bash
s1grits process_scenes --config config/s1grits_scenes.yaml
```

**What it does:**
1. Query ASF for RTC-S1 bursts
2. Group bursts by acquisition and relative orbit track, keeping directions separate
3. Process each acquisition group independently
4. Write per-track Zarr stores (accumulate time steps)
5. Optionally generate monthly composites from QC-passing acquisitions
6. Write optional COG and preview exports
7. Update Parquet catalogs and product metadata

**Output:** `{base_dir}/{TILE}/scenes_{DIR}_{bands}/zarr/s1grits_scenes_{TILE}_{DIR}_TK{track}.zarr`

Each tile/direction/track/product variant has its own Zarr store. Acquisition timestamps are retained for scenes; `processing.monthly` controls the optional per-track composites. STAC is an explicit export through `catalog resync`, described below.

**Monthly-only mode:**

Set `processing.monthly.enabled: true` and `processing.monthly.only: true` to
run acquisition QC and write only `smonthly_*` products. This skips `scenes_*`
Zarr/COG/preview outputs while keeping the same interior-hole and incomplete
acquisition filtering before monthly compositing.

---

#### Static Layers

Generate time-invariant reference layers.

```bash
s1grits static ensure --output-dir ./output --product-label smonthly_ASCENDING
```

**What it does:**
1. Query ASF for RTC-STATIC products
2. Group by acquisition geometry (same as scenes workflow)
3. Download static layers per burst
4. Mosaic onto the matching dynamic product's grid per acquisition group
5. Write the paired static Zarr store (no time dimension); COG export is optional

**Output:** `{base_dir}/{TILE}/static_{DIR}/zarr/<static-store>.zarr`,
sharing the dynamic data root and Catalog. See [static pairing](workflows.md#static-alignment).

**Static layers:**
- `local_inc_angle` — Local incidence angle
- `inc_angle` — Incidence angle
- `ls_map` — Layover/shadow mask (0=valid, 1=layover, 2=shadow)
- `number_of_looks` — Multi-looking factor
- `rtc_anf_beta0` — RTC area normalization factor (beta0)
- `rtc_anf_sigma0` — RTC area normalization factor (sigma0)

---

### Catalog Management

#### Resync Catalog

Rebuild `catalog.parquet` and STAC Items from the filesystem (no re-processing).

```bash
s1grits catalog resync --output-dir ./output
```

This scans existing production assets and registered product references, rebuilds
root and tile catalogs, and exports STAC. The default STAC format is GeoParquet;
to write individual JSON Items, specify:

```bash
s1grits catalog resync --output-dir ./output --stac-format json
```

Use `catalog doctor` to inspect a collection before rebuilding it. Resync writes
metadata; it does not repair incomplete imagery or resume a pending production
transaction. Resume the original production job first when recovery is required.
`--no-stac` rebuilds the Parquet catalogs and removes existing STAC exports.

---

#### Validate Catalog

Check that the Catalog is readable and contains required fields and usable dates:

```bash
s1grits catalog validate --output-dir ./output
```

The command exits with `0` for valid basic structure and `1` for validation errors.
For consistency between Catalog records, referenced Zarr assets and available
STAC metadata, use:

```bash
s1grits catalog doctor --output-dir ./output
```

These are software consistency checks, not full STAC schema certification or a
check of every image pixel.

---

#### Inspect Global Coverage

Both inspection commands count distinct UTC months in dynamic Catalog record dates. Static records count toward the inventory only. Groups without dated observations show `N/A`. A single record may reference a multi-month Zarr asset. The commands do not open its time axis or check pixel validity.

```bash
s1grits catalog inspect --output-dir ./output
```

**Example output:**

```text
Tile       Direction    Months  Expected  Missing  Complete  Range
50RKV      ASCENDING        24        24        0   100.0%   2024-01 ~ 2025-12
50RKU      ASCENDING        22        24        2    91.7%   2024-01 ~ 2025-12
17MPV      DESCENDING       18        24        6    75.0%   2024-01 ~ 2025-12
```

**Columns:**
- **Tile:** MGRS tile identifier
- **Direction:** ASCENDING or DESCENDING
- **Months:** Distinct record months
- **Expected:** Months from the earliest through the latest dated record
- **Missing:** Months without records in this range
- **Complete:** Completeness percentage
- **Range:** Temporal extent

---

### Single-Tile Inspection

Show Catalog record coverage and missing months for a single MGRS tile.

```bash
# Show all directions for tile
s1grits tile inspect --tile 50RKV --output-dir ./output

# Filter by orbit direction (recommended)
s1grits tile inspect --tile 50RKV --direction ASCENDING --output-dir ./output
s1grits tile inspect --tile 50RKV --direction DESCENDING --output-dir ./output
```

**Example output (with `--direction ASCENDING`):**

```text
Tile: 50RKV
Catalog record dates only. Asset time coverage is unknown without reading the time axis.

ASCENDING
  Records:         22
  Present months:  22
  Expected months: 24
  Date range:      2024-01 ~ 2025-12
  Completeness:    91.7%

  Missing months (2):
    - 2024-03
    - 2025-08
```

Check the asset's time axis before interpreting a missing record month as a gap in observations.

---

### Multi-Tile Mosaicking

#### Monthly Mosaic

Create multi-tile mosaic for a specific month.

```bash
# Default: EPSG:4326, VRT format
s1grits mosaic --month 2024-01 --direction ASCENDING --output-dir ./output

# Specify projection
s1grits mosaic --month 2024-01 --direction ASCENDING --crs EPSG:3857

# Keep native UTM projection (precise measurements)
s1grits mosaic --month 2024-01 --direction ASCENDING --keep-utm

# Output as physical COG file (for distribution)
s1grits mosaic --month 2024-01 --direction ASCENDING --format COG

# Merge both directions (ASCENDING primary, DESCENDING fills gaps)
s1grits mosaic --month 2024-01 --direction ALL

# Filter tiles by MGRS prefix (e.g., 50R zone only)
s1grits mosaic --month 2024-01 --direction ASCENDING --mgrs-prefix 50R

# Specify output directory
s1grits mosaic --month 2024-01 --direction ASCENDING --output ./results/mosaic/
```

**Format and projection options:**

| Parameter | Description |
|-----------|-------------|
| `--format VRT` | Virtual mosaic, no extra disk usage (default) |
| `--format COG` | Physical mosaic GeoTIFF (suitable for distribution) |
| `--crs EPSG:4326` | Reproject to WGS84 (default; wide-area visualization) |
| `--crs EPSG:3857` | Reproject to Web Mercator (web map services) |
| `--keep-utm` | Preserve native UTM projection, skip reprojection |

**Output naming:**
```
VRT: mosaic_2024-01_ASCENDING_EPSG4326.vrt
COG: mosaic_2024-01_ASCENDING_EPSG4326.tif
```

---

#### Scenes Mosaic

Create one mosaic per acquisition minute. Both `--date` and the range endpoints cover whole UTC days. Use `--output-dir` for the input Catalog root and `--output` for the destination directory.

```bash
# Basic usage (all tiles for given date)
s1grits mosaic_scenes --date 2024-01-15 --direction ASCENDING --output-dir ./output

# Date range (all scenes in range)
s1grits mosaic_scenes --output-dir ./output --start 2024-01-01 --end 2024-01-31 --direction ASCENDING

# Output format
s1grits mosaic_scenes --output-dir ./output --date 2024-01-15 --direction ASCENDING --format cog

# Specify output directory
s1grits mosaic_scenes --output-dir ./output --date 2024-01-15 --direction ASCENDING --output ./results/scenes_mosaic/
```

**Output naming:**
```
ASCENDING_20240115T120000.vrt
ASCENDING_20240115T120000.tif
```

The default `vrt` uses scene COGs in their native CRS. Choose `--format cog` to reproject to `--crs` (default `EPSG:4326`). Missing COGs are reported. Groups with no usable inputs are skipped, and the command fails if it writes no groups. For multiple tracks or processing variants in one acquisition minute, select explicit items with [`mosaic_grid`](grid_mosaic.md).

---

### Web interface

Launch the Chinese Web interface after installing the `web` extra:

```bash
s1grits serve ./workspace

# Custom local port
s1grits serve ./workspace --host 127.0.0.1 --port 8080
```

See the [Web guide](webapp.md) for supported workflows and token configuration
when binding a non-local address. The [support matrix](entry_points.md) lists the
CLI/Python tools available outside the Web interface.

---

### Common Command Patterns

#### Process All Tiles for 2024

```bash
# Scenes workflow (+ monthly composites via processing.monthly)
s1grits process_scenes --config config/2024_scenes.yaml
```

#### Process Both ASCENDING and DESCENDING

```bash
# Edit config to set flight_direction: "ASCENDING"
s1grits process_scenes --config config/scenes_ascending.yaml

# Edit config to set flight_direction: "DESCENDING"
s1grits process_scenes --config config/scenes_descending.yaml
```

#### Inspect and Rebuild a Catalog

```bash
s1grits catalog doctor --output-dir ./output
# Rebuild metadata when needed, after production recovery has completed.
s1grits catalog resync --output-dir ./output
s1grits catalog inspect --output-dir ./output
```

#### Create Regional Mosaic

```bash
# Monthly mosaic for all 50R zone tiles
s1grits mosaic --month 2024-06 --direction ASCENDING --mgrs-prefix 50R --format COG --output ./mosaics/

# Merge both orbits
s1grits mosaic --month 2024-06 --direction ALL --mgrs-prefix 50R --format COG --output ./mosaics/
```

#### Check Coverage for Specific Tile

```bash
s1grits tile inspect --tile 17MPV --direction ASCENDING --output-dir ./output
s1grits tile inspect --tile 17MPV --direction DESCENDING --output-dir ./output
```

---
