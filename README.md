<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/logo-dark.png">
    <img src="assets/logo/logo.png" width="189" height="189" alt="S1-GRiTS logo">
  </picture>
</p>
<p align="center">
  <strong>Build a local Sentinel-1 radar data cube.</strong><br>
  <em>Follow one place over time on the same track.</em>
</p>
<p align="center"><strong>English</strong> | <a href="README.zh-CN.md">简体中文</a></p>
<p align="center">
  <a href="docs/installation.md"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&amp;logoColor=white" alt="Python 3.12"></a>
  <a href="#quick-local-example"><img src="https://img.shields.io/badge/CLI-s1grits-FE7402" alt="s1grits CLI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GRiTS%20NC%201.0-226476" alt="GRiTS Noncommercial Software License 1.0"></a>
</p>
<p align="center">
  <a href="#build-a-cube-from-asf-data"><img src="https://img.shields.io/badge/OPERA-RTC--S1-042566" alt="OPERA RTC-S1"></a>
  <a href="docs/outputs.md"><img src="https://img.shields.io/badge/Zarr-v3-117971" alt="Zarr v3"></a>
  <a href="#read-an-existing-cube"><img src="https://img.shields.io/badge/Parquet-6B51A3" alt="Parquet"></a>
</p>
<p align="center"><a href="#radar-time-series-at-hong-kong-international-airport">Hong Kong</a> · <a href="#quick-local-example">Quick start</a> · <a href="#read-an-existing-cube">Read</a> · <a href="#build-a-cube-from-asf-data">Build</a> · <a href="#documentation">Docs</a></p>

---

