<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/logo-dark.png">
    <img src="assets/logo/logo.png" width="200" alt="S1-GRiTS logo">
  </picture>
</p>

<!-- <h1 align="center">S1-GRiTS: Sentinel-1 Gridded RTC Time Series Data Cube</h1> -->

<p align="center">
  <em>A Sentinel-1 spatiotemporal data cube ready for direct agentic access.</em>
  <br>
  <em>Each pixel knows where it came from. Geometry is not erased.</em>
</p>
<p align="center"><strong>English</strong> | <a href="README.zh-CN.md">简体中文</a></p>
<p align="center">
  <a href="https://www.python.org/downloads/">
    <img src="https://img.shields.io/badge/python-3.12+-blue.svg" />
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/license-PolyForm%20NC-green.svg" />
  </a>
  <a href="https://github.com/ottoKae/S1-GRiTS">
    <img src="https://img.shields.io/badge/version-3.0.1rc1-orange.svg" />
  </a>
</p>

---

<p align="center">
  S1-GRiTS (Sentinel-1 Gridded RTC Time Series) is a Python package for building analysis-ready Sentinel-1 SAR time-series data cubes from ASF OPERA RTC-S1 products.
  It converts burst-level observations into MGRS-aligned, temporally consistent Zarr data cubes, with optional COG exports.
</p>


## Using and handing off an existing dataset

