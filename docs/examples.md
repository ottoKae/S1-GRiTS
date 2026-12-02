[Back to README](../README.md) | [Documentation](README.md) | [Python API](python_api.md)

# Examples: read, derive and inspect a Cube

This walkthrough uses a four-date, 4x5-pixel synthetic Cube. It runs locally, with no imagery download. Install the repository checkout using the [installation guide](installation.md), then run commands from the repository root. Run the Python blocks in order in one Python session or notebook.

## 1. Create the input

```sh
python tools/create_demo_cube.py --output demo-run/input
```

If you already created this input in the README walkthrough, start at step 2. The generator creates a new directory; use a different run directory for a fresh repeat.

The sample's item ID is `demo-scenes`. It contains VV/VH observations on 2026-01-01, 01-13, 01-25 and 03-01, with known missing pixels and no February observations.

## 2. Select the product and read one pixel

```python
from pathlib import Path
from s1grits.resolver import CubeResolver

run = Path("demo-run")
cube = CubeResolver(run / "input")
print(cube.catalog[["item_id", "tile_id", "product_type", "flight_direction", "track"]])
record = cube.catalog.set_index("item_id", drop=False).loc["demo-scenes"]

with cube.open(record) as ds:
    print(dict(ds.sizes))
    pixel = ds[["VV_dB", "VH_dB"]].isel(x=2, y=2).to_dataframe()
print(pixel)
```

Expected dimensions are `time=4`, `y=4`, `x=5`. At `(x=2, y=2)`, VV_dB is approximately `0`, `3.010300`, `9.542425`, `6.020600`. Zero dB is a valid observation.

For a real collection, first list the available item IDs and select the desired product, direction, track and processing variant. `cube.open(record)` resolves the selected asset without constructing a filename.

## 3. Filter Catalog records and select dates

```python
records = cube.query(
    tile_id="17MPU", product_type="scenes", direction="ASCENDING", track=18,
)
print(records[["item_id", "processing_signature"]])

with cube.open(record) as ds:
    january = ds.sel(time=slice("2026-01-01", "2026-01-31T23:59:59"))
    print(january[["VV_dB", "VH_dB"]].isel(x=2, y=2).to_dataframe())
```

The Catalog query returns one record; the January data selection returns three timestamps. A Catalog row may reference a complete time-series store, so record counts and observation counts have different meanings.

## 4. Derive a monthly product with Python

```python
from s1grits.analysis import derive_cube

output = run / "api-monthly-mean"
derived = derive_cube(
    run / "input", "demo-scenes", output,
    start="2026-01-01", end="2026-03-31T23:59:59Z",
    window=[0, 0, 5, 4], features=["ratio", "rvi"],
    spatial_filter="none", monthly="mean",
)
print(derived["item_id"])
```

This creates `demo-run/api-monthly-mean` with its own Zarr, Catalogs and `derivation.json`. The source remains unchanged. The operation computes the monthly mean in linear power, then converts back to dB and derives Ratio/RVI. Use a new output path when repeating it.

The window order is **x offset, y offset, width, height**. For monthly median, change `monthly="median"` and choose another output directory. See [all derivation options](cube_derivatives.md).

## 5. Inspect values and export a CSV

```python
import json

with CubeResolver(output).open(derived) as ds:
    monthly = ds[["VV_dB", "VH_dB", "Ratio", "RVI", "n_obs"]].isel(x=2, y=2).to_dataframe()
print(monthly)
monthly.to_csv(run / "pixel-monthly.csv", index_label="time")

receipt = json.loads((output / "derivation.json").read_text(encoding="utf-8"))
print(receipt["status"])
print(receipt["contract"]["parent_item_id"])
```

The receipt reports `complete` and parent `demo-scenes`. Expected values are:

| Month | VV_dB | Ratio | RVI | n_obs |
| --- | ---: | ---: | ---: | ---: |
| 2026-01 | 6.020600 | 0.25 | 0.8 | 3 |
| 2026-02 | NaN | NaN | NaN | 0 |
| 2026-03 | 6.020600 | 0.25 | 0.8 | 1 |

January's mean linear power is `(1 + 2 + 9) / 3 = 4`. With monthly median, its VV_dB becomes approximately `3.010300`. `n_obs` counts paired valid parent scenes; empty February remains missing rather than zero backscatter.

## 6. Plot the selected time series

```python
import matplotlib.pyplot as plt

ax = monthly[["VV_dB", "VH_dB"]].plot(marker="o", ylabel="Backscatter (dB)")
ax.set_title("Synthetic pixel: monthly mean")
ax.figure.tight_layout()
ax.figure.savefig(run / "pixel-monthly.png", dpi=150)
plt.close(ax.figure)
```

The CSV and PNG are saved beside the input and derived Cube under `demo-run/`.

## Continue with your own data

- [Virtual views](cube_views.md): save a selection or feature definition, read it on demand, then explicitly materialize it if needed.
- [Temporal interpolation](temporal_interpolation.md): fill eligible gaps while preserving observed/interpolated masks.
- [Multi-track monthly products](multitrack_monthly.md): combine compatible monthly products with explicit track contribution counts.
- [Fixed-grid mosaics](grid_mosaic.md): combine selected existing COG assets on a specified grid. The synthetic walkthrough creates Zarr products, so it is not an input to the COG mosaic example.
- [Temporal segmentation](segmentation.md) and [CUSUM](cusum.md): analyze an existing Cube using their optional backends.

For notebooks, install the checkout's `notebook` extra with `python -m pip install -e ".[notebook]"`, then launch `jupyter lab`. The [notebooks directory](../notebooks/) contains additional data-discovery, ROI, visualization and time-series examples; use the current guides above for V4 product selection and output paths.