🛰️ **[S1-GRiTS](https://github.com/ottoKae/S1-GRiTS)** is part of [GRiTS Data Cubes](https://github.com/ottoKae/GRiTS_Data_Cubes_Agent). Download public Sentinel-1 OPERA RTC bursts from ASF without signing in.

🌍 Group observations by MGRS tile and track. Keep source IDs and imaging geometry.<br>
📦 Append acquisitions or monthly composites to Zarr v3 and find them in a Parquet catalog.<br>
📈 Read VV, VH and observation counts for the same pixels over time.<br>
🤖 Run the offline example in a terminal or with a [coding agent](#use-a-coding-agent).

![S1-GRiTS workflow](assets/workflow.png)

*Figure 1. S1-GRiTS workflow* · [Paper and code](#reproduce-the-paper)

Changes in Sentinel-1 time series reflect surface dynamics, acquisition conditions, and how observations are organized. Backscatter offsets between tracks can recur across years. Even within a single track, how overlapping bursts are selected or combined can alter the time series at a given pixel. Retaining acquisition identifiers and the original observations allows users to identify, quantify, and trace these effects and to reconstruct time series for their research questions.

## Radar time series at Hong Kong International Airport

How did radar backscatter change in a **400 × 400 m** square north of the airport? This example spans **April 2016 to June 2026**. Across the three highlighted months, median VV backscatter rose from **−18.10 dB** in March 2018 to **−12.07 dB** in February 2021, then fell to **−16.51 dB** in January 2026.

<p align="center">
  <a href="assets/hong-kong-s1.png">
    <picture>
      <source media="(max-width: 600px)" srcset="assets/hong-kong-s1-mobile.png">
      <img src="assets/hong-kong-s1.png" alt="Three monthly VV maps north of Hong Kong International Airport. The VV and VH curves for the white square span April 2016 to June 2026, with 120 usable months and three gaps.">
    </picture>
  </a>
</p>

The three 30 m VV maps share one colour scale. A, B and C mark their months on both curves. Ascending track 11 yielded **120 usable months out of 123** in this window. Grey bands mark the three gaps. No values were interpolated.

[Read this window](#read-a-fixed-window-over-time) · [Same area in Sentinel-2](https://github.com/ottoKae/S2-GRiTS#surface-change-at-hong-kong-international-airport)

Compare surface patterns by month. Sentinel-1 combines radar observations across the month, while Sentinel-2 shows one optical overpass. The curves measure different physical quantities.

<details>
<summary>Sample area, track selection and coverage</summary>

- **Data**　This example uses a separate Greater Bay Area archive covering tile `49QGE` on ascending track 11 at 30 m. The selected item is `49QGE_ASCENDING_TK11_smonthly`, variant `smonthly_raw_nanmedian`, signature `p260959a7f51`. S1-GRiTS 3.0.0 wrote this archive. We read it with `CubeResolver` in 4.1.0. Only static figures are included. Exact replay requires the original scene selection and processing records.
- **Location**　The white square spans eastings 800160–800560 m and northings 2472120–2472520 m in EPSG:32649. It contains the centres of 13 × 13 radar pixels. Zero-based `(row, column, height, width)` windows are `(1636, 6217, 13, 13)` for the sample and `(1563, 6048, 210, 354)` for the maps. Grid north is up. The −24 to +3 dB display limits apply only to the VV maps.
- **Grid check**　The historical catalog and Zarr store have different `grid_id` values. The CRS, affine transform, dimensions and all pixel centre coordinates agree. The S1 map frame sits 10 m east of the S2 frame. Both grids were sampled independently inside identical ground boundaries.
- **Statistic**　VV is co-polarized and VH is cross-polarized γ⁰ backscatter. Each month, keep pixels with finite `VV_dB` and `VH_dB` and `n_obs > 0`. Compute the spatial median in dB for each band separately. Every usable month has 169 paired pixels. The pixel counts in `n_obs` do not give the total number of overpasses across the area.
- **Gaps**　Of 123 calendar months from 2016-04 through 2026-06, 2024-07 and 2025-06 have no local time entry. The archive includes 2025-02 but has no valid pixels in this sample that month. This series alone cannot establish the cause or exact timing of surface changes.

OPERA RTC-S1 via ASF. Contains modified Copernicus Sentinel data 2016–2026.

</details>

## Quick local example

After installation, try the workflow offline with four synthetic dates on a 4 × 5 grid. The example tests monthly means and empty months. The Hong Kong figure uses a separate archive of monthly composites.

### 1. Install

Use **Python 3.12** at the root of the `4.1.1` source checkout. See [installation](docs/installation.md) for Windows, Linux and macOS.

```sh
python -m pip install -e .
python -m s1grits --version
```

### 2. Generate four synthetic observations

Use a new `demo-run` directory for each run. On Windows, keep the checkout and output paths short so Zarr can write temporary files. If you change `demo-run`, update the commands and Python snippets together.

```sh
python tools/create_demo_cube.py --output demo-run/input
```

### 3. Derive monthly means and dual-polarization indices

```sh
python -m s1grits derive_cube --catalog-root demo-run/input --item-id demo-scenes --output demo-run/monthly-mean --start 2026-01-01 --end 2026-03-31T23:59:59Z --features ratio rvi --filter none --monthly mean
```

### 4. Check one pixel over time

The new `demo-run/monthly-mean/` directory should contain one product. It includes Zarr arrays, Parquet catalogs and a `derivation.json` file recording the parent and processing settings.

```python
from s1grits.resolver import CubeResolver

result = CubeResolver("demo-run/monthly-mean")
row, = result.catalog.to_dict("records")
with result.open(row) as ds:
    pixel = ds[["VV_dB", "Ratio", "RVI", "n_obs"]].isel(y=2, x=2)
    print(pixel.to_dataframe().to_string())
```

| Month | VV_dB | Ratio | RVI | n_obs |
| --- | ---: | ---: | ---: | ---: |
| 2026-01 | 6.0206 | 0.25 | 0.8 | 3 |
| 2026-02 | NaN | NaN | NaN | 0 |
| 2026-03 | 6.0206 | 0.25 | 0.8 | 1 |

January has three valid observations and March has one, yet both have the same mean VV power. February has no input, so the values stay `NaN` and `n_obs = 0`. Check observation counts alongside the curve.

The workflow averages paired valid VV and VH observations in linear power. It uses those means for `Ratio = VH / VV` and `RVI = 4 × VH / (VV + VH)`, and reports VV and VH in dB. See [examples](docs/examples.md) and the [full tutorial in Chinese](docs/getting_started_existing_cube_ZH.md).

## Read an existing cube

Choose one complete product by type, direction, relative track, grid and processing signature. Read its observation dates from `ds.time`.

<details>
<summary>Find individual acquisitions by product ID</summary>

This reads the four synthetic dates. Substitute your own catalog root and item ID for `demo-run/input` and `demo-scenes`.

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

### Read a fixed window over time

Read the top-left 3 × 3 pixels of the monthly product from the [offline example](#quick-local-example). For each month, take the spatial median of each polarization over pixels with observations in both bands.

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

The three months have **8, 0 and 8** valid pixels. February has an entry with zero valid pixels and two `NaN` medians. For a month absent from the archive, reindexing leaves even the pixel count as `NaN`.

<details>
<summary>Apply the same function to the airport window</summary>

This requires the historical monthly archive described above. Replace `path/to/cube` with its root and reuse the imports and function above. These row and column ranges apply only to the verified 30 m grid.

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

Each marked month has 169 valid pixels. For another cube, check the track, grid, processing signature and unique monthly labels, then locate the window from its ground coordinates.

</details>

Continue with [features and filtering](docs/cube_derivatives.md), [virtual views](docs/cube_views.md), [interpolation](docs/temporal_interpolation.md) or [time-series analysis](docs/segmentation.md).

## Build a cube from ASF data

The default OPERA RTC-S1 workflow discovers scenes through NASA CMR and downloads public files from ASF without an Earthdata account. Start by creating a local configuration.

```sh
python -m s1grits init my_run.yaml
```

Use tile `17MPU`, ascending passes and January 2026. **Replace the entire `roi`, `time` and `output` sections** in `my_run.yaml`, removing the default `full` entry under `time`. Keep the other settings. One direction may include multiple tracks.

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

The template writes monthly composites. Set `processing.monthly.only: false` to retain individual acquisitions as well. Check the configuration first.

```sh
python -m s1grits doctor --config my_run.yaml
```

**The following command downloads real imagery.** Allow space for the cache and products even for one month. Check the exit code, job summary and output catalog under `my-cube/`.

```sh
python -m s1grits process_scenes --config my_run.yaml
```

With compatible settings, `existing_store: resume` reuses the stored grid and `existing_month: skip` preserves written months. Check [configuration](docs/configuration.md) and [outputs](docs/outputs.md) before changing bands or processing methods. The [local web interface](docs/webapp.md) also supports configuration and catalog browsing.

## Use a coding agent

After installation, open the source checkout in a terminal-enabled agent and try the following request.

> Read `agents/skills/s1grits-analysis/SKILL.md`. Run the four-date synthetic example offline in a fresh `agent-demo` directory. Derive monthly means, Ratio and RVI. Show the commands, output paths, values and counts for each month. Do not download satellite data.

Use [s1grits-cube](agents/skills/s1grits-cube/SKILL.md) with a region, date range, direction and output directory to create or resume a cube. Use [s1grits-analysis](agents/skills/s1grits-analysis/SKILL.md) with existing data. Both use the same CLI or Python interfaces. See [agent workflows](docs/agent_workflows_ZH.md).

## Core features

- Store individual acquisitions (`scenes`) and monthly composites (`smonthly`) by track, with imaging geometry in the `static` layers.
- Optional processing includes TV/NLM filtering, Ratio/RVI/GLCM features, monthly means or medians and temporal interpolation.
- Combine compatible monthly tracks, mosaic adjacent tiles or export COG and STAC products.
- Optional backends include local LandTrendr and CUSUM. Single-point segmentation can explicitly use Earth Engine. The Hong Kong example uses local data only.

> **V4.1.0** — Incremental updates preserve separate tracks in the tile and global catalogs. Failed downloads now reach the job summary and exit code when retries are exhausted. Static layers can be rebuilt when only the COGs exist. See the [changes since 4.0.0](CHANGELOG.md), [commands by task](docs/entry_points.md#tasks) and [upgrade guide](docs/migration_v4.md).

## Reproduce the paper

The [paper reproduction guide](https://github.com/ottoKae/S1-GRiTS/blob/v4.1.0/manuscript_analysis_review1/docs/PAPER_REPRODUCTION.md) maps the paper's figures and tables to data, environments, commands and expected outputs. Start with Figure 9 and Tables 3, 6 and 7. Use the current repository renderer for the final Figure 9 layout.

[Analysis code](https://github.com/ottoKae/S1-GRiTS/blob/v4.1.0/manuscript_analysis_review1/README.md) · [Published datasets](https://github.com/ottoKae/S1-GRiTS/blob/v4.1.0/manuscript_analysis_review1/DATA_RELEASES.md)

## Documentation

Start with the [documentation index](docs/README.md). It groups guides by installation, production, data access, optional tools and maintenance.

[CLI](docs/cli.md) · [Python API](docs/python_api.md) · [examples](docs/examples.md) · [FAQ](docs/faq.md) · [data handoff](docs/DATA_HANDOFF_ZH.md).

## License & Citation

**[GRiTS Noncommercial Software License 1.0](LICENSE)**　Starting with `4.1.1`, project-owned code is free for noncommercial research, teaching and personal projects. **Commercial use and paid delivery are prohibited**, including paid client work by universities, internal business use and paid APIs. Earlier versions and third-party materials retain their original terms. [Examples](LICENSE-COMMERCIAL.md)

When using S1-GRiTS in research, cite the software version you used and the companion manuscript, currently under review. Citation metadata is provided in [CITATION.cff](CITATION.cff).

The software license covers the software. Follow the applicable source terms and attribution requirements for OPERA products, satellite data and derived figures.
