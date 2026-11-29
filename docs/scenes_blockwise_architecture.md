# Scenes Workflow: Blockwise Processing and Memory

The scenes writer processes mosaics, derived bands and Zarr writes in spatial
blocks. Memory use also depends on source residency, spatial filtering,
quality-control masks and the number of concurrent workers. Blockwise writing
does not impose a fixed limit on total process memory.

## Scene writing

The writer checks acquisition quality before reserving a timestep. It then
mosaics source windows using the selected intra-pass strategy, computes dB and
requested Ratio/RVI bands, clips each block and writes it to Zarr. GLCM uses a
separate halo pass (`GLCM_BLOCK_HALO=8`) to retain neighbourhood support at block
edges. COG export reads the completed store in windows; previews use downsampled
data. The blockwise scenes writer is the current production path.

Interior-hole quality control retains full-grid boolean masks. With filtering
disabled, the VV validity mask is built from source blocks without constructing
a full-grid floating-point mosaic. With filtering enabled, quality control can
reuse the acquisition mosaic prepared for the filter.

## Spatial filtering

TV-Bregman filtering operates on an acquisition's valid footprint. Filtering
independent blocks through valid data changes the result at their boundaries;
the output blocks therefore read from the prepared filtered acquisition.

`processing.despeckle.window: true` limits filtering to the valid bounding box
plus a NaN margin, then places the result back in its spatial frame. The margin
is controlled by `processing.despeckle.window_margin` (default 64 pixels).
`processing.despeckle.window: false` retains full-frame filtering. Filtering
memory still grows with the selected footprint and solver working arrays.

The footprint-window regression tests check agreement with full-frame filtering
for their tested settings and show that removing the margin changes boundary
values. This is not a guarantee for every solver parameter or arbitrary crop.

## Burst storage and reads

| Configuration | Behaviour |
| --- | --- |
| `memory.batch_spill: true` | Stores decoded burst arrays in per-process `.npy` files and reads them through memory maps. `memory.spill_dir` selects the location; the default is `{root}/.spill`. |
| `memory.windowed_burst_reads: true` | Reads requested windows from cached GeoTIFFs through `LazyBurstArray`. Requires `memory.burst_cache_dir`; otherwise the option has no effect and a warning is emitted. |

Memory maps make decoded arrays file-backed; touched pages and operating-system
caches still consume memory. Windowed reads avoid decoding an entire cached
burst for a direct-copy window. Reprojection and operations requesting a full
array can require larger reads. Source prealignment is shared by subsequent
spatial blocks.

## Choosing a memory budget

Account for all tile workers and block threads, the active burst batch, filter
working arrays, full-grid boolean quality-control masks and GDAL/I/O caches.
Increasing worker count can increase several of these costs together. Cached
sources and spill files also require disk space.

Use `memory.max_memory_gb` and the existing batch settings for the resources
available to the process. Container or scheduler limits can be lower than the
host's reported RAM. See the [configuration reference](configuration.md) for
these settings.

## Regression checks

- [Scene writer checks](../tests/test_scenes_blockwise_writer.py) cover bands,
  filtering, GLCM, clipping, COG output and quality-control skips.
- [Footprint-window checks](../tests/test_despeckle_window_equivalence.py) compare
  filtering results and exercise the required margin.
- [Lazy burst checks](../tests/test_lazy_burst.py) cover cached reads and compare
  scene output from lazy and eager sources.
