# Published data and code

Attachment names in all five records were rechecked on 1 December 2026.
The science record's public README, checksums and source-data manifest were
also downloaded and verified against its published sizes and MD5 checksums.
Start with [Paper reproduction](docs/PAPER_REPRODUCTION.md).

| Component | DOI | Attachments |
|---|---|---|
| Experimental results and reproducibility code | [24622165](https://doi.org/10.5281/zenodo.24622165) | Code ZIP; manuscript source-data ZIP; Ecuador references; Q3 six-route and RTC retest ZIPs; two 17MPU and five 17MQV numerical ZIPs |
| Ecuador January 2026 DESC products/mosaic | [20607389](https://doi.org/10.5281/zenodo.20607389) | `component_01_Ecuador_mainland_DESC_2026Jan.zip` |
| Seven regional demonstrations | [24622169](https://doi.org/10.5281/zenodo.24622169) | `S1_GRiTS_six_regions_native30m_partial_20261128.zip`; `S1GRiTS_Henan_202507_reconstructed_20261128.zip` |
| South America native 30 m, Volume I | [24622173](https://doi.org/10.5281/zenodo.24622173) | `SouthAmerica_2026Q1_30m_part01.zip` through `part05.zip` |
| South America native 30 m, Volume II | [24632851](https://doi.org/10.5281/zenodo.24632851) | `SouthAmerica_2026Q1_30m_part06.zip` through `part10.zip` |

The former `q1_pixels`, `q2_17MPU`, `q2_17MQV` groups are consolidated in
record 24622165. Numerical files are `S1GRiTS_17MPU_experimental_data_20261129_part01.zip`
and `part02.zip`, and `S1GRiTS_17MQV_experimental_data_20261129_part01.zip` through
`part05.zip`. The code ZIP already includes their replay inputs; no separate
`replay_inputs.zip` download is needed.

Keep each record's downloaded README, checksums and inventory outside the
extracted working directory. The science record's unified SOURCE_DATA_MANIFEST
identifies each member's archive and target path; the historical manifest
inside the source-data ZIP only describes that ZIP.

Henan reconstruction belongs to record 24622169, not a separate eighth record.
It is a new reconstruction, not recovery of the historical files. It does not
replace the adopted manuscript illustration.

The Zenodo code ZIP is an immutable published snapshot. Later repository path
options and license supplements have their own CODE_MANIFEST. Preserve the
original archives and do not identify modified code as the published bytes.

For current Figure 9, use this repository's final renderer with the frozen
`experiments/q2-dotplot-compact-20261127/v10/q2_track_organization.csv` in the
published source-data ZIP. No additional Q2 archive is required to redraw the heatmap.

Local Q2 and map replay bundles are not downloads from these records. The
separate case-summary command still lacks a public input identified in
[Display replay](docs/DISPLAY_REPLAY.md); map sources are listed in
[Input sources](docs/MAP_INPUT_SOURCES.md). Existing releases remain the data
reference; this guide does not depend on a new Zenodo version.