The current source tree is not proof of how a historical cube was produced.
Read the [dataset handoff procedure (Chinese)](docs/DATA_HANDOFF_ZH.md) for
processing semantics, batch-level evidence, explicit unknowns and sanitized
exports. An optional [agent reference](agents/skills/s1-data-handoff/SKILL.md)
links to that same procedure. The [read-only metadata guide (Chinese)](docs/PROVENANCE_READONLY_ZH.md)
provides the working `python -m s1grits.provenance build` / `verify` commands for
a detached metadata-only companion. The [opt-in S1 monthly workflow guide (Chinese)](docs/PROVENANCE_WORKFLOW_ZH.md)
and [YAML example](config/provenance_monthly.example.yaml) enable exact loader-to-source
mapping, multi-month append/replace records, and coordinated tile/global Catalog recovery.
The supported route is serial, monthly-only VV/VH without derived exports; tracking is off
by default. Reproducible checks and their limits are described in the workflow guide.
Actual coverage, processing evidence and unknowns belong to each delivered dataset.
Metadata export does not rewrite imagery. The [historical metadata attachment guide (Chinese)](docs/PROVENANCE_READONLY_ZH.md#attach-historical-metadata)
explains how to attach a verified release and its bound README to an existing data root.

Version 3.0.1rc1 publishes generation-scoped historical annotations using release semantics v2;
tables and the data-revision algorithm remain v1. Use GRiTS-Resolver 0.3.1rc1 for these releases.
Old v1 archives remain readable, and metadata-only upgrades do not rewrite imagery.
See the [monthly workflow and measured limits (Chinese)](docs/PROVENANCE_WORKFLOW_ZH.md) before scheduling large batches.
Automatic complete-imagery delivery is not implemented.

Documentation layout: `docs/` contains public user and maintainer guides;
`docs/_work/` holds local implementation plans, execution notes and acceptance reports.
The entire `_work/` directory is excluded from Git and source distributions. Public guides
must stand on their own without links to it. Keep reusable tests in `tests/`; dataset-specific
processing evidence remains with the delivered data, not solely in local work notes.

## Reproduce the paper

Start with the [paper reproduction guide](manuscript_analysis_review1/docs/PAPER_REPRODUCTION.md):
download four public archives, install a lightweight Python environment, and
redraw the final Figure 9 layout using the current renderer or verify Tables 3, 6 and 7. The guide maps every current paper
figure and table to its inputs, commands and expected outputs.

[Code and experimental evidence](https://doi.org/10.5281/zenodo.24622165) |
[All published datasets](manuscript_analysis_review1/DATA_RELEASES.md) |
[Research code](manuscript_analysis_review1/README.md)

The quickstart replays retained measurements. Full image processing and map
redrawing have additional inputs and environments, listed in the guide.

## Features

S1-GRiTS is designed for researchers and practitioners who need **large-scale, long-term SAR time series analysis** without the complexity of raw data processing.

**Three Product Families:**

- **Monthly Composites** — Multi-year time series at monthly temporal resolution
- **Per-Scene Processing** — High-temporal-resolution outputs for event detection
- **Static Layers** — Time-invariant, acquisition-geometry layers aligned to the dynamic pixels

**Core Capabilities:**

1. **Zarr-First Data Cube Architecture** — Zarr stores are the primary time-series product, with lossless Zstandard level-7 compression for new stores; COG/preview are optional derivative exports
2. **Cloud-Native S3 Streaming** — Zero-disk download; data streamed directly from ASF S3
3. **MGRS Grid Alignment** — Products aligned to 100km MGRS tiles in native UTM projections
4. **Orbit-Direction Separation** — ASCENDING and DESCENDING processed independently for geometric consistency
5. **Acquisition Group Strategy** — Bursts grouped by (orbit, track, frame) for temporal coherence
6. **Standardized Gamma0 Radiometry** — Built on OPERA RTC-S1 with radiometric terrain correction
7. **Dual Speckle Suppression** — Temporal median compositing + optional spatial TV-Bregman filtering
8. **Incremental Time-Series Updates** — Zarr supports append-only updates without reprocessing
9. **STAC 1.1.0 Metadata** — Full STAC compliance with Parquet catalogs for fast queries
10. **Rich Analysis API** — 8 analysis submodules for data loading, time series extraction, visualization, validation

**Typical Use Cases:**

- Long-term deformation monitoring
- Agricultural crop classification
- Forest change detection
- Flood disaster assessment
- Land use / land cover mapping

![MGRS Mosaic Example](notebooks/S1-GRiTS-f1-exmaple.png)
**Figure 1.**  Burst-first MGRS-grid mosaic over Wuhan, China.

![Tile Composite](notebooks/S1-GRiTS-f12-tile.jpg)
**Figure 2.** Burst-first MGRS-grid mosaic over mainland Ecuador and its 17MPU tile, demonstrating spatial consistency and seamless stitching across tile edges after despeckling (paper Fig. 5a).

![Time Series](notebooks/S1-GRiTS-f2-TS-exmaple.jpg)
**Figure 3.** Near-decadal (2017–2025) Sentinel-1 backscatter time series for representative objects.

---



## Quick Start

```bash
# 1. Install with the canonical Chinese web console (Python 3.12)
pip install "s1grits[web]"

# 2. (Optional) Earthdata auth for ASF downloads — ~/.netrc with your
#    urs.earthdata.nasa.gov credentials. See docs/installation.md.

# 3. Generate a config from the installed wheel; no repository clone is needed
s1grits init my_run.yaml

# 4. Validate the environment and config, then run
s1grits doctor --config my_run.yaml
s1grits process_scenes --config my_run.yaml

# 5. 启动中文下载与目录检索控制台（workspace 是安全输出根）
s1grits serve /path/to/output --port 5556
```

The packaged browser interface is the **Chinese v3 console**. The removed
Streamlit/English prototype is not shipped or tracked; a future English UI
will be translated from this single frontend instead of maintained as a second
implementation.

Full installation options (conda, from-source, extras), authentication setup
and first-run guidance: **[docs/installation.md](docs/installation.md)**.

## Static layers

Static layers are time-invariant companions to a scenes or monthly cube. S1-GRiTS stores the six OPERA RTC-STATIC variables—local incidence angle, incidence angle, layover/shadow mask, number of looks, and the β0/σ0 area-normalization factors—once per `tile + direction + track`. They share the dynamic product's exact pixel grid, tile directory, root catalog, and `geometry_group_id`. Static values are not despeckled, spatially filtered, normalized, temporally composited, or stored repeatedly along the time axis.

For a new run, enable the post-stage in the same scenes YAML:

```yaml
static_layers:
  run_after_scenes: true
  grid_reference: required
  reference_product_type: smonthly   # use scenes for a per-scene cube
  on_failure: fail
```

Then run the normal command:

```bash
s1grits process_scenes --config my_run.yaml
```

To add missing static layers to an existing cataloged cube, point `static ensure` to the same root directory and provide an exact dynamic `product_label` from `catalog.parquet`. Run `catalog resync` first only when the catalog is missing or stale. The ensure command is idempotent: complete matching stores are skipped, and only missing geometry groups are created.

```bash
# Only needed when catalog.parquet is missing or stale:
s1grits catalog resync --output-dir /path/to/output
s1grits static ensure --output-dir /path/to/output --product-label smonthly_ASCENDING
# Optional tile scope (repeat --tile for several tiles): --tile 17MPU
```

Standalone static YAML downloads are intentionally unsupported because static geometry must always be derived from an authoritative dynamic product. See **[Static/scenes alignment](docs/workflows.md#static-alignment)** for the detailed contract.

## Documentation

Start with the task you need; the detailed references can be read as needed.

| Task | Read |
|---|---|
| Install and run the first check | [Installation](docs/installation.md) |
| Produce scenes, monthly composites and paired static layers | [Workflows](docs/workflows.md), [Web interface](docs/webapp.md), [Configuration](docs/configuration.md) |
| Understand and hand off a dataset | [Output structure](docs/outputs.md), [Data handoff](docs/DATA_HANDOFF_ZH.md) |
| Record or inspect processing evidence | [Monthly production records](docs/PROVENANCE_WORKFLOW_ZH.md), [Historical metadata export](docs/PROVENANCE_READONLY_ZH.md) |
| Read data and prepare analysis inputs | [Python API](docs/python_api.md), [Examples](docs/examples.md) |
| Troubleshoot | [FAQ](docs/faq.md) |

Technical and maintainer references: [CLI](docs/cli.md),
[Grid and resampling](docs/target-grid-resampling-v1.md), [Architecture](docs/architecture.md),
[Blockwise memory](docs/scenes_blockwise_architecture.md), [Release process](docs/release.md)
and [Changelog](CHANGELOG.md).


## License & Citation

### License

Copyright 2026 KaeRao

S1-GRiTS is **dual-licensed**:

* **Noncommercial use** (academic research, education, personal projects,
  government/nonprofit research, evaluation): licensed under the
  **[PolyForm Noncommercial License 1.0.0](LICENSE)**. You may use, modify,
  and redistribute the software freely for any noncommercial purpose, with
  attribution preserved.
* **Commercial use** (use in or for a for-profit product, service, or
  operation): requires a **separate commercial license** — see
  [LICENSE-COMMERCIAL.md](LICENSE-COMMERCIAL.md) and contact the author.

The license governs *distribution and use terms only*; it places no
technical restrictions on local execution — all workflows run identically
regardless of license class. Versions released before v2.3.0 were published
under Apache-2.0 and remain available under those terms for their
recipients.

### Citation

If you use S1-GRiTS in your research, please cite both the paper and the software.

**Paper (under review):**

```text
Rao, K., Lei, L., Dong, S., Alvarez, C. I., Zou, L., Hu, Z., & Wu, Z. (2026).
Sentinel-1 Gridded Time Series (S1-GRiTS): Geometry-traceable SAR Data Cubes
for decadal vegetation monitoring in cloud-prone regions. (under review).
```

**Software:**

```text
KaeRao. (2026). S1-GRiTS: Sentinel-1 Gridded RTC Time Series Data Cube (Version 3.0.0).
GitHub: https://github.com/ottoKae/S1-GRiTS
```

**BibTeX:**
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

---

## Acknowledgements

**[@ottoKae](https://github.com/ottoKae)** designed and planned the entire S1-GRiTS project, conducted all real-world testing and validation, ensured end-user usability, and performed quality assurance of all deliverables.

The burst-to-MGRS-tile enumeration and spatial speckle filtering approaches draw heavily from the [dist-s1-enumerator](https://github.com/opera-adt/dist-s1-enumerator) project by **OPERA/JPL**. We gratefully acknowledge their foundational work.

**OPERA RTC-S1 Products:** S1-GRiTS is built on NASA's OPERA (Observational Products for End-Users from Remote Sensing Analysis) RTC-S1 (Radiometric Terrain Corrected Sentinel-1) products. We acknowledge the OPERA team at JPL for providing analysis-ready SAR data.

Code optimization and production-ready implementation were carried out with assistance from **[@claude](https://claude.ai)** (Anthropic).

---

## Contributing

S1-GRiTS is currently under active development. Contributions, bug reports, and feature requests are welcome via GitHub Issues.

### Development Setup

```bash
# Clone repository
git clone https://github.com/ottoKae/S1-GRiTS.git
cd S1-GRiTS

# Create development environment
conda env create -f environment.yml --solver=libmamba
conda activate py312_s1grits

# Install in editable mode
pip install -e .

```
**Questions? Issues? Feature Requests?**

Open an issue on GitHub: https://github.com/ottoKae/S1-GRiTS/issues

---

*README last updated: 2026-08-11 | Version 3.0.0*
