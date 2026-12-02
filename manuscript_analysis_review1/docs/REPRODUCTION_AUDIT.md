# Figure and table reproduction audit

Replay checks were completed on 30 November, 1 and 2 December 2026; public attachment
names were rechecked on 2 December, following the 1 December science-manifest check against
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
| Partial scientific recalculation | Retained burst-level point observations, event-level arrays or monthly arrays | Q1 point fusion, Table 5 source-condition statistics and the original Figure 9 case; original SAR extraction and single-pass full-image comparisons were not recomputed |
| End-to-end experiment reproduction | Identified source SAR observations, processing implementation and environment | Not validated by this audit |

The appropriate availability statement is: **Selected analysis code and
experimental evidence are publicly archived. Current validation covers figure
regeneration, retained-result checks and selected statistical recalculations;
end-to-end reproduction from original SAR observations has not been verified.**

The 2 December read-only check found the same 15 attachments in science
record 24622165. Its public manifest, checksum file and README passed size/MD5
verification. No standalone Q2 archive appears in that record. The heatmap
route uses the existing published CSV and this research branch's final renderer;
it does not require a new Zenodo version. The original case-reference table
remains outside the checked public inventory, but the case can now be
recomputed from the existing public monthly arrays.

Follow-ups used the full verified source-data ZIP in separate directories.
Figure 3, Q1 figures and Table 2 needed no private input. The Figure 5/6 replay
now uses the original overview files and a prepared metadata publication copy,
plus the public Ecuador component for Figure 5. The overview candidate remains
unpublished. Figure 2 still uses local inputs. The Figure 9 case was recomputed
on Linux from retained monthly files matched to the public manifest.
[Display replay](DISPLAY_REPLAY.md) gives exact commands and the tested environments.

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
| Figure 3 | Source ZIP + repository grids and compact adopted locator/array reference | **Replayed from public inputs:** upper panels redrawn; eight frozen array hashes checked; complete adopted PDF pixel-identical at 144 dpi |
| Figure 4 | Authored processing diagram; no analysis command | Author source remains private; outside computational replay |
| Figure 5 e–h | Source ZIP's four time-series batches; `src/figure5_crop_timeseries.py` | **Replayed:** eight classes, 6,722 statistics rows, PDF/PNG/SVG generated; source-table hashes checked by the renderer. No cross-environment pixel-identity claim |
| Figure 5 a–d / complete layout | Source ZIP + public Ecuador PNG + unpublished overview candidate; `tooling/prepare_map_replay.py --figure 5`, then layout entry | **Replayed with publication candidate:** South America PNG and Ecuador panel byte-identical; coverage/display statistics and 6,722 curve rows agree; complete layout differs only in the four curve legends (4,376 pixels at 144 dpi) |
| Figure 6 | Source ZIP + unpublished overview candidate; `tooling/prepare_map_replay.py --figure 6`, then seven-region renderer | **Replayed with publication candidate:** seven adopted RGBA overview conversions match their panels; complete PDF pixel-identical at 144 dpi; candidate publication pending |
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

The Figure 9 heatmap uses the public display CSV. Its original 17MQV VV /
Native forest / A18+A120 case now has a separate verified monthly-array route,
which regenerates the reference table instead of requiring the unpublished
local copy. On 2 December, all 67 retained input files matched the public
manifest by size and SHA256. The 64 monthly files total 23.70 GB; the run used
Linux, Python 3.12.13, NumPy 2.5.1 and Pandas 3.0.3.

The four reference rows and three case rows had zero numerical difference
after CSV parsing against the adopted tables; all 18 support rows matched
exactly, including the 367,932-pixel support. Paired-change metrics passed
absolute/relative tolerance `1e-11`. An independent single-block check matched
all 15 annual arrays for 6,715 pixels exactly, including NaNs. The run used
cached files, not a fresh SAR download or a rerun of the original extraction.
The local-summary route remains optional; no new Q2 scientific version or
data publication was created.

## Remaining public input work

1. **Finish the map overview publication:** the original eight rasters and
   metadata publication copy support the tested Figure 5/6 route. They remain
   an unpublished candidate, separate from the existing public records.
2. **Resolve Figure 2 inputs:** [source-specific findings](MAP_INPUT_SOURCES.md)
   verify the JRC Amazonia selection and GADM 4.1 lineage. Full-country MAG
   inputs and hillshade acquisition/reuse details still need a public route.
3. **Retain the Figure 5 rendering qualification:** numerical and map-panel
   checks pass; the complete figure differs only in its four curve legends. Q1 pixel
   identity is verified using Matplotlib 3.11.0.

Map gaps were checked against the 5,946-entry science manifest, five inspected
ZIP member lists and the 435-entry regional manifest. The Ecuador component
was subsequently verified against its published size/MD5 and its adopted panel
extracted successfully. The science-only route still does not supply the
overview candidate or all Figure 2 inputs.

The Q1 point-fusion command now accepts `--official` for the OPERA module from
fixed commit `c5cc7403af16bb67fd14f43bf2aec15c6a422297`. Its downloaded SHA256
matches the original runtime. On 2 December, a separate replay from the
public source ZIP reproduced 386 locations, 1,300 events and 1,005 fixed pairs:
all five event/source arrays matched exactly; ten statistical outputs agreed
within absolute/relative tolerance 1e-12. All 1,560 fusion checks and 48
Q1/LOYO checks passed. The archived runtime and input hashes remained unchanged.
This extends verification to retained burst-level point observations; it
does not redo original SAR extraction or full-image mosaicking.

Fresh Windows map and Q1 environments passed installation, `pip check` and
imports on 2 December. The map environment reproduced Figure 9 at 144 dpi
and Table 2 byte for byte; the fresh Q1 environment check covered entry import
and `--help`. Full Q1 rendering was verified separately, not repeated in that
fresh environment.

Full-paper public reproduction remains pending. These results support the
individual routes above and do not change the V4.0.0 software release.
