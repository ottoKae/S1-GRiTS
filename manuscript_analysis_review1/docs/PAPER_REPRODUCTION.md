# Reproduce the paper

Start with the current Q2 heatmap and Tables 3, 6 and 7 using the inputs below.
These commands redraw retained data and recompute measurements; they do not
download SAR imagery or rerun performance benchmarks.

Numbers follow the revised manuscript on 29 November 2026. Historical filenames
are unchanged: `Figure6_17MPU` is current Figure 7, `Figure7_17MQV` is current
Figure 8, and the `table4` validator checks current Table 3.

The [figure/table audit](REPRODUCTION_AUDIT.md), updated on 2 December, records
the starting inputs and result for each item. Public-input routes cover Figure 3,
Figure 5 e–h, all three Q1 spatial figures, Table 2, Q1 point fusion and retained
event summaries, the Figure 9 case from monthly arrays, and Supplementary Table 2.
[Display replay](DISPLAY_REPLAY.md)
gives the commands and separates these routes from Figure 2 local inputs,
and the unpublished Figure 5/6 overview candidate.

Figure 9 uses the four-panel heatmap adopted on 29 November 2026, with the
same frozen display CSV as the archived v10 dot plot. This directory includes
the final `ppt_layout_v8` renderer, its helper and the case-summary script.
The heatmap uses the existing public source-data ZIP; no new Q2 data release
is required. The separate case can now be recomputed from the existing public
monthly arrays, as described below.

## Download and extract

