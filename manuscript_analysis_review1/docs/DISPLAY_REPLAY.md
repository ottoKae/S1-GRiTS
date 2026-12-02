# Map displays, Q1 spatial figures and Table 2

These routes were checked on 30 November and 2 December 2026 in separate
working directories. They render retained inputs, recompute the original case
from monthly arrays and summarize archived product identities; they do not
rerun SAR production.

## Inputs and environment

Use the current `manuscript_analysis_review1/` code tree and extract
`S1GRiTS_manuscript_source_data_20261128.zip` from
[Zenodo 24622165](https://doi.org/10.5281/zenodo.24622165) into it. Its top-level
`experiments/` directory must sit beside `src/` and `tooling/`.

**Table 2, Figure 3, the Q1 spatial figures and the Figure 9 case have public-input routes.**
Figures 5 and 6 additionally use an overview bundle prepared for publication;
that bundle is still unpublished. Figure 2 uses local inputs described below. The historical
`S1GRiTS_display_replay_inputs_20261130.zip` is a local audit bundle, not a
public download. [Input sources](MAP_INPUT_SOURCES.md) lists provider references
and unresolved acquisition details.

Run commands from the analysis directory. The tested map display environment is
Python 3.14.2 on Windows, with Arial available for Figure 9:

```sh
python -m pip install -r requirements-maps.txt
```

On 2 December, the map and Q1 requirements were installed into separate, fresh
Python 3.14.2 virtual environments on Windows without system site-packages.
Both passed `pip check` and real imports; the map environment also reproduced
Figure 9 at 144 dpi and Table 2 byte for byte. The fresh Q1 check covered entry
import and `--help`, not another full spatial rendering. Other operating systems
have not been tested for these plotting environments. Table 2 uses only the
Python standard library.

## Table 2: archived coverage counts

```sh
python tooling/reproduce_table2.py --out reproduced/table2
```

Outputs: `table2_counts.csv` and `receipt.json`. The six rows count unique
product IDs and distinct burst footprints per tile/track, split by Sentinel-1
platform. VV and VH assets are not counted as separate products. Dates span
all archived products for each tile. The receipt records both input hashes.

All six footprint counts, 24 platform counts, six totals and the two tile
date ranges agree with Table 2. This is a replay of the frozen inventory,
not a query against the current provider catalog.

## Figures 7, 8 and Supplementary Figure 1: portable Q1 paths

Use a separate Q1 plotting environment with the tested dependencies:

```sh
python -m pip install -r requirements-q1-figures.txt
```

This uses Matplotlib 3.11.0, matching the adopted Q1 figures. Keep the map
and Figure 9 environment on the versions in `requirements-maps.txt`.

The optional `--replay-root` selects the extracted archive. It replaces only
access paths; source contracts, array hashes, receipt hashes and display
support checks remain active. No Linux mount or rewritten historical JSON is
needed for this route.

```sh
python experiments/q1-figures-split-20261123/code/q1_figure7_combined_vv.py --replay-root . --mpu experiments/q1-figure7-20261122/mpu_label_options_01/A_external --mqv experiments/q1-figure7-20261122/mqv_unified_01/17MQV --geometry experiments/q1-figure7-20261121/geometry_fine_01/vv --dem experiments/q1-figure7-20261122/combined_dem_01/terrain --mpu-only --out reproduced/figure7
python experiments/q1-figures-split-20261123/code/q1_figure7_combined_vv.py --replay-root . --mpu experiments/q1-figure7-20261122/mpu_label_options_01/A_external --mqv experiments/q1-figure7-20261122/mqv_unified_01/17MQV --geometry experiments/q1-figure7-20261121/geometry_fine_01/vv --dem experiments/q1-figure7-20261122/combined_dem_01/terrain --selected-mqv --out reproduced/figure8_s1
```

The first command writes `Figure6_17MPU_VV_DEM.pdf` (current Figure 7). The
second writes `Figure7_17MQV_VV_selected.pdf` (current Figure 8) and
`Supplementary_Figure1_17MQV_VV_remaining.pdf`, plus PNG/SVG files, summaries
and new receipts. Use new output directories, as required by this renderer.

Both summaries match the adopted summaries within absolute/relative tolerance
`1e-12`; layout, masks and display-support receipt fields match. With the tested
Python 3.14.2 / Windows environment and Matplotlib 3.11.0, all three PDFs are
pixel-identical to the adopted figures at 144 dpi. No plotting formula or
scientific array was changed. An earlier 3.10.8 replay had rendering differences;
the Q1 dependency file records the version that removed them.

## Figure 3: public geometry inputs

Use a checkout of this repository with the published source-data ZIP extracted
into `manuscript_analysis_review1/`, as above. From that analysis directory:

```sh
python src/figure3_burst_geometry.py --grid-data ../src/s1grits/data --out reproduced/figure3
```

The three grid Parquet files in `src/s1grits/data/` match the adopted input
hashes. The remaining inputs are the source ZIP's Ecuador boundary, Natural
Earth context, and warp experiment's product identities and CRS headers.
The renderer now draws the upper panels using the original five locator points
and font settings recorded in `maps/figure3_reference.json`; it does not need
the author's upper-panel PDF or original notebook. Its four footprint-count
arrays and four tile masks are checked against hashes extracted from the
adopted arrays, independently of the new render. `--upper-pdf PATH` remains
available to reuse a supplied upper panel.

On 2 December, a separate directory containing only these public inputs and
the current code produced the complete adopted figure pixel for pixel at
144 dpi in the map environment. The adopted PDF was used only for the final
comparison. Output: `Figure3_burst_geometry.pdf`, PNG previews, lower-panel
SVG, numerical arrays and `figure_receipt.json`.

## Figure 2: additional local inputs required

```sh
python src/plot_figure2_crop_types.py --display-vectors inputs/maps/study_display.gpkg --terrain inputs/maps/terrain --mag2020 --mqv --out reproduced/figure2
```

The local display GeoPackage contains 12 selected layers. Export preserved their
feature order and geometries exactly; all layers passed an exact geometry
round-trip check, and the adopted PDF was reproduced pixel for pixel at 144 dpi.
The original raw-vector CLI remains available. Full-country MAG layers and the
two hillshade acquisition histories remain unresolved public inputs; the released
two-tile reference subset does not replace the full-country map layers.

## Figures 5 and 6: overview-bundle route

This route was tested with the **unpublished map publication candidate** and
the existing public source-data archive. It is ready for local replay when the
candidate files are available, but is not yet a complete public download route.
Put `overview_inventory.csv`, `map_source_data.zip` and the required overview
TIFFs together in `inputs/overviews/`. The inventory retains its historical
Figure 10 label for the seven regions, now Figure 6.

For Figure 5, also extract `component_01_Ecuador_mainland_DESC_2026Jan.zip`
from [Zenodo 20607389](https://doi.org/10.5281/zenodo.20607389) into
`inputs/ecuador/`. The required member is its `figure/` PNG named
`17MMU-18NVF-2026-01-DESCENDING-4326_mosaic_014_RGB_VV_dB_VH_dB_VV_glcm_CONTR.png`;
the complete archive is 14.10 GB. Its cached ZIP matched the published size and
MD5, and that PNG is byte-identical to the adopted Ecuador panel.

Prepare the South America panel in a **separate overview environment**. Install
`requirements-maps.txt` there, then use the original Matplotlib version:

```sh
python -m pip install -r requirements-maps.txt
python -m pip install matplotlib==3.11.0
python tooling/prepare_map_replay.py --overviews inputs/overviews --figure 5
```

This reads the unchanged `SouthAmerica_2026Q1_TVContrast_300m.tif`, restores its
boundary and acceptance record, and recreates the original PNG byte for byte.
The original coverage/display statistics also agree. Return to the standard
map environment (`requirements-maps.txt`, Matplotlib 3.10.8) for the curves,
complete Figure 5 and Figure 6:

```sh
python src/figure5_crop_timeseries.py --out reproduced/figure5_curves --extra-series experiments/figure5-layout-20261123/annual_crops_20261125/results --natural-series experiments/figure5-eight-classes-20261125 --split-classes
python src/figure5_product_layout.py --out reproduced/figure5 --crop-dir reproduced/figure5_curves --source-component inputs/ecuador/component_01_Ecuador_mainland_DESC_2026Jan --coastline-scale 110m
python tooling/prepare_map_replay.py --overviews inputs/overviews --figure 6
python src/plot_figure9_eight_sites_polar.py --seven-regions --tick-step 1.5 --out reproduced/figure6
```

`prepare_map_replay.py` checks TIFF sizes and SHA256 values, extracts the needed
boundary/receipt members, and records input/output hashes in
`map_preparation_figure5.json` or `map_preparation_figure6.json`. The Figure 6
route converts the seven adopted RGBA overviews at their retained dimensions;
these are display colours, not backscatter measurements. Historical Henan and
Terneysky panels remain the adopted versions.

The 2 December integration replay produced the complete Figure 6 pixel for
pixel at 144 dpi. Figure 5 map panels also match; its 6,722 statistical rows
agree within `1e-12` after normalizing `Alpine vegetation` to the display label
`Alpine plant`. The complete Figure 5 retains small differences confined to its four curve
legends (4,376 pixels at 144 dpi) and is not claimed to be pixel-identical.

## Figure 9: case summary

Use `tooling/reproduce_figure9_case.py` to recompute the adopted 17MQV VV /
Native forest / A18+A120 case from published monthly arrays. This route does
not need the unpublished reference-summary table. The heatmap itself uses
the smaller public display CSV; its command is in [Paper reproduction](PAPER_REPRODUCTION.md).

In addition to the source-data ZIP above, extract
`S1GRiTS_17MQV_experimental_data_20261129_part02.zip` through `part05.zip`
from science record 24622165 into the same analysis tree. They contain the
64 required VV `monthly.npz` files, totaling 23.70 GB. The source-data ZIP
supplies `contract.json` and the member/support summary tables. Save the
record's public `SOURCE_DATA_MANIFEST.csv` in `downloads/`.

The tested computation environment is Python 3.12.13 on Linux with NumPy
2.5.1 and Pandas 3.0.3. In a separate Python 3.12 environment, run from the
analysis directory:

```sh
python -m pip install numpy==2.5.1 pandas==3.0.3
python tooling/reproduce_figure9_case.py --source experiments/q2-track-organization-20261127/final_results/17MQV --manifest downloads/SOURCE_DATA_MANIFEST.csv --out reproduced/figure9_case_monthly
```

Use a new output directory. The entry verifies all 67 input sizes and SHA256
values against the public manifest, then calls the frozen annual-comparison
implementation. It writes `reference_member_summary.csv` (four rows),
`class_support_summary.csv` (18 rows), `case/case_summary.csv` (three series),
`case/case_metrics.json` and `acceptance.json`.

On 2 December, all 64 blocks passed using retained files whose bytes matched
the public manifest. The reference and case CSV values matched the original
adopted tables after parsing; all support counts matched exactly, including
367,932 spatial pixels over 2017–2025. Paired-change metrics passed absolute
and relative tolerance `1e-11`. A preceding 6,715-pixel block check also matched
all 15 retained annual arrays exactly, including NaNs.

This validates the original case from monthly arrays. The run did not download
original SAR or repeat the earlier extraction, and it introduces no new Q2
scientific version. Three small tests also cover annual values, support-table
columns and the public manifest's UTF-8 BOM.

The earlier retained-summary command remains available when the local
`experiments/q2-reference-scale-20261129/results/reference_member_summary.csv`
is present:

```sh
python src/q2_track_organization_case.py --reference experiments/q2-reference-scale-20261129/results/reference_member_summary.csv --support experiments/q2-track-organization-20261127/final_results/17MQV/class_support_summary.csv --out reproduced/figure9_case
```
