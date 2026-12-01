#!/usr/bin/env bash
set -euo pipefail
cd /srv/s1grits/analysis_runs/figure5_eight_classes_20261125
exec >>"$1.log" 2>&1
py=/srv/s1grits/environments/py312_s1grits/bin/python
case "$1" in
17MPU) archive=/srv/s1grits/analysis_runs/burst_zarr_20261116; raw=/srv/s1grits/volumes/hddb/OPERA_RTC_17MPU_burst_archive_20261116 ;;
17MQV) archive=/srv/s1grits/analysis_runs/ecuador_complex_tile_20261117/zarr; raw=/srv/s1grits/volumes/hddb/OPERA_RTC_17MQV_burst_archive_20261117 ;;
esac
date -u +%FT%TZ
"$py" -u code/figure5_burst_samples.py --archive "$archive" --raw "$raw" --q1-code /srv/s1grits/analysis_runs/q1_native_full_20261117/code --tile "$1" --points "$1/sample_pixels.csv" --out "$1/results" --workers 4 --sample-policy 'All qualifying MAG2020 polygon representative pixels; see sampling_receipt.json; fixed reference patches, no temporal class-stability claim'
"$py" -u code/figure5_verify_native_series.py --out "$1/results" --points "$1/sample_pixels.csv" --raw "$raw"
date -u +%FT%TZ
