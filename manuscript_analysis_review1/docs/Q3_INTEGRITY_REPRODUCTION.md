# Q3 performance and 30 m mapping-integrity evidence

This release freezes the results used by the manuscript on 28 November 2026. Code belongs to this repository; source inventories, numerical tables, configurations and execution evidence belong to the accompanying Zenodo data archive. Extract the data archive beside this repository's `src/` and `tooling/` directories so that its `experiments/` paths are preserved. Run aggregation commands in a working copy: the historical scripts regenerate CSV/JSON files.

## Manuscript-to-data mapping

| Manuscript item | Final numerical source | Original evidence |
|---|---|---|
| `tab:q3_monthly_download`, non-RTC rows | `experiments/q3-delivery-total-20261127/summary.csv`, together with `q3-17mpu-2026h1-20261120/download_2026jan/closeout_20261122/final_sdk5/repetitions.csv` | 33 completed provider/client repetitions; original receipts, source-identity checks and software versions are retained in `experiments/manuscript-data-release-20261128/remote_evidence/q3/` |
| Same table, both RTC client rows | `experiments/q3-rtc-client-comparison-20261127/retest_20261128/summary_delivery.csv` and `repetitions.csv` | `evidence/{S1_download,ASF}_01..03/receipt.json` and `download_assets.json`; the failed ASF attempt is retained separately |
| `tab:q3_cube_performance` | `experiments/q3-cube-comparison-20261128/evidence/{construction_update.csv,queries.csv,table7_values.json}` | Six routes, 18 construction/update acceptances, 648 query records; frozen run inputs, original receipts and environments in `frozen_run/` |
| `tab:grid_mapping_integrity` | `experiments/warp-integrity-20261124-a/supplement_table_source.csv` and `results_by_polarization.csv` | `evidence/prealigned_default/` and `evidence/prealigned_exact/`; direct-block checks are retained as supporting evidence |
| `tab:q3_download_config` | Frozen client configurations plus `software`/`versions` fields in the corresponding original receipts | `download_2026jan/`, RTC `deployment/`, and the SDK5 frozen configuration/implementation |

The final download table combines the non-RTC batch with the adopted reverse-order RTC retest. Download `S1GRiTS_Q3_RTC_retest_evidence_20261129.zip` from record 24622165. The final RTC rows round to S1-GRiTS 6.12 min and ASF 6.15 min; the earlier 6.45/5.22-minute batch is historical. Use the explicit retest output path below. There is no single generator for the joined table.

## Recompute published statistics without downloading imagery

From the extracted `manuscript_analysis_review1/` directory, run the two existing standard-library aggregators:

```sh
python tooling/diagnostics/q3-delivery-total-20261127/recompute.py
python tooling/diagnostics/q3-rtc-client-comparison-20261127/recompute.py --output experiments/q3-rtc-client-comparison-20261127/retest_20261128
```

Download statistics use three completed repetitions per client, with arithmetic means and sample standard deviations. Delivery time excludes separately timed research validation. The RTC aggregator independently checks the 740-file manifest, 148 product identities, nine events and per-file receipt hashes before aggregation. Failures and restart delays are disclosed separately; they are not silently turned into completed runs.

For the final cube statistics, first extract the additional
`S1GRiTS_Q3_six_cube_evidence_20261128.zip` into this directory. Then run:

```sh
python tooling/diagnostics/q3-cube-comparison-20261128/update_table7.py --data-only
```

This recomputes every Table 7 metric from the original CSV records without
requiring the private manuscript or downloading imagery. It writes
`evidence/table7_values.json`. Expected build medians, in the order S1-GRiTS,
odc-stac, stackstac, xcube, ODC Core, gdalcubes, are 297.06, 794.34, 784.68,
872.90, 919.74, and 1837.21 s; update medians are 51.10, 132.01, 129.41,
141.53, 155.86, and 303.97 s. All displayed values were independently
reproduced by executing this command on an extracted release copy.

Memory is the maximum sampled build process-tree peak in GiB. Query times
use the median of three first-read totals, each summed over six acquisition
groups without clearing OS caches. Update savings use the median of the
three paired `1 - update / build` ratios. The previous two-route sources
remain in the main archive as historical evidence; they are not the current
Table 7. Frozen source-file checks and post-run output validation lie outside
the recorded construction/update intervals.

The repository's current mapping-integrity aggregator provides a numerical-only entry. Use this updated script after extracting the published evidence:

```sh
python tooling/diagnostics/warp-integrity-20261124-a/summarize.py --data-only
```

This regenerates the numerical CSV/JSON/report outputs in the working copy without reading or editing TeX. Both CSVs matched the published archive byte for byte in the 30 November replay. It does not recompute raster pixels. Keep the approximate-transform result (20/36 cases passed) separate from exact transformation (36/36 passed); the retained contracts and per-grid records cover both. The older script inside the frozen code ZIP has no `--data-only` option; preserve that archive and use the repository copy for this command.

