# Figure and table reproduction audit

Replay checks were completed on 30 November and 1 December 2026; public attachment
names and the science manifest were rechecked on 1 December against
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

The 1 December read-only check found the same 15 attachments in science
record 24622165. Its public manifest, checksum file and README passed size/MD5
verification. No standalone Q2 archive appears in that record. The heatmap
route uses the existing published CSV and this research branch's final renderer;
it does not require a new Zenodo version. The separate case-summary input
remains outside the checked public inventory.

A follow-up used the full verified source-data ZIP and a prepared display
supplement in a separate directory. Q1 figures and Table 2 needed no private
input. Map layouts and the Figure 9 case used the supplement, whose public
availability is not established. [Display replay](DISPLAY_REPLAY.md) gives exact
commands and the tested Python 3.14 environment.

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
| Figure 2 | Source ZIP + prepared 12-layer display GeoPackage and hillshades | **Replayed with local supplement:** exact geometry round-trip and adopted PDF pixel identity at 144 dpi; additional inputs not publicly supplied |
| Figure 3 | Source ZIP + prepared frozen upper PDF, grid and mask inputs | **Replayed with local supplement:** adopted PDF pixel-identical at 144 dpi |
| Figure 4 | Authored processing diagram; no analysis command | Author source remains private; outside computational replay |
| Figure 5 e–h | Source ZIP's four time-series batches; `src/figure5_crop_timeseries.py` | **Replayed:** eight classes, 6,722 statistics rows, PDF/PNG/SVG generated; source-table hashes checked by the renderer. No cross-environment pixel-identity claim |
| Figure 5 a–d / complete layout | Source ZIP + prepared adopted display assets; `src/figure5_product_layout.py` | **Replayed with local supplement:** maps pixel-identical; 6,722 statistical rows agree within 1e-12 after class-label normalization; complete layout has legend differences |
| Figure 6 | Source ZIP + prepared adopted RGB panels, boundaries and layout JSON | **Replayed with local supplement:** adopted seven-panel PDF pixel-identical at 144 dpi |
| Figure 7 | Public source ZIP + current Q1 renderer with `--replay-root . --mpu-only` | **Replayed:** source/hash, summary and support checks pass; Matplotlib 3.11.0 output pixel-identical at 144 dpi |
| Figure 8 | Public source ZIP + current Q1 renderer with `--replay-root . --selected-mqv` | **Replayed:** source/hash, summary and support checks pass; Matplotlib 3.11.0 output pixel-identical at 144 dpi |
| Figure 9 | Published v10 display CSV plus this repository's final renderer | **Replayed:** PDF/PNG/SVG generated, 108 valid cells and 12 missing cells; `ppt_layout_v8` recorded |
| Table 1 | Cited OPERA product definitions | Authored specification table; no numerical generator |
| Table 2 | Public source ZIP; `tooling/reproduce_table2.py` | **Replayed:** six burst-footprint counts, 24 platform counts, six totals and two tile date ranges match the paper |
| Table 3 | Source ZIP and `validate_spatial_summary.py` | **Replayed:** 22 rows, 66 means and 44 counts passed |
| Table 4 | Two `association_summary.csv` files | **Source checked:** all 20 displayed Sentinel-1A coefficients match retained values rounded to three decimals; correlations were not rerun from pixels |
| Table 5 | Retained event arrays and single-pass comparison CSV; `src/q1_source_closeout.py` | **Replayed / source checked:** source-condition, fixed-common and contribution summaries regenerated within absolute/relative tolerance 1e-12; 12 displayed within-track values and eight range endpoints agree with the paper. Single-pass image calculations were not rerun |
| Table 6 | Source ZIP plus RTC retest ZIP; two `recompute.py` entries | **Replayed:** both CSV summaries are byte-identical to the archives; the paper joins these outputs |
| Table 7 | Six-route evidence ZIP; `update_table7.py --data-only` | **Replayed:** `table7_values.json` is byte-identical to the archive |
| Supplementary Figure 1 | Public source ZIP; Q1 `--replay-root . --selected-mqv` | **Replayed:** generated alongside Figure 8; Matplotlib 3.11.0 output pixel-identical at 144 dpi |
| Supplementary Table 1 | Curated metadata definitions | Authored schema table; no numerical generator |
| Supplementary Table 2 | Source ZIP warp records; `summarize.py --data-only` | **Replayed:** both numerical CSVs are byte-identical; 20/36 approximate and 36/36 exact-transform checks reconstructed from retained records. Raster reprojection was not rerun |
| Supplementary Table 3 | Frozen client configurations and software records | Authored configuration table; no standalone generator verified |

The Figure 9 heatmap is independently reproducible through the repository and
published source-data ZIP. Its separate case-summary command additionally needs
`experiments/q2-reference-scale-20261129/results/reference_member_summary.csv`,
which is not listed in the checked science record. The locally prepared v8
addendum contains it but is not yet a public Zenodo attachment. The prepared
display supplement now also contains this input: its three case rows and
paired-change metrics were recomputed within tolerance 1e-12, and input hashes
match the frozen case receipt. Both commands also passed from a fresh
standalone extraction of the unchanged v8 addendum, independently of all map
inputs. This is retained-summary recalculation, not publication.

## Remaining public input work

1. **Resolve map acquisition details:** retain official provider links and
   identify the exact selected inputs. [Source-specific findings](MAP_INPUT_SOURCES.md)
   now verify the JRC Amazonia selection and GADM 4.1 lineage; hillshade
   generation and remaining dataset identities still need records. No new data release is part
   of the current documentation closeout.
2. **Keep the case-summary gap explicit:** the Figure 9 heatmap works from
   existing public data; its separate case-summary command requires a retained
   input not found in the checked public inventory. Do not label that command
   public-only or replace its frozen table with newly calculated values.
3. **Retain the Figure 5 display qualification:** numerical and map-panel
   checks pass, but the full layout has small legend-rendering differences.
   Q1 pixel identity is verified using Matplotlib 3.11.0.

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
