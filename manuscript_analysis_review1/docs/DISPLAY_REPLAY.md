# Map displays, Q1 spatial figures and Table 2

These commands were run on 30 November 2026 in a separate directory containing
the released source-data archive and the current research code. They render
retained inputs and summarize archived product identities; they do not rerun
SAR production.

## Inputs and environment

Use the current `manuscript_analysis_review1/` code tree and extract
`S1GRiTS_manuscript_source_data_20261128.zip` from
[Zenodo 24622165](https://doi.org/10.5281/zenodo.24622165) into it. Its top-level
`experiments/` directory must sit beside `src/` and `tooling/`.

**Table 2 and the Q1 spatial figures use these public inputs directly.** The
map layouts and Figure 9 case summary were tested with additional local
inputs, kept in `S1GRiTS_display_replay_inputs_20261130.zip` for audit purposes.
That ZIP is **not a public download**. It contains selected map geometries,
hillshades, frozen display panels, grids and the case-summary table. Its
manifest records payload hashes and transformations; original archives and
execution receipts remain unchanged. [Input sources](MAP_INPUT_SOURCES.md)
lists provider references and unresolved acquisition details.

Run the public Table 2 and Q1 commands below from the analysis directory.
The map and case commands document the local checks; they require the additional
inputs described in their sections. The tested display environment is
Python 3.14.2 on Windows, with Arial available for Figure 9:

```sh
python -m pip install -r requirements-maps.txt
```

The dependency versions describe the environment used for these checks; a
fresh installation on other operating systems has not been tested. Table 2
uses only the Python standard library.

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

## Map layouts: additional local inputs required

```sh
python src/plot_figure2_crop_types.py --display-vectors inputs/maps/study_display.gpkg --terrain inputs/maps/terrain --mag2020 --mqv --out reproduced/figure2
python src/figure3_burst_geometry.py --out reproduced/figure3
python src/figure5_crop_timeseries.py --out reproduced/figure5_curves --extra-series experiments/figure5-layout-20261123/annual_crops_20261125/results --natural-series experiments/figure5-eight-classes-20261125 --split-classes
python src/figure5_product_layout.py --out reproduced/figure5 --crop-dir reproduced/figure5_curves --source-component inputs/maps/ecuador_component --coastline-scale 110m
python src/plot_figure9_eight_sites_polar.py --seven-regions --tick-step 1.5 --out reproduced/figure6
```

The Figure 2 GeoPackage contains 12 selected display layers. Export preserved
their feature order and geometries exactly; all layers passed an exact geometry
round-trip check. The original raw-vector CLI remains available. The package
retains the adopted regional panels, including historical Henan and Terneysky,
without substituting later reconstructions or expanded-region trials.

Figures 2, 3 and 6 match the adopted PDFs pixel for pixel when rasterized at
144 dpi. Figure 5 map panels also match; its 6,722 statistical rows agree within
`1e-12` after normalizing the retained label `Alpine vegetation` to the current
display label `Alpine plant`. The complete Figure 5 has legend-layout
differences and is not claimed to be pixel-identical.

## Figure 9: case summary

This is a separate, locally verified route. The required
`experiments/q2-reference-scale-20261129/results/reference_member_summary.csv`
is absent from the checked public science manifest and inspected ZIP member lists.
The support CSV is already in the source-data ZIP. Run this command only when
both inputs are available; it is not needed to redraw the heatmap.

```sh
python src/q2_track_organization_case.py --reference experiments/q2-reference-scale-20261129/results/reference_member_summary.csv --support experiments/q2-track-organization-20261127/final_results/17MQV/class_support_summary.csv --out reproduced/figure9_case
```

`case_summary.csv` and `case_metrics.json` reproduce the retained 17MQV native
forest VV example for 2017–2025, including its 367,932-pixel spatial support.
The three summary rows and paired-change metrics agree within `1e-12`; input
hashes match the original case receipt. Local standalone-bundle checks also
passed, but those bundles are not public attachments. This recalculates a case
from retained summary tables, not from original observations. The heatmap itself uses the
already-public display CSV; its command is in [Paper reproduction](PAPER_REPRODUCTION.md).