## Repeat full experiments

The original inputs comprise 905 RTC products for the cube experiment, and 73 unique products for mapping integrity. Their inventories, identity hashes, grid contracts and retained source URLs are provided. Full source imagery, GRD/SAFE payloads and timing-run output cubes are not duplicated in this evidence archive. Obtain the named inputs from their upstream providers, with the required provider accounts, before repeating full calculations.

Historical configuration files retain their original absolute server paths. They are provenance records, not portable defaults. Create an execution copy and explicitly remap input files and output roots; preserve the source identities, group definitions and recorded parameters. Do not rewrite the archived receipts or claim that changed path/configuration hashes are the original execution fingerprint.

Frozen implementations are separated from data:

- `src/frozen/q3_core_20261118/`: exact S1 core used for Q3, verified against the original `expected_core.json`.
- `src/frozen/warp_integrity_20261124/`: exact core extracted from the original mapping-integrity source archive.
- `src/frozen/q3_grd_20261122/pinned01/`: accepted S1-GRiTS-GRD implementation; `geedim_sdk5/` contains the accepted geedim runner. Set `PYTHONPATH` to the `pinned01` directory when running that runner.
- `src/q3_rtc_benchmark.py`, `q3_rtc_cube.py`, `q3_rtc_queries.py`, `q4_rtc.py`: the frozen formal cube implementation, with its original comparison helper and tests.

For the final six-route implementation, use the exact snapshot under
`src/frozen/q3_six_20261128/`: `review/src/` contains the six loading backends
and timed worker; `core/` contains the actual S1 core; `formal.py` and
`formal_fast.py` preserve the original and resumed controllers.
`experiments/q3-cube-comparison-20261128/frozen_run/` contains the original
input contract, event groups, source checksums, Python/R environment records,
formal contract, controller handoff, and per-run receipts. The fast controller
reuses accepted seeds and changes only untimed validation; the measurement
fingerprint and controller revision are retained.

To repeat full calculations, create a new Linux run directory, copy the frozen
code and input contracts, and explicitly relocate source/output paths and the
comparison helper path. The helper is retained under
`tooling/diagnostics/q3-rtc-cube-20261121/`. Match the recorded dependencies
and eight-CPU/32 GiB budget. Do not execute the resumed controller against the
original output tree: its checkpoints and cleanup rules belong to the original
run. Full benchmark reruns require the 905 named RTC products; the release
provides their identities and checksums, not duplicate COG payloads. Offline
aggregation above is the portable, verified entry point for reproducing Table 7.

For mapping integrity, place a copy or directory link of the frozen mapping core at `<new-run>/core_src`, and copy the frozen `inputs.json` and `core_sha256.json` into that run. Resolve the frozen source paths without changing their identities. For each group index 0–5, run:

```sh
python tooling/diagnostics/warp-integrity-20261124-a/run_prealign.py /path/to/new/mapping-run --group 0
python tooling/diagnostics/warp-integrity-20261124-a/run_prealign.py /path/to/new/mapping-run --group 0 --exact
```

Use the software versions recorded in the original receipts; the cube record includes Python's environment path, Rasterio 1.5.0, Zarr 3.1.5, odc-stac 0.5.3 and odc-geo 0.5.4. This release does not claim that current dependency defaults reproduce historical behavior or that network timing is deterministic.

## Evidence identity and limits

The remote transfer receipts document 54 original acquisition-evidence hash matches and 127 frozen implementation/input hash matches. Original run logs have short local filenames to avoid Windows path-length limits; `log_transfer_receipt.json` maps them to their original remote paths. Only selected formal logs are release members; transport records also document additional files inspected during curation. No image computation was rerun to create this release.

The archived source tar and Q3 core hash list originally contained Python files only, without a LICENSE/NOTICE file. The S1-GRiTS license has now been retrieved from the original v3.0.0 tag (`902232eab9c8611db24bbc4b2c8f37f4a7206197`) and placed beside both core snapshots, with `LICENSE_SOURCE.md` distinguishing this supplement from the original execution receipts. The frozen GRD project's original `pyproject.toml` is included unchanged; it contains no declared license, and no separate upstream LICENSE/NOTICE was found. On 2026-11-28, the author confirmed ownership and selected PolyForm Noncommercial 1.0.0. LICENSE and LICENSE_SOURCE.md now accompany the GRD publication copies, separately from the original execution snapshot; see FROZEN_LICENSE_AUDIT.md.

The original network/server-load history and all retry counts were not recorded. Preserved receipts and logs support the reported completed-run statistics, not an inferred universal ordering of download clients. The release preparation does not fill these historical observations with estimates.
