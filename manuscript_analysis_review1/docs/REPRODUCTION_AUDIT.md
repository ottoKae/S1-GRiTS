# Figure and table reproduction status

Status verified through 2 December 2026. Downloads, environments and commands
are in [Paper reproduction](PAPER_REPRODUCTION.md) and [Display replay](DISPLAY_REPLAY.md).

## Verification scope

| Validation scope | Starting input | Checks covered here |
|---|---|---|
| Figure regeneration | Frozen display/statistics tables | Figure 9 heatmap and Figure 5 e–h curves |
| Retained-result verification or aggregation | Archived summaries, measurements and comparison records | Tables 3/4, download and cube summaries in Tables 6/7, and Supplementary Table 2 |
| Partial scientific recalculation | Retained burst-level point observations, event-level arrays or monthly arrays | Q1 point fusion, Table 5 source-condition statistics and the original Figure 9 case; original SAR extraction and single-pass full-image comparisons were not recomputed |
| End-to-end experiment reproduction | Identified source SAR observations, processing implementation and environment | Not validated by this audit |


Selected figures, retained results and statistical calculations have verified
replay routes. Full-paper reproduction from original SAR observations has not
been verified.

## Results

**Replayed** means the stated calculation and output check passed from the
listed inputs. **Source checked** means retained values were checked without
rerunning their original image computation. Locally supplied map inputs are
identified separately from public-input routes.

| Paper item | Public input and command entry | Result |
|---|---|---|
| Figure 1 | Authored workflow diagram; no analysis command | Author source remains private; outside computational replay |
| Figure 2 | Source ZIP + prepared 12-layer display GeoPackage and hillshades | **Replayed with local supplement:** exact geometry round-trip and adopted PDF pixel identity at 144 dpi; additional inputs not publicly supplied |
| Figure 3 | Source ZIP + repository grids and compact adopted locator/array reference | **Replayed from public inputs:** upper panels redrawn; eight frozen array hashes checked; complete adopted PDF pixel-identical at 144 dpi |
| Figure 4 | Authored processing diagram; no analysis command | Author source remains private; outside computational replay |
| Figure 5 e–h | Source ZIP's four time-series batches; `src/figure5_crop_timeseries.py` | **Replayed:** eight classes, 6,722 statistics rows, PDF/PNG/SVG generated; source-table hashes checked by the renderer. No cross-environment pixel-identity claim |
| Figure 5 a–d / complete layout | Source ZIP + public Ecuador PNG + unpublished overview candidate; `tooling/prepare_map_replay.py --figure 5`, then layout entry | **Replayed with unpublished inputs:** South America PNG and Ecuador panel byte-identical; coverage/display statistics and 6,722 curve rows agree; complete layout differs only in the four curve legends (4,376 pixels at 144 dpi) |
| Figure 6 | Source ZIP + unpublished overview candidate; `tooling/prepare_map_replay.py --figure 6`, then seven-region renderer | **Replayed with unpublished inputs:** seven adopted RGBA overview conversions match their panels; complete PDF pixel-identical at 144 dpi; overview inputs are not publicly supplied |
| Figure 7 | Public source ZIP + current Q1 renderer with `--replay-root . --mpu-only` | **Replayed:** source/hash, summary and support checks pass; Matplotlib 3.11.0 output pixel-identical at 144 dpi |
| Figure 8 | Public source ZIP + current Q1 renderer with `--replay-root . --selected-mqv` | **Replayed:** source/hash, summary and support checks pass; Matplotlib 3.11.0 output pixel-identical at 144 dpi |
| Figure 9 | Published v10 display CSV plus this repository's final renderer | **Replayed:** PDF/PNG/SVG generated, 108 valid cells and 12 missing cells; `ppt_layout_v8` recorded |
| Figure 9 original case | Source ZIP + 17MQV numerical parts 02–05; `tooling/reproduce_figure9_case.py` | **Recomputed from monthly arrays:** all 64 blocks and three metadata/table inputs match the public manifest; four reference rows, 18 support rows and three case rows match the original adopted case |
| Table 1 | Cited OPERA product definitions | Authored specification table; no numerical generator |
| Table 2 | Public source ZIP; `tooling/reproduce_table2.py` | **Replayed:** six burst-footprint counts, 24 platform counts, six totals and two tile date ranges match the paper |
| Table 3 | Source ZIP and `validate_spatial_summary.py` | **Replayed:** 22 rows, 66 means and 44 counts passed |
| Table 4 | Two `association_summary.csv` files | **Source checked:** all 20 displayed Sentinel-1A coefficients match retained values rounded to three decimals; correlations were not rerun from pixels |
| Table 5 | Retained burst-point observations, event arrays and single-pass comparison CSV; `src/explore_q1_fusion.py`, `src/q1_source_closeout.py` | **Replayed / source checked:** point fusion reproduces all five event/source arrays exactly; ten statistical outputs agree within 1e-12. Source-condition, fixed-common and contribution summaries also reproduce within 1e-12; 12 displayed within-track values and eight range endpoints agree. Single-pass image calculations were not rerun |
| Table 6 | Source ZIP plus RTC retest ZIP; two `recompute.py` entries | **Replayed:** both CSV summaries are byte-identical to the archives; the paper joins these outputs |
| Table 7 | Six-route evidence ZIP; `update_table7.py --data-only` | **Replayed:** `table7_values.json` is byte-identical to the archive |
| Supplementary Figure 1 | Public source ZIP; Q1 `--replay-root . --selected-mqv` | **Replayed:** generated alongside Figure 8; Matplotlib 3.11.0 output pixel-identical at 144 dpi |
| Supplementary Table 1 | Curated metadata definitions | Authored schema table; no numerical generator |
| Supplementary Table 2 | Source ZIP warp records; `summarize.py --data-only` | **Replayed:** both numerical CSVs are byte-identical; 20/36 approximate and 36/36 exact-transform checks reconstructed from retained records. Raster reprojection was not rerun |
| Supplementary Table 3 | Frozen client configurations and software records | Authored configuration table; no standalone generator verified |


Figure 2 still needs additional map inputs, and the Figure 5/6 overview bundle
is not publicly available. [Map input sources](MAP_INPUT_SOURCES.md) describes
acquisition and reuse requirements. Figure 5's complete layout retains the
curve-legend differences reported above.
