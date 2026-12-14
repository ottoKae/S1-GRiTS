[Back to README](../README.md) | [Documentation](README.md) | [Runnable examples](examples.md)

# Python API

Use `CubeResolver` to select and open an existing product, then call an analysis function to create an independent result. The CLI and Python interfaces use the same implementation. Installation and optional dependencies are described in the [installation guide](installation.md).

## Select and read a product

```python
from s1grits.resolver import CubeResolver

cube = CubeResolver("demo-run/input")
print(cube.catalog[["item_id", "tile_id", "product_type", "flight_direction", "track"]])
record = cube.catalog.set_index("item_id", drop=False).loc["demo-scenes"]

with cube.open(record) as ds:
    pixel = ds[["VV_dB", "VH_dB"]].isel(x=2, y=2).to_dataframe()
    print(pixel)
```

The [examples](examples.md) create this small input. For your own data, use its Catalog root and a selected `item_id`. The record identifies a product instance, including its Zarr group or virtual view where present. Opening a record returns an `xarray.Dataset`; use its named dimensions and coordinates to select data.

| Interface | Purpose |
| --- | --- |
| `CubeResolver(output_dir)` | Open a collection rooted at a directory containing `catalog.parquet`. |
| `cube.catalog` | Read complete Catalog records as a pandas DataFrame. Fields include `item_id`, `tile_id`, `product_type`, `flight_direction`, `track`, `processing_signature` and asset locators. |
| `cube.query(tile_id=None, product_type=None, direction=None, time_start=None, time_end=None, geometry_group_id=None, track=None, processing_signature=None)` | Filter Catalog records. `direction` filters the `flight_direction` column. |
| `cube.open(record, chunks=None, broadcast_static=False, reference_time=None)` | Open the asset referenced by a Series or dictionary. Static arrays remain two-dimensional unless broadcasting is requested. |

Catalog date filters act on the record's `datetime`. A record can reference a store containing many timestamps; select its internal time axis after opening:

```python
records = cube.query(tile_id="17MPU", product_type="scenes", direction="ASCENDING", track=18)
print(records[["item_id", "processing_signature"]])
with cube.open(record) as ds:
    january = ds.sel(time=slice("2026-01-01", "2026-01-31T23:59:59"))
    print(january.sizes)
```