Download the following from [Zenodo 24622165](https://doi.org/10.5281/zenodo.24622165).

| Attachment | Size | Purpose |
|---|---:|---|
| `S1GRiTS_reproducibility_code_20261129.zip` | 7.24 MB | Frozen analysis code and replay inputs |
| `S1GRiTS_manuscript_source_data_20261128.zip` | 2.10 GB | Q2 display CSV, Q1 source tables and download measurements |
| `S1GRiTS_Q3_RTC_retest_evidence_20261129.zip` | 0.45 MB | Adopted RTC rows of Table 6 |
| `S1GRiTS_Q3_six_cube_evidence_20261128.zip` | 2.21 MB | Six-route Table 7 |
| `SHA256SUMS.txt` | Text | Archive checksums |

The larger tile numerical parts and continental rasters are unnecessary for
these five checks. The computation is lightweight, but the source-data archive
still requires a 2.10 GB download. Verify SHA256 against the published checksum
file. Keep downloaded sidecars outside the extracted working directory.

Create a new parent directory with `downloads/` and `manuscript_analysis_review1/`. Put the archives
in `downloads/`, then run from the parent:

```sh
python -m zipfile -e downloads/S1GRiTS_reproducibility_code_20261129.zip manuscript_analysis_review1
python -m zipfile -e downloads/S1GRiTS_manuscript_source_data_20261128.zip manuscript_analysis_review1
python -m zipfile -e downloads/S1GRiTS_Q3_RTC_retest_evidence_20261129.zip manuscript_analysis_review1
python -m zipfile -e downloads/S1GRiTS_Q3_six_cube_evidence_20261128.zip manuscript_analysis_review1
```

ZIP members already contain `src/`, `tooling/` and `experiments/`: do not add
another level. Keep the ZIPs unchanged. Some aggregators regenerate archived
CSV/JSON filenames in the extracted working copy.

For current Figure 9, also copy the repository's
[final renderer](../src/q2_track_organization_heatmap_ppt_layout.py) and
[drawing helper](../src/q2_track_organization_heatmap.py) into the extracted
`src/` directory, preserving their filenames. The published code ZIP predates
this layout. These two repository files and the existing source-data ZIP
are sufficient for the heatmap command below.

## Install the lightweight environment

Use Python 3.12, from the parent directory:

```sh
python -m venv .venv
# Windows PowerShell:
.venv/Scripts/Activate.ps1
# Linux/macOS instead: source .venv/bin/activate
python -m pip install numpy==2.5.1 pandas==3.0.5 matplotlib==3.11.1
cd manuscript_analysis_review1
```

The repository also provides these pins in `requirements-quickstart.txt`.
That new file is not inside the frozen Zenodo code ZIP, so the explicit command
above works with the public snapshot alone. Installing `s1grits` is unnecessary
for these checks and does not install all paper plotting dependencies.

## Run five checks

All commands run inside the extracted `manuscript_analysis_review1/`.

**Figure 9: Q2 heatmap**

```sh
python src/q2_track_organization_heatmap_ppt_layout.py --data experiments/q2-dotplot-compact-20261127/v10/q2_track_organization.csv --out reproduced/q2_heatmap
```

Expected: `Figure9_python_ppt_layout.pdf`, `.png` and `.svg` under
`reproduced/q2_heatmap/`, with 108 valid values and 12 missing cells.
The reference PNG was reproduced pixel for pixel using Python 3.14.2,
NumPy 2.4.1, Pandas 3.0.0, Matplotlib 3.10.8 and Arial on Windows;
see [reference rendering dependencies](../requirements-figure9.txt).
The Python 3.12 quickstart also reproduces the values, but font metrics and
rendering can differ. These plotting scripts run independently of the software package.
The separate Results case uses the published monthly arrays rather than this
display CSV; see the [verified case replay](DISPLAY_REPLAY.md#figure-9-case-summary).

**Table 3: Q1 spatial summaries**

```sh
python tooling/diagnostics/q1-figure7-20261121/validate_spatial_summary.py --summary experiments/q1-figure7-20261121/loyo_spatial_01/pixel_summary.csv --out reproduced/q1_table4_acceptance.json
```

Expected: successful JSON checks of 22 rows, 66 means and 44 counts.
This checks summaries, not all original pixel arrays.

**Table 6: non-RTC rows and adopted RTC retest**

```sh
python tooling/diagnostics/q3-delivery-total-20261127/recompute.py
python tooling/diagnostics/q3-rtc-client-comparison-20261127/recompute.py --output experiments/q3-rtc-client-comparison-20261127/retest_20261128
```

Expected: `experiments/q3-delivery-total-20261127/summary.csv` and
`experiments/q3-rtc-client-comparison-20261127/retest_20261128/summary_delivery.csv`
match the archived bytes. Adopted RTC delivery means round to **6.12 and 6.15
minutes**, for S1-GRiTS and ASF. The older 6.45/5.22-minute rows are historical.
The final manuscript table joins these two CSV sources.

**Table 7: six-route benchmark**

```sh
python tooling/diagnostics/q3-cube-comparison-20261128/update_table7.py --data-only
```

Expected: `experiments/q3-cube-comparison-20261128/evidence/table7_values.json`
matches the archived bytes. No private TeX or performance rerun is required.

## Complete figure and table index

**C** = code ZIP, **S** = manuscript source-data ZIP, **R** = Ecuador reference
materials ZIP, all from record 24622165. Record links and exact numerical part
names are in [Published components](../DATA_RELEASES.md).

| Paper item | Required attachments / inputs | Entry and environment | Expected result / verification scope |
|---|---|---|---|
| Figures 1, 4 | Author PowerPoint sources, outside verified C | PowerPoint export | Workflow diagrams; no public scripted entry yet |
| Figure 2 | S + local display inputs (not publicly supplied) | `src/plot_figure2_crop_types.py --display-vectors inputs/maps/study_display.gpkg`; [full command](DISPLAY_REPLAY.md) | Replayed: 12 exact-round-trip geometry layers; adopted PDF pixel-identical at 144 dpi |
| Figure 3 | S + repository grid Parquet files and current renderer | `python src/figure3_burst_geometry.py --grid-data ../src/s1grits/data --out reproduced/figure3`; map environment | Public-input replay: eight frozen geometry-array checks pass; complete adopted PDF pixel-identical at 144 dpi |
| Figure 5 e–h | C + S | `python src/figure5_crop_timeseries.py --out reproduced/figure5_curves --extra-series experiments/figure5-layout-20261123/annual_crops_20261125/results --natural-series experiments/figure5-eight-classes-20261125 --split-classes` | Replayed on 30 November: eight classes, 6,722 statistics rows and PDF/PNG/SVG |
| Figure 5 complete | S + public Ecuador component + unpublished map overview candidate | `tooling/prepare_map_replay.py --figure 5`, then `src/figure5_product_layout.py`; [commands and environments](DISPLAY_REPLAY.md#figures-5-and-6-overview-bundle-route) | Candidate replay: South America PNG and Ecuador panel byte-identical; 6,722 statistics rows agree; full layout has curve-legend differences |
| Figure 6 | S + unpublished map overview candidate | `tooling/prepare_map_replay.py --figure 6`, then seven-region renderer; [commands](DISPLAY_REPLAY.md#figures-5-and-6-overview-bundle-route) | Candidate replay: seven original RGBA overviews restored; complete adopted PDF pixel-identical at 144 dpi; overview publication pending |
| Figures 7, 8; Supplementary Figure 1 | S + current repository code | Q1 renderer with `--replay-root .`; [full commands](DISPLAY_REPLAY.md) | Public-input rendering passed; source/hash checks active; all three PDFs pixel-identical at 144 dpi using the tested Q1 environment (Matplotlib 3.11.0) |
| Archived Q2 v10 | C + S | `experiments/q2-dotplot-compact-20261127/v10/q2_track_organization_dotplot_v10.py` | Historical dot plot |
| Current Figure 9 | S + latest renderer and helper in this directory | Heatmap command above | Four-panel PDF/PNG/SVG; 108 values and 12 missing cells |
| Figure 9 original case | S + 17MQV numerical parts 02–05 + current replay entry | `tooling/reproduce_figure9_case.py`; [inputs and command](DISPLAY_REPLAY.md#figure-9-case-summary) | All 64 monthly blocks verified against the public manifest; four reference rows, 18 support rows and three case rows match the original adopted case |
| Table 1; Supplementary Tables 1, 3 | Product specifications and archived configuration metadata | Authored tables; no numerical generator | Check cited definitions and configurations |
| Table 2 | S + current repository code | `python tooling/reproduce_table2.py --out reproduced/table2` | All six rows and both tile date ranges verified from archived product identities |
| Table 3 | C + S | Standard-library validator above | 22 rows, 66 means, 44 counts |
| Table 4 | C + S: `q1-geometry-amplitude-20261120/remote/{17MPU,17MQV}/statistics/association_summary.csv` | Archived statistics; select Sentinel-1A, track pair, polarization and predictor | All 20 displayed coefficients checked; full pixel rerun needs original inputs |
| Table 5 | C + S: `explore-q1-fusion-20261124/`, `q1-source-closeout-20261125/`, `q3-official-temporal-20261123/combined/numerical.csv` | `python src/q1_source_closeout.py --prior experiments/explore-q1-fusion-20261124 --owners experiments/q1-source-closeout-20261125/inputs/fixed_owners_effective.csv --out reproduced/q1_source_closeout`; select `source_condition_summary.csv` as described in the Q1 guide | Point-fusion replay also available in the Q1 guide: five arrays match exactly and ten statistical outputs agree within 1e-12; retained event summaries and 12 within-track values/eight single-pass endpoints checked |
| Tables 6, 7 | C + S + RTC retest / six-route ZIPs | Standard-library commands above | Byte-identical retained summaries |
| Supplementary Table 2 | C + S: `warp-integrity-20261124-a/` | `python tooling/diagnostics/warp-integrity-20261124-a/summarize.py --data-only` using this repository's current script | Both numerical CSVs reproduced byte for byte without a manuscript; raster comparison was not rerun |

The map/analysis plotting scripts additionally use SciPy, Rasterio, GeoPandas,
PyArrow, PyMuPDF (`fitz`), Pillow, PyProj, Shapely, Pyogrio, Affine, Bottleneck and
Zarr. Use each frozen environment for full experimental reruns. The display versions are supplied in `requirements-maps.txt`.
On 2 December, both that file and `requirements-q1-figures.txt` installed in separate,
fresh Python 3.14.2 environments on Windows; `pip check` and real module imports passed.
The fresh map environment reproduced Figure 9 at 144 dpi and Table 2 byte for byte.
The fresh Q1 environment passed entry import and `--help`; the earlier full Q1
render check remains a separate result. Q1 uses Matplotlib 3.11.0 to match its
adopted rendering. South America overview preparation also uses 3.11.0 in a
separate environment; Figure 5/6 layout rendering uses the map environment on
3.10.8. The quickstart environment
also passed the Figure 5 curve and Supplementary Table 2 replay; the Table 5
event-array replay used the existing Python 3.12 analysis environment. Local
author-input redraws are not public-only tests.

The frozen archive and later repository portability fixes are different code
versions. Preserve both manifests; never replace historical execution hashes
after changing paths, sources or dependencies.
