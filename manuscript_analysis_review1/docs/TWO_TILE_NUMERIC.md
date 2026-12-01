# Complete numerical data for the two experimental tiles

The numerical files are now in [record 24622165](https://doi.org/10.5281/zenodo.24622165):
`S1GRiTS_17MPU_experimental_data_20261129_part01.zip` and `part02.zip`, plus
`S1GRiTS_17MQV_experimental_data_20261129_part01.zip` through `part05.zip`.
Extract the required tile parts and the reproducibility code ZIP into one
`manuscript_analysis_review1/` directory. Replay inputs are already in the code ZIP. The former
q1_pixels/q2_17MPU/q2_17MQV groups are components of this record, not separate
records. See [published components](../DATA_RELEASES.md) for checksums and layout.

## Q1: all adopted pixel statistics

The release follows the 22 rows of the manuscript's adopted spatial-summary
source table: six tile/polarization groups for 17MPU and sixteen for 17MQV.
Each group covers all 64 blocks of its frozen grid. Original NPZ arrays retain
paired-difference metrics, annual n/S/U/Q moments and LOYO gain/support.
Sentinel-1A, 2017–2025, VV and VH, the adopted within-track nonshared phase 0,
cross-direction and same-direction cross-track comparisons are included.

Data live at `experiments/q1-final-pixel-evidence-20261128/{17MPU,17MQV}/`.
The contracts and original event/pair/block records accompany the arrays.
Unused platforms and alternative pairing families are not silently presented
as adopted results. Original full-run receipts can mention such other files;
`MEMBER_MANIFEST.csv` identifies the exact selected release membership.

These are pixel statistics, not the entire per-acquisition backscatter stack.
Annual moments exclude cross-year endpoint pairs, while all-pair metrics retain
their original support. Use the saved all-pair metrics for the manuscript
summaries instead of replacing them with sums of annual moments.

## Q2: all experimental pixel time series

Data live at
`experiments/q2-track-organization-20261127/final_results/{17MPU,17MQV}/`.
All 126 and 128 accepted polarization/block tasks are included, respectively.
Every `blocks/yB_xC_ROLE/monthly.npz` contains:

| Array | Meaning |
|---|---|
| `pixel_indices` | Flat local block indices of all included classified pixels |
| `class_code` | Frozen reference class for each included pixel |
| `monthly_db` | Track subset × 108 months × pixel; missing months remain NaN |
| `source_counts` | Single track × 108 months × pixel; original source-count semantics |

The ordering of three subsets for 17MPU and fifteen for 17MQV is in
`contract.json`. Both span January 2017 through December 2025. Mixtures were
computed from selected burst observations; do not recreate them by averaging
single-track dB values. Source identities remain in `source_plan.json` and the
companion science archive. Full-size class masks are in that science archive.

For block `(B,C)`, `width=min(512,grid_width-512*C)`, an index `i` maps to
`row=512*B+i//width`, `col=512*C+i%width`. The contract provides the CRS and
affine transform. Unclassified pixels are outside this experiment's coverage;
the files are not a claim of complete full-tile image delivery.

Annual block CSVs and final summaries are included. Per-family annual NPZs are
derived from the monthly arrays and are not duplicated in the release. Original
block receipts retain their hashes as historical execution evidence.

## Run numerical verification

From `manuscript_analysis_review1/`, use Python with NumPy and the existing frozen Q2 code:

```bash
python tooling/two_tile_numeric/verify_numeric.py --root . --out reproduced/two_tile_numeric
```

The script aggregates all adopted Q1 arrays and checks 66 means and their
eligible-pixel counts against the accepted source table. It then runs the
original Q2 annual-comparison function from the archived monthly arrays at
fixed, evenly spaced pixels in blocks `(0,0)` and `(3,3)`, for both polarizations
and every locally supported mixture. It compares the results to compact
reference values extracted from the original accepted annual arrays.

Q1 verification reads several GB of array members; the Q2 verification can
temporarily use several GB of RAM. This is an independent numerical replay of
the declared checks, not a new download or a complete repetition of Q2 at every
pixel. The saved output identifies exactly which cases were checked.

For reprocessing before the archived numerical inputs, use the frozen source
identities and the native workflows in [Q1_Q2_REPRODUCTION.md](Q1_Q2_REPRODUCTION.md).
The source data are distributed separately from code; keep extracted reference
arrays and generated outputs outside Git.
