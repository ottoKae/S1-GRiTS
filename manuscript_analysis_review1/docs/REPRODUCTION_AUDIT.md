# Figure and table reproduction audit

Checked on 30 November 2026 against the current paper numbering and public
attachment metadata for [science record 24622165](https://doi.org/10.5281/zenodo.24622165)
and [regional record 24622169](https://doi.org/10.5281/zenodo.24622169).
Commands and downloads are in [Paper reproduction](PAPER_REPRODUCTION.md).

Five cached ZIPs (code, source data, Ecuador references, RTC retest and six-route
evidence) matched the public record's sizes and MD5 checksums. Selected members
were extracted into a new directory and overlaid with the current repository
analysis code. No private manuscript, author map directory or original SAR
imagery was supplied to the replay commands. The Python 3.12 quickstart
environment was reused; this was not a new dependency installation.

## What was reproduced

Successful command execution does not by itself establish complete experiment
reproduction. The checks here have different starting points:

| Validation scope | Starting input | Checks covered here |
|---|---|---|
| Figure regeneration | Frozen display/statistics tables | Figure 9 heatmap and Figure 5 e–h curves |
| Retained-result verification or aggregation | Archived summaries, measurements and comparison records | Tables 3/4, download and cube summaries in Tables 6/7, and Supplementary Table 2 |
| Partial scientific recalculation | Retained event-level arrays after upstream burst selection/fusion | Table 5 source-condition statistics; upstream fusion and single-pass image comparisons were not recomputed |
| End-to-end experiment reproduction | Identified source SAR observations, processing implementation and environment | Not validated by this audit |

The appropriate availability statement is: **Selected analysis code and
experimental evidence are publicly archived. Current validation covers figure
regeneration, retained-result checks and selected statistical recalculations;
end-to-end reproduction from original SAR observations has not been verified.**

On 30 November 2026, both the record API and its latest-version endpoint still
identified record 24622165. Neither
`S1GRiTS_Q2_heatmap_reproducibility_20261129.zip` nor
`S1GRiTS_Q2_heatmap_reproducibility_20261129_v8.zip` appeared in that attachment
list. This status was checked online, not inferred from a local README. The
final Figure 9 renderer is public in the research branch, but its standalone
addendum and case-summary input are not thereby archived in Zenodo.

## Results

**Replayed** means the command ran and the stated output check passed at the
starting point defined above; it does not mean a full experiment was repeated.
**Source checked** means retained values or inputs were inspected, without a
new calculation from original imagery. **Pending** identifies an unverified or
incomplete public route. Authored diagrams and specification tables have no
analysis command.

| Paper item | Public input and command entry | Result |
|---|---|---|
| Figure 1 | Authored workflow diagram; no analysis command | Author source remains private; outside computational replay |
| Figure 2 | Science source/reference ZIPs; `src/plot_figure2_crop_types.py --mag2020 --mqv` with map input arguments | **Pending:** released class GeoPackages do not reproduce the original shapefile/FileGDB layout; hillshades and Natural Earth land are additional inputs |
| Figure 3 | Source ZIP warp records; `src/figure3_burst_geometry.py` | **Pending:** frozen upper-panel PDF and exact grid parquet files are not identified in the checked science inventories; the probe environment also lacks PyMuPDF |
| Figure 4 | Authored processing diagram; no analysis command | Author source remains private; outside computational replay |
| Figure 5 e–h | Source ZIP's four time-series batches; `src/figure5_crop_timeseries.py` | **Replayed:** eight classes, 6,722 statistics rows, PDF/PNG/SVG generated; source-table hashes checked by the renderer. No cross-environment pixel-identity claim |
| Figure 5 a–d / complete layout | Source ZIP, Ecuador component and continental display assets; `src/figure5_product_layout.py` | **Pending:** adopted South America PNG and layout/acceptance records are not identified in the checked science inventories; the probe environment also lacks PyMuPDF |
| Figure 6 | Regional data and adopted displays; `src/plot_figure9_eight_sites_polar.py --seven-regions --tick-step 1.5` | **Pending:** `sites.json`, adopted RGB panels and display boundaries are absent from the checked science/regional inventories. Native TIFFs are not substitutes for frozen displays |
| Figure 7 | Source ZIP / tile numerical parts; Q1 renderer with `--mpu-only` | **Pending:** receipts are present and CLI help works; embedded source/cache paths require an isolated Linux mapping. Full public-input rendering was not run |
| Figure 8 | Same Q1 inputs; Q1 renderer with `--selected-mqv` | **Pending:** same relocation and rendering check as Figure 7 |
| Figure 9 | Published v10 display CSV plus this repository's final renderer | **Replayed:** PDF/PNG/SVG generated, 108 valid cells and 12 missing cells; `ppt_layout_v8` recorded |
| Table 1 | Cited OPERA product definitions | Authored specification table; no numerical generator |
| Table 2 | Frozen archive inventories and coverage contracts | **Pending:** no standalone count-generation route verified in this audit |
| Table 3 | Source ZIP and `validate_spatial_summary.py` | **Replayed:** 22 rows, 66 means and 44 counts passed |
| Table 4 | Two `association_summary.csv` files | **Source checked:** all 20 displayed Sentinel-1A coefficients match retained values rounded to three decimals; correlations were not rerun from pixels |
| Table 5 | Retained event arrays and single-pass comparison CSV; `src/q1_source_closeout.py` | **Replayed / source checked:** source-condition, fixed-common and contribution summaries regenerated within absolute/relative tolerance 1e-12; 12 displayed within-track values and eight range endpoints agree with the paper. Single-pass image calculations were not rerun |
| Table 6 | Source ZIP plus RTC retest ZIP; two `recompute.py` entries | **Replayed:** both CSV summaries are byte-identical to the archives; the paper joins these outputs |
| Table 7 | Six-route evidence ZIP; `update_table7.py --data-only` | **Replayed:** `table7_values.json` is byte-identical to the archive |
| Supplementary Figure 1 | Q1 `--selected-mqv` output | **Pending:** same relocation and rendering check as Figure 8 |
| Supplementary Table 1 | Curated metadata definitions | Authored schema table; no numerical generator |
| Supplementary Table 2 | Source ZIP warp records; `summarize.py --data-only` | **Replayed:** both numerical CSVs are byte-identical; 20/36 approximate and 36/36 exact-transform checks reconstructed from retained records. Raster reprojection was not rerun |
| Supplementary Table 3 | Frozen client configurations and software records | Authored configuration table; no standalone generator verified |

The Figure 9 heatmap is independently reproducible through the repository and
published source-data ZIP. Its separate case-summary command additionally needs
`experiments/q2-reference-scale-20261129/results/reference_member_summary.csv`,
which is not listed in the checked science record. The locally prepared v8
addendum contains it but is not yet a public Zenodo attachment.

## Remaining public input work

1. **Study-area map:** document an adapter from released reference GeoPackages to
   the renderer, or supply the exact original layout; identify the two
   hillshades and Natural Earth land input with versions and reuse terms.
2. **Burst diagram:** supply a public upper-panel artifact or a verified command
   to reconstruct it, and identify frozen grid files. Current installed package
   grids have not been accepted as replacements for those versions.
3. **Product and regional layouts:** identify the adopted display panels, layout
   JSON and boundaries publicly. The reconstructed Henan numerical product must
   not silently replace the adopted historical panel.
4. **Q1 spatial figures:** relocate receipt/cache paths in a replay copy, preserve
   source hashes, and execute both documented rendering commands. Verify main
   and supplementary outputs separately.
5. **Table 2 and Figure 9 case text:** verify coverage-count derivation and provide
   the missing case-summary input through a public attachment.

Map gaps were checked against the 5,946-entry science manifest, five inspected
ZIP member lists and the 435-entry regional manifest. This does not establish
the contents of every continental or Ecuador native-product archive. It does
establish that the currently documented science-only map route is incomplete.

The full fusion recomputation command in the Q1 guide also needs the pinned
OPERA `mosaic_geobursts.py` module named by its archived runtime configuration.
That module is not included in this repository or the inspected science ZIPs.
The successful Table 5 check starts from retained event arrays and does not
claim to repeat that upstream step.

Full-paper public reproduction remains pending. These results support the
individual routes above and do not change the V4.0.0 software release.
