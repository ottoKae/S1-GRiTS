# Continental and regional maps

`maps/` preserves the accepted production and rendering snapshots, plus the
small overview renderer. Native-product archives are listed in
[Published data and code](../DATA_RELEASES.md). The overview bundle needed
by the Figure 5/6 map replay is not publicly supplied.

For a numeric or RGBA overview available locally:

```bash
python manuscript_analysis_review1/maps/render_overview.py /path/to/overview.tif /path/to/preview.png
```

The renderer needs NumPy, Pillow and rasterio. The South America overview is
300 m numerical data; the seven RGBA regional overviews are stretched displays,
not quantitative backscatter. Six regions' native numerical products and the
2,093 South America 30 m tiles are separate archives.

The South America native production contract records S1-GRiTS revision
`902232eab9c8611db24bbc4b2c8f37f4a7206197`. Scripts in `maps/south_america/`
retain their original paths and execution order. Relocate paths explicitly
before rerunning them in a new directory. Do not point a replay at an existing
production archive. The archived Q1 names in these map scripts mean **first
quarter**, not the manuscript's Q1 orbit experiment.

The seven adopted regions are Nass River, New Britain, Terneysky, Henan,
Greater Bay Area, Bavaria and Sahel. Later expanded-region trials are excluded.
Henan's 37 original numeric TIFFs have not been located. Five historical
regions lack their original burst-input identity lists; their released display
and tile provenance do not establish exact raw-to-product reproduction.

The regional record [24622169](https://doi.org/10.5281/zenodo.24622169) includes `S1GRiTS_Henan_202507_reconstructed_20261128.zip`, which supplies 37 newly reconstructed
July 2025 native-grid TIFFs and their owner-track rasters. See
[Published data and code](../DATA_RELEASES.md) and
[Henan reconstruction](../tooling/henan_reconstruction/README.md).
These products supplement the archive; they are not recovered historical
files and do not replace the manuscript's adopted Henan illustration.

The adopted map composition entries are listed in the
[figure and table index](PAPER_REPRODUCTION.md#complete-figure-and-table-index).
The [reproduction status](REPRODUCTION_AUDIT.md) identifies which display
inputs are public and which were only tested locally.
[Display replay](DISPLAY_REPLAY.md) supplies the tested commands and distinguishes
map rendering from scientific recalculation. [Input sources](MAP_INPUT_SOURCES.md)
records provider terms and the specific materials still held from redistribution.
