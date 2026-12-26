<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/logo-dark.png">
    <img src="assets/logo/logo.png" width="200" alt="S1-GRiTS logo">
  </picture>
</p>

<p align="center">
  <em>A Sentinel-1 spatiotemporal data cube ready for direct agentic access.</em>
  <br>
  <em>Each pixel knows where it came from. Geometry is not erased.</em>
</p>
<p align="center"><strong>English</strong> | <a href="README.zh-CN.md">简体中文</a></p>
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

Turn Sentinel-1 OPERA RTC bursts into **queryable, incrementally updated Zarr Data Cubes** on a shared MGRS grid. Build once, then reuse the Cube for feature extraction and time-series analysis.

S1-GRiTS reads public OPERA RTC-S1 data from ASF, keeps orbit tracks and processing variants identifiable, and records their provenance in a hierarchical Catalog. COG and STAC exports are available on demand.

![S1-GRiTS workflow](assets/workflow.png)

*S1-GRiTS workflow, Figure 1 of the companion manuscript.*

Changes in Sentinel-1 time series reflect surface dynamics, acquisition conditions, and how observations are organized. Backscatter offsets between tracks can recur across years. Even within a single track, how overlapping bursts are selected or combined can alter the time series at a given pixel. Retaining acquisition identifiers and the original observations allows users to identify, quantify, and trace these effects and to reconstruct time series for their research questions.

> **V4.1.0** — Incremental updates preserve separate tracks in both Catalogs. Failed downloads now reach the job summary and exit code when retries are exhausted. Static layers can be rebuilt when only the COGs exist. See the [changes since 4.0.0](CHANGELOG.md), [commands by task](docs/entry_points.md#tasks) and [upgrade guide](docs/migration_v4.md).

## Core features

- **Cube production:** per-acquisition and monthly products, paired static geometry layers, and incremental updates with compatible settings.
- **Optional processing:** burst mosaicking within an acquisition, TV/NLM filtering, Ratio/RVI/GLCM features, monthly mean or median, and temporal interpolation.
- **Flexible access:** select a product instance through its Catalog, read virtual views, materialize derived products, combine compatible monthly tracks, or mosaic neighbouring tiles.
- **Time-series analysis:** optional local LandTrendr and CUSUM backends, with an explicit Earth Engine option for single-point segmentation.

## Choose a starting point

- **No data yet:** run the local example below.
- **Already have a Cube:** [select and read an existing product](#read-an-existing-cube).
- **Need real observations:** [configure a production job](#build-a-cube-from-asf-data).
- **Working with a coding Agent:** [start from a skill](#use-a-coding-agent).

## Quick local example

Use a synthetic 4-date, 4×5-pixel Cube to try monthly compositing and inspect the results.

### 1. Install

From the root of this **4.1.0 source checkout**, use Python 3.12.
For the published package or tagged source, see [installation](docs/installation.md).

```sh
python -m pip install -e .
python -m s1grits --version
```

Environment setup for Windows, Linux and macOS is in the [installation guide](docs/installation.md).

### 2. Generate the sample

```sh
python tools/create_demo_cube.py --output demo-run/input
```

### 3. Derive a monthly product

```sh
python -m s1grits derive_cube --catalog-root demo-run/input --item-id demo-scenes --output demo-run/monthly-mean --start 2026-01-01 --end 2026-03-31T23:59:59Z --features ratio rvi --filter none --monthly mean
```

### 4. Read the result

```sh
python -c "from s1grits.resolver import CubeResolver; r=CubeResolver('demo-run/monthly-mean'); ds=r.open(r.catalog.iloc[0]); print(ds[['VV_dB','Ratio','RVI','n_obs']].isel(x=2,y=2).to_dataframe().to_string()); ds.close()"
```

Expected values at this pixel:

| Month | VV_dB | Ratio | RVI | n_obs |
| --- | ---: | ---: | ---: | ---: |
| 2026-01 | 6.020600 | 0.25 | 0.8 | 3 |
| 2026-02 | NaN | NaN | NaN | 0 |
| 2026-03 | 6.020600 | 0.25 | 0.8 | 1 |

The mean is computed in linear power before conversion to dB. February has no observations. The output directory contains the Zarr product, Catalogs and `derivation.json`, which records the parent and processing settings. For Python examples and CSV export, continue with the [full tutorial](docs/examples.md).

## Read an existing Cube

List its products and choose an `item_id`:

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

Use the selected product directly for [features and filtering](docs/cube_derivatives.md), [virtual views](docs/cube_views.md), [interpolation](docs/temporal_interpolation.md) or [time-series analysis](docs/segmentation.md). These tools read existing data and write independent outputs.

## Build a Cube from ASF data

Create a configuration:

```sh
python -m s1grits init my_run.yaml
```

In `my_run.yaml`, replace the `roi`, `time` and `output` settings for your task. For example, select one tile, one direction and January 2026. **Replace the entire `time` block**, including its default `full` entry:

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

The generated template produces monthly products. Set `processing.monthly.only: false` to retain per-acquisition products as well. Then check and run the job:

```sh
python -m s1grits doctor --config my_run.yaml
python -m s1grits process_scenes --config my_run.yaml
```

Current public OPERA RTC downloads do not require Earthdata login. See [configuration](docs/configuration.md) for spatial processing, monthly methods and memory settings, and [outputs](docs/outputs.md) for the resulting directory structure.

Prefer a graphical interface? Follow the [Web guide](docs/webapp.md) for configuration, production jobs and Catalog browsing.

## Use a coding Agent

Give your Agent this prompt from the repository:

> Read `agents/skills/s1grits-analysis/SKILL.md`. Run the synthetic Cube example, derive monthly mean Ratio/RVI products under `agent-demo`, and show me the commands, output location and three-month result table.

For production jobs, use [`s1grits-cube`](agents/skills/s1grits-cube/SKILL.md) with your region, dates, orbit direction and output directory. For existing data, use [`s1grits-analysis`](agents/skills/s1grits-analysis/SKILL.md).

**YAML stores production settings; CLI/Python executes the work; skills help the Agent choose and run those same operations.** See [Agent workflows](docs/agent_workflows_ZH.md) for examples.

## Reproduce the paper

The [paper reproduction guide](manuscript_analysis_review1/docs/PAPER_REPRODUCTION.md) maps the paper's figures and tables to data, environments, commands and expected outputs. Start with Figure 9 and Tables 3, 6 and 7; use the current repository renderer for the final Figure 9 layout.

[Analysis code](manuscript_analysis_review1/README.md) · [Published datasets](manuscript_analysis_review1/DATA_RELEASES.md)

## Documentation

Start with the [documentation index](docs/README.md). It groups guides by installation, production, data access, optional tools and maintenance.

Useful references: [CLI](docs/cli.md) · [Python API](docs/python_api.md) · [examples](docs/examples.md) · [FAQ](docs/faq.md) · [data handoff](docs/DATA_HANDOFF_ZH.md).

## License & Citation

S1-GRiTS is available under [PolyForm Noncommercial 1.0.0](LICENSE), with a separate [commercial license](LICENSE-COMMERCIAL.md).

When using S1-GRiTS in research, cite the software version you used and the companion manuscript, currently under review. Citation metadata is provided in [CITATION.cff](CITATION.cff).
