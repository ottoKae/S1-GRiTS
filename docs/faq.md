[← Back to README](../README.md)

# FAQ

## Choosing products

**Should I produce scenes or monthly composites?**

Use scenes when individual acquisition dates matter, and monthly composites for
monthly summaries. Both use `s1grits process_scenes` with `workflow: scenes`:

| Output | `processing.monthly.enabled` | `processing.monthly.only` |
| --- | --- | --- |
| Scenes | `false` | `false` |
| Scenes and monthly | `true` | `false` |
| Monthly only | `true` | `true` |

Choose `processing.monthly.composite_method: mean` or `median` for the desired
linear-power statistic. See the [configuration reference](configuration.md).

**What are static layers for?**

They provide incidence angles, layover/shadow classes, number of looks and RTC
area normalization factors alongside dynamic backscatter. Paired static layers
use the same track and grid and remain two-dimensional. See
[static production and reading](workflows.md#static-alignment).

**Why keep directions and tracks separate?**

Different viewing geometries can produce different backscatter responses. The
production pipeline groups bursts from the same acquisition and writes separate
stores for each tile, direction, track and product variant. Time layers in one
store share a grid; changing burst coverage is retained in provenance.

Run separate YAML configurations to produce ASCENDING and DESCENDING data.
Compare or combine them only with an explicit analysis rule. The
[multi-track monthly tool](multitrack_monthly.md) combines compatible products
within the same direction; it does not automatically mix opposite directions.

**Does grid alignment mean values are never resampled?**

Aligned sources with the same CRS and pixel spacing can be copied directly.
Other mappings use reprojection: the default 30 m route uses exact coordinate
transformation and nearest-neighbour sampling, and 10 m continuous products use
bilinear sampling. These are RTC intensity products. See the
[spatial mapping rules](target-grid-resampling-v1.md).

**What is the difference between Zarr and COG?**

Zarr is the primary time-series store, supporting spatial and temporal slicing
and compatible incremental updates. COG is an optional GeoTIFF export for a
single timestep, useful in GIS software and for sharing. Keep the Zarr store and
its Catalog/provenance when retaining the full Cube; a COG alone does not contain
all of that information.

## Features and monthly analysis

**Can I add features to a Cube I already have?**

Use [`derive_cube`](cube_derivatives.md) to read the selected existing Cube and
write a separate product. Changing production feature flags cannot add variables
to an existing production store; choose a new output root for that configuration.

For new production, `processing.features_glcm: true` adds eight texture variables.
The basic VV/VH pair plus GLCM gives ten variables; enabling Ratio and RVI as well
gives twelve. The `features_ratio` and `features_rvi` flags are independent.

**What do Ratio and RVI mean?**

They are calculated from linear power:

- `Ratio = VH / VV`.
- `RVI = 4 * VH / (VV + VH)`, the dual-polarization RVI proxy.

Thus `RVI = 4 * Ratio / (1 + Ratio)`. Use the stored units and processing history
when comparing products; an index is not itself a calibrated vegetation estimate.

**Can I make monthlies without downloading the bursts again?**

Yes. Select a saved single-track scenes item and use the existing-Cube tool:

```sh
s1grits derive_cube --catalog-root ./output --item-id ITEM_ID --output ./monthly-mean --start 2026-01-01 --end 2026-03-31T23:59:59Z --window 0 0 4 4 --filter none --monthly mean
```

Replace the item and interval with those selected from your Cube. The example
writes a 4-by-4 window to a new output directory. The
[local tutorial](getting_started_existing_cube_ZH.md) supplies runnable inputs and
expected values. `n_obs` counts contributing valid parent observations, not bursts.

## Reading and querying

**How do I open the product I want?**

Inspect the Catalog, choose an item ID, and let Resolver locate its Zarr store,
group or virtual definition:

```python
from s1grits.resolver import CubeResolver

cube = CubeResolver("./output")
print(cube.catalog[["item_id", "tile_id", "product_type", "flight_direction", "track"]])
record = cube.catalog.loc[cube.catalog.item_id.eq("ITEM_ID")].iloc[0]
with cube.open(record) as ds:
    print(ds.sizes)
    print(ds["VV_dB"].isel(x=0, y=0).to_dataframe())
```

Use the selected item ID in place of `ITEM_ID`. See the
[Python API](python_api.md) and [examples](examples.md).

**How do I find a tile or monthly product?**

```python
from s1grits.resolver import CubeResolver

cube = CubeResolver("./output")
selected = cube.catalog.loc[
    cube.catalog.tile_id.eq("17MPV")
    & cube.catalog.flight_direction.eq("ASCENDING")
    & cube.catalog.product_type.eq("smonthly")
]
print(selected[["item_id", "track", "processing_signature"]])
```

New production monthlies use `smonthly`; historical standalone monthlies can use
`monthly`. A Catalog row can reference a multi-date store. After selecting the
item, use its internal `time` coordinate to select dates and its masks/counts to
inspect coverage.

**Is a production directory already a STAC catalog?**

Production creates a hierarchical product directory with Parquet catalogs and
metadata. Export STAC explicitly with `s1grits catalog resync --output-dir ./output`.
This defaults to GeoParquet; add `--stac-format json` for individual JSON Items.
See [output structure](outputs.md).

## Troubleshooting

**A command is missing, or Python imports the wrong installation.**

Activate the intended environment and check:

```sh
python -c "import s1grits; print(s1grits.__version__); print(s1grits.__file__)"
python -m s1grits --help
```

Use the matching [installation instructions](installation.md). For a missing
PROJ data directory, first check environment activation and the interpreter path.

**What does `memory.max_failed_ratio` control?**

It limits network failures remaining after retries, relative to downloadable
sources. The default `0.0` permits none; `0.1` permits up to 10%. Sources returning
404 are classified separately. This is not the acquisition completeness rule:
`processing.incomplete_acquisition` controls interior gaps in an acquisition.
Check failed source IDs and retry/network settings before changing either policy.

**How do I continue an interrupted job?**

Use the same compatible production YAML and output root. Run `doctor` to inspect
the environment and stores, then rerun `process_scenes`. If optional production
provenance is enabled, follow its [recovery guide](PROVENANCE_WORKFLOW_ZH.md).

For a completed dataset whose catalog needs inspection or rebuilding:

```sh
s1grits catalog doctor --output-dir ./output
s1grits catalog resync --output-dir ./output
s1grits catalog inspect --output-dir ./output
```

Resync writes metadata and exports STAC; it does not recover incomplete pixel
writes or resolve a pending production transaction.

**What should I include in an issue?**

Include the software version, command, a small reproducible configuration and the
relevant error. Remove credentials, private paths and signed URL parameters from
shared copies of logs and configurations.