See [paired dynamic/static reading](workflows.md#static-alignment), [virtual products](cube_views.md) and [existing-product registration](workflows.md) for those routes. Catalog row counts describe records, not per-pixel observation coverage.

## Derive a Cube

```python
from s1grits.analysis import derive_cube

result = derive_cube(
    "demo-run/input", "demo-scenes", "demo-run/api-monthly-mean",
    start="2026-01-01", end="2026-03-31T23:59:59Z",
    window=[0, 0, 5, 4],
    features=["ratio", "rvi"], spatial_filter="none", monthly="mean",
)
with CubeResolver("demo-run/api-monthly-mean").open(result) as ds:
    print(ds[["VV_dB", "Ratio", "RVI", "n_obs"]].isel(x=2, y=2).to_dataframe())
```

`derive_cube` returns the new product's Catalog record. It writes a Zarr store, Catalogs and `derivation.json` to a new output root. Dates are inclusive UTC; the window is `(x_offset, y_offset, width, height)` in the parent's grid. A sibling output, as above, leaves the parent collection unchanged. A new output nested inside the collection is also registered in that collection.

The signature is:

```text
derive_cube(catalog_root, item_id, output_root, *, start, end,
            features=("ratio", "rvi"), spatial_filter="none", monthly=None,
            window=None, chunk_size=256, interpolation=None,
            interpolation_domain=None, max_gap_days=None)
```

Monthly `mean`/`median` operates on paired valid VV/VH in linear power. Empty months contain NaN values and `n_obs=0`. Parameters, ordering and supported combinations are in the [derivation guide](cube_derivatives.md); interpolation is a [separate explicit operation](temporal_interpolation.md).

## Optional tools

These functions are exported by `s1grits.analysis`. Each linked guide gives the input contract, parameters and output fields.

| Task | Python entry | Guide |
| --- | --- | --- |
| Define, register and save a virtual product | `define_view`, `register_view`, `materialize_view` | [Views](cube_views.md) |
| Combine compatible monthly tracks | `define_multitrack_view` | [Multi-track monthly products](multitrack_monthly.md) |
| Register an existing asset | `register_product` | [Product registration](workflows.md) |
| Mosaic selected COGs on an explicit grid | `create_grid_mosaic` | [Fixed-grid mosaics](grid_mosaic.md) |
| Fit a temporal segmentation model | `analyze_segments`, `analyze_segments_batch` | [LandTrendr and CCDC adapters](segmentation.md) |
| Run the public CUSUM backend | `analyze_cusum` | [CUSUM](cusum.md) |

For scientific inter-tile mosaics, `create_grid_mosaic` takes an ordered list of item IDs, a projected CRS, resolution and bounds. It requires existing COG assets and GDAL Python bindings. Source order controls per-band first-valid priority; it is separate from intra-pass burst mosaicking and multi-track combination.

## Small analysis helpers

The following helpers operate on already selected data. Their source docstrings provide the complete signatures.

| Import | Functions and use |
| --- | --- |
| `s1grits.analysis` | `extract_pixel_timeseries`, `extract_region_timeseries`, `lonlat_to_pixel`, `compute_time_series_statistics`: [time-series helpers](../src/s1grits/analysis/timeseries.py). These helpers expect VV/VH arrays ordered `(time, y, x)`; xarray named indexing is preferable for other axis orders. |
| `s1grits.analysis` | `plot_timeseries_figure`, `plot_orbit_comparison`, `plot_monthly_preview`: [plotting](../src/s1grits/analysis/plotting.py). Select each product and spatial location before comparing observations. |
| `s1grits.analysis` | `validate_cog_file`, `validate_zarr_structure`, `check_data_integrity`: [file checks](../src/s1grits/analysis/validation.py). Their reports describe the checks performed, not scientific accuracy. |
| `s1grits.analysis` | `validate_catalog(catalog_path)`, `get_catalog_statistics(catalog_path)`: [Catalog checks and summaries](../src/s1grits/analysis/catalog.py). Both take a Parquet file path, not a DataFrame; summary counts describe Catalog records. |
| `s1grits.analysis.reporting` | [`generate_coverage_report(output_dir, tile_id=None, direction=None)`](../src/s1grits/analysis/reporting.py) counts months from dynamic Catalog dates. Read the selected Zarr time coordinate for coverage within a store. |
| `s1grits.analysis.io` | `get_zarr_info(zarr_path)`: returns `variables`, `coordinates`, `dims`, `time_steps`, `time_range`, `spatial_shape` and `attrs`. It does not return `size_mb` or `chunks`. |

For example, inspect the selected Dataset directly:

```python
with cube.open(record) as ds:
    print(dict(ds.sizes))
    print(list(ds.data_vars))
    print(ds.attrs.get("crs"))
```

## Compatibility helpers

These existing helpers remain available to older scripts. Use Catalog records and `CubeResolver` for precise selection among directions, tracks and processing variants.

- `load_zarr_dataset(tile_id, direction, output_dir="./output", output_type="auto")`: a filesystem-based convenience reader. `auto` tries scenes before monthly. Its current path search does not use `direction` to disambiguate candidates and returns the first matching store; it is unsuitable for selecting a specific V4 instance.
- `list_available_tiles(output_dir="./output")`: returns dictionaries with `tile_id`, `direction`, `path` and `output_types`. This scans supported directory layouts rather than querying all Catalog instances.
- `load_catalog(output_dir="./output")`: loads the Parquet Catalog. Use the current `tile_id` and `flight_direction` columns when filtering it directly.

The older mosaic helpers use these argument names:

```python
from s1grits.analysis import find_cog_files_for_mosaic, create_mosaic_vrt

# For an existing collection with matching COG exports:
cog_files = find_cog_files_for_mosaic(
    month="2026-01", direction="ASCENDING", output_root="output", mgrs_prefix="17M",
)
mosaic_path = create_mosaic_vrt(
    cog_files=cog_files, output_dir="analysis_results/mosaic",
    output_format="VRT", target_crs="EPSG:4326",
)
```

`find_cog_files_for_mosaic` also accepts `band="VV"`. It has no `tile_ids` or `output_dir` argument. `create_mosaic_vrt` accepts `cog_files` and an output **directory**; it has no `cog_list`, `output_path` or `direction` argument. These legacy helpers retain their own selection and mapping behavior; use [fixed-grid mosaics](grid_mosaic.md) when you need its explicit scientific contract.

For display-only normalization, import `create_display_vrt` from `s1grits.analysis.display_mosaic`. Its output is a visualization asset; keep the scientific data mosaic for analysis.

## Positive-unlabeled classification

`PUClassifier`, `pu_training_set` and `predict_proba_map` are available from `s1grits.analysis`. They fit a classifier from verified positive samples and an unlabeled background. The default estimator requires the `ml` extra. Their feature preparation and model parameters are documented in [the module](../src/s1grits/analysis/pu_learning.py).

The model's probability interpretation depends on its sampling and calibration assumptions, including selected-completely-at-random positives. Supply independently verified labels and assess the fitted model for your application.
