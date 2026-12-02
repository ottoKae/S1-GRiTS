# Paths and map inputs

Publication copies of historical Linux runners use `/srv/s1grits` instead of
the author's home and disk names. These are deployment aliases, not downloaded
datasets. In an isolated Linux replay environment, mount or copy your inputs
into the listed locations before running a historical producer.

| Alias | Contents |
|---|---|
| `/srv/s1grits/analysis_runs` | Per-experiment execution trees, preserving the dated subdirectories |
| `/srv/s1grits/volumes/hddb` | Original burst archives, production repository and historical analysis outputs |
| `/srv/s1grits/volumes/hdd16` | Historical output trees and caches |
| `/srv/s1grits/volumes/hdda` | Earlier pilot archive/cache |
| `/srv/s1grits/releases` | Extracted historical published components |
| `/srv/s1grits/environments` | Historical Python environments |
| `/srv/s1grits/spill`, `/srv/s1grits/chunks` | New replay scratch storage |
| `/srv/s1grits/private/q3-downloads` | Your own CDSE configuration files; never distributed with this package |

Source and publication hashes differ where paths were changed. Original
execution contracts still describe the original run. Do not overwrite them
or describe a new run as the original execution. The Linux producer scripts
retain their original runtime requirements and resource settings.

## Portable replay

The current Q1 renderer accepts `--replay-root .`; no Linux path mapping or
receipt rewriting is needed to redraw Figures 7/8 and Supplementary Figure 1
from the published source-data ZIP. [Display replay](DISPLAY_REPLAY.md) lists
the tested commands, Table 2 entry and prepared map supplement. The aliases
above remain relevant to historical production runners.

## Map input roots

`S1GRITS_REPLAY_ROOT` selects the directory containing the restored
`experiments/` tree for the study-area, burst and regional map scripts.
It defaults to `manuscript_analysis_review1/`. `S1GRITS_GRID_DATA` selects the frozen grid directory;
it defaults to `inputs/maps/grid/` below that root. Supply the original versions
of `mgrs.parquet`, `jpl_burst_geo.parquet` and
`mgrs_burst_lookup_table.parquet`, not automatically the current package data.

Figure 2 also accepts `--display-vectors inputs/maps/study_display.gpkg`
for the prepared 12-layer geometry export. The terrain input remains separate.
The original raw-source route accepts explicit input and output locations:

```sh
python src/plot_figure2_crop_types.py --mag2020 --mqv --dataset /path/to/dataset --terrain /path/to/hillshade --land /path/to/ne_10m_land.shp --out reproduced/figure2
```

The dataset directory preserves the original Ecuador subdirectories:
country/tile boundaries, oil-palm 2020, banana registry, second-period annual
crops 2021, plantation 2025, Amazon boundary and MAG land cover 2020.
The terrain directory contains `17MPU_Esri_Hillshade_Zoom10.tif` and
`S1_GRiTS_Ecuador_Copernicus_Hillshade_Expanded.tif`. The 17MQV display also
requires its frozen terrain array, `dem_receipt.json` and tile geometry under
`experiments/`. Shapefiles need their companion files; a .shp alone is incomplete.

Figure 3 redraws its upper panels from public geometry inputs by default.
From this repository's analysis directory, run:

```sh
python src/figure3_burst_geometry.py --grid-data ../src/s1grits/data --out reproduced/figure3
```

The repository grid files match the adopted input hashes. The source-data ZIP
supplies the boundaries and warp-integrity input/header records; see
[public geometry inputs](DISPLAY_REPLAY.md#figure-3-public-geometry-inputs).
For historical layouts, `--upper-pdf PATH` can instead reuse a supplied PDF
from `experiments/figure3-geometry-20261125/tile_extent_vertical_softblue/upper/`.

The seven-region illustration reads the `inputs/` trees beneath
`figure9-five-sites-20261126`, `figure9-eight-sites-polar-20261126` and
`figure9-seven-regions-20261126`, plus the Natural Earth context in
`burst-tile-figure-20261121/inputs/`. Preserve the frozen RGB panels, extents,
Nass receipt and boundaries. The prepared supplement already uses the selected relative paths and
omits unused host paths from display metadata.
Do not alter the archived input JSON or claim new path hashes are historical.
The renderer reads these existing panels; it does not require regeneration
of full continental or regional rasters.

`maps/adopted_regional_panels.json` fixes the manuscript's seven source panels,
bounding boxes, periods and tracks using its accepted layout receipt. It also
selects the original Terneysky boundary. Later Nass/Skeena or expanded Terneysky
metadata must not override these adopted inputs. Run with `--seven-regions
--tick-step 1.5` for the adopted graticules. Context inputs for older layout
branches still need to be present, as described above.

The [data releases](../DATA_RELEASES.md) identify published inputs. The
[reproduction status](REPRODUCTION_AUDIT.md) distinguishes public routes from
map redraws requiring additional local inputs.
