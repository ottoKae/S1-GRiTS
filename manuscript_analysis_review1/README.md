# Manuscript analysis and reproduction code

**Start with [Paper reproduction](docs/PAPER_REPRODUCTION.md): downloads, environment, commands and expected results for the current figure/table numbers.**

The [figure/table audit](docs/REPRODUCTION_AUDIT.md) identifies tested replay
routes and remaining inputs, with replay and source checks through
2 December 2026. [Display replay](docs/DISPLAY_REPLAY.md) covers Table 2,
public Figure 3/Q1 inputs, the tested but unpublished map-overview candidate,
and the Figure 9 case recomputed from published monthly arrays.

This directory holds the selected code used for the revised S1-GRiTS manuscript.
Adopted plotting entries are indexed in [Figure entries](docs/FIGURE_ENTRIES.md).
Scientific input data and result tables are archived in the existing
[Zenodo records](DATA_RELEASES.md);
the private review workspace, review correspondence and superseded experiments
are not part of this code release.

| Analysis | Entry and reproduction notes |
|---|---|
| Q1 geometry, burst fusion and spatial results | [Q1/Q2 and time-series guide](docs/Q1_Q2_REPRODUCTION.md) |
| Q2 eight-class track organization, four-panel heatmap | [Q1/Q2 and time-series guide](docs/Q1_Q2_REPRODUCTION.md) |
| Figure 5 eight-class time series | [Q1/Q2 and time-series guide](docs/Q1_Q2_REPRODUCTION.md) |
| Q3 acquisition, download and cube benchmarks | [Q3 and integrity guide](docs/Q3_INTEGRITY_REPRODUCTION.md) |
| Exact nearest-neighbor grid-mapping integrity | [Q3 and integrity guide](docs/Q3_INTEGRITY_REPRODUCTION.md) |
| Continental and regional maps | [Map guide](docs/MAPS.md) |

## Directory layout

| Directory | Contents |
|---|---|
| `src/` | Figure renderers and analysis entry points |
| `tooling/` | Reproduction and verification commands, including frozen experiment helpers |
| `maps/` | Map renderers, adopted panel identities and source provenance |
| `experiments/` | Frozen experiment code; downloaded inputs are extracted alongside it |
| `tests/` | Small automated checks for the analysis code |
| `docs/` | Download, environment, command and validation guides |

Keep downloaded archives in `downloads/`, external map inputs in `inputs/`,
and new outputs in `reproduced/`. These local data and output directories are
ignored by Git. Preserve dated experiment paths: the frozen contracts and
replay commands use them.

Extract `S1GRiTS_manuscript_source_data_20261128.zip` into this directory to
restore the selected scripts' relative data paths. Check its source-data
manifest and `SHA256SUMS.txt` before use. `CODE_MANIFEST.csv` records the exact
selected code/configuration hashes; `DATA_RELEASES.md` identifies the separate
data packages. The manuscript source data and native rasters are not checked
into Git.

Use the per-experiment environment and source revision recorded in the
guides/contracts. The repository's current default version must not silently
replace a frozen historical dependency. Plotting from released tables is
separate from rerunning the full source-data extraction. Some production
scripts retain Linux-specific execution and use documented `/srv/s1grits`
deployment aliases; see [Paths and inputs](docs/PATHS_AND_INPUTS.md).
Publication copies with relocated paths have new hashes in CODE_MANIFEST;
historical contracts continue to describe the original execution.
Frozen-source license evidence is listed in
[License audit](docs/FROZEN_LICENSE_AUDIT.md). The author-owned GRD subset uses
PolyForm Noncommercial 1.0.0, matching S1-GRiTS; the added license files are
identified separately from the historical execution snapshot.

Code retains the repository license and any included upstream license notices.
The data-release license does not relicense code. No scientific results or
manuscript files are altered by this code/data separation.
