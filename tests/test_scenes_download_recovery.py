"""Exercise batch failure, resume and worker dispatch with tiny local RTC rasters."""
from argparse import Namespace
import concurrent.futures
from functools import partial
import json
import logging
import multiprocessing

import numpy as np
import pandas as pd
import pytest
import rasterio
import yaml
import zarr

from s1grits import asf_io, cli, logger_config, workflow, workflow_scenes
from s1grits.scenes import mosaic, pipeline, support
from test_provenance_workflow import Case, TILE, _seed


@pytest.fixture
def rtc(tmp_path_factory, monkeypatch):
    case = Case(tmp_path_factory.mktemp("rtc"), monkeypatch)
    case.config["metadata"]["provenance"]["enabled"] = False
    case.rows = [row for row in case.rows if row["track_number"] == 18]
    return case


@pytest.mark.parametrize("monthly_only", [True, False])
@pytest.mark.parametrize("threshold, keep", [(None, True), (0.005, False)])
def test_qc_default_matches_template_and_counts_same_second_bursts(rtc, monthly_only, threshold, keep):
    rtc.config["time"]["months"] = [1]
    processing = rtc.config["processing"]
    processing["monthly"]["only"] = monthly_only
    if threshold is not None:
        processing["interior_hole_max_frac"] = threshold
    # One enclosed pixel in a 3 by 4 grid is between the old and new thresholds.
    for row in rtc.rows[:2]:
        url = row["url_copol"]
        path = rtc.directory / "source-cogs" / url.split("/")[-1]
        with rasterio.open(path) as src:
            data, profile = src.read(1), src.profile
        data[1, 1] = np.nan
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(data, 1)
        rtc.payloads[url] = path.read_bytes()
    result = rtc.run()[TILE]
    assert result["written_months"] == (["2025-01"] if keep else [])
    if not keep:
        gap, = result["incomplete_acquisitions"]
        assert gap["loaded_bursts"] == gap["metadata_bursts"] == 2


@pytest.mark.parametrize("monthly_only", [True, False])
def test_missing_same_second_burst_is_absent_from_catalog(rtc, monthly_only):
    rtc.config["time"]["months"] = [1]
    rtc.config["processing"]["monthly"]["only"] = monthly_only
    rtc.config["memory"]["max_failed_ratio"] = 0.5
    rtc.missing.add(rtc.rows[0]["url_copol"])
    assert rtc.run()[TILE]["written_months"] == ["2025-01"]
    catalog = pd.read_parquet(rtc.root / "catalog.parquet")
    records = catalog[catalog.month == "2025-01"]
    assert len(records) == (1 if monthly_only else 2)
    for rec in records.itertuples():
        assert list(rec.opera_ids) == [rtc.rows[1]["opera_id"]]
        assert rec.n_bursts == 1


def test_resumed_first_scene_cannot_relabel_stored_pixels_after_partial_download(rtc):
    rtc.config["time"]["months"] = [1]
    rtc.config["processing"]["monthly"]["only"] = False
    rtc.config["memory"]["max_failed_ratio"] = 0.5
    assert rtc.run()[TILE]["status"] == "success"
    catalogs = [root / "catalog.parquet" for root in (rtc.root / TILE, rtc.root)]
    original = [path.read_bytes() for path in catalogs]
    store, = rtc.root.glob("*/scenes_*/zarr/*.zarr")
    before = zarr.open_group(store, mode="r")["VV_dB"][:]

    rtc.missing.add(rtc.rows[0]["url_copol"])
    result = rtc.run()[TILE]
    assert result["status"] == "failed"
    assert "acquisition sources changed" in result["error"]
    assert [path.read_bytes() for path in catalogs] == original
    np.testing.assert_array_equal(zarr.open_group(store, mode="r")["VV_dB"][:], before)

    rtc.missing.clear()
    assert rtc.run()[TILE]["status"] == "success"


def test_skipped_month_keeps_original_burst_count_after_partial_download(rtc):
    rtc.config["time"]["months"] = [1]
    assert rtc.run()[TILE]["written_months"] == ["2025-01"]
    store, = rtc.root.glob("*/smonthly_*/zarr/*.zarr")
    assert zarr.open_group(store, mode="r").attrs["n_bursts"] == 2
    rtc.config["memory"]["max_failed_ratio"] = 0.5
    rtc.missing.add(rtc.rows[0]["url_copol"])
    rtc.calls.clear()
    result = rtc.run()[TILE]
    assert result["status"] == "success" and not result["written_months"]
    assert rtc.missing.issubset(rtc.calls)
    output = zarr.open_group(store, mode="r")
    assert output.attrs["n_bursts"] == 2
    np.testing.assert_array_equal(output["n_obs"][-1], 2)


def test_scene_qc_keeps_later_burst_in_same_pass_for_monthly_output(rtc):
    rtc.config["time"]["months"] = [1]
    rtc.config["processing"]["monthly"]["only"] = False
    rtc.rows[1]["acq_dt"] += pd.Timedelta(seconds=3)
    assert rtc.run()[TILE]["written_months"] == ["2025-01"]
    store, = rtc.root.glob("*/smonthly_*/zarr/*.zarr")
    np.testing.assert_array_equal(zarr.open_group(store, mode="r")["n_obs"][-1], 2)


@pytest.mark.parametrize("method", ["nearest", "bilinear"])
def test_monthly_reuses_warped_vv_for_qc_and_output(rtc, monkeypatch, method):
    # Adopt a fixed grid without reusing the seed product's resampling method.
    root = rtc.directory / "shifted"
    _seed(root, track_token="19")
    rtc.config["output"]["base_dir"] = str(root)
    rtc.config["time"]["months"] = [1]
    rtc.config["processing"]["resampling_method"] = method
    rtc.rows = rtc.rows[:1]
    for key in ("url_copol", "url_crosspol"):
        url = rtc.rows[0][key]
        path = rtc.directory / "source-cogs" / url.split("/")[-1]
        with rasterio.open(path) as src:
            data, profile = src.read(1), src.profile
        profile["transform"] *= rasterio.Affine.translation(0.25, 0)
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(data, 1)
        rtc.payloads[url] = path.read_bytes()

    warps = []
    reproject = mosaic.reproject

    def counted(**kwargs):
        warps.append(kwargs["resampling"].name)
        return reproject(**kwargs)

    monkeypatch.setattr(mosaic, "reproject", counted)
    assert rtc.run()[TILE]["written_months"] == ["2025-01"]
    assert warps == [method, method]  # one per polarization, including the validity probe
    store, = root.glob("*/smonthly_*/zarr/*TK18.zarr")
    output = zarr.open_group(store, mode="r")
    power = np.arange(3, 15, dtype="f4").reshape(3, 4)
    if method == "bilinear":
        power[:, 1:] -= 0.25
    for name, scale in (("VV_dB", 1), ("VH_dB", 0.5)):
        np.testing.assert_allclose(output[name][-1], 10 * np.log10(power * scale), atol=1e-5)
    np.testing.assert_array_equal(output["n_obs"][-1], 1)


@pytest.mark.parametrize("level", ["tile", "global"])
def test_unreadable_catalog_fails_and_can_resume(rtc, level):
    folder = rtc.root / TILE if level == "tile" else rtc.root
    catalog = folder / "catalog.parquet"
    original = catalog.read_bytes()
    catalog.write_bytes(b"unreadable")
    root_before = (rtc.root / "catalog.parquet").read_bytes()
    assert rtc.run()[TILE]["status"] == "failed"
    assert catalog.read_bytes() == b"unreadable"
    assert (rtc.root / "catalog.parquet").read_bytes() == root_before
    if level == "tile":
        assert not rtc.calls
    catalog.write_bytes(original)
    assert rtc.run()[TILE]["status"] == "success"
    for folder in (rtc.root, rtc.root / TILE):
        assert sorted(pd.read_parquet(folder / "catalog.parquet").month) == [
            "2024-12", "2025-01", "2025-02",
        ]


@pytest.mark.parametrize("tracked", [False, True])
def test_failed_download_reaches_cli_and_run_summary(rtc, monkeypatch, tracked):
    # Use a fresh root: a wholly failed run must not publish a catalog.
    root = rtc.directory / "failed"
    root.mkdir()
    cli.write_run_summary({TILE: {"status": "success"}}, root)
    rtc.config["metadata"]["provenance"]["enabled"] = tracked
    rtc.config["output"]["base_dir"] = str(root)
    rtc.config["memory"]["batch_max_retries"] = 1
    config = rtc.directory / "failed.yaml"
    config.write_text(yaml.safe_dump(rtc.config), encoding="utf-8")
    monkeypatch.setattr(logger_config, "setup_logging", lambda cfg: ("", logging.getLogger()))
    monkeypatch.setattr(pipeline, "time", Namespace(perf_counter=pipeline.time.perf_counter, sleep=lambda _: None))

    def unavailable(url, **kwargs):
        rtc.calls.append(url)
        raise ConnectionError("fixture unavailable")

    monkeypatch.setattr(asf_io, "_download_to_bytes", unavailable)
    with pytest.raises(SystemExit) as exc:
        cli.cmd_process_scenes(Namespace(config=config))
    assert exc.value.code == 1
    summary = json.loads((root / "run_summary.json").read_text(encoding="utf-8"))
    assert (summary["n_failed"], summary["n_success"]) == (1, 0)
    assert "network failures" in summary["tiles"][TILE]["error"]
    assert rtc.calls.count(rtc.rows[0]["url_copol"]) == 2
    assert not list(root.rglob("catalog.parquet"))
    if tracked:
        batch = root / "provenance/batches/batch-initial.json"
        assert json.loads(batch.read_text(encoding="utf-8"))["results"] is None


@pytest.mark.parametrize("prefetch", [False, True])
def test_partial_download_recovery_matches_clean_run(rtc, prefetch):
    rtc.config["memory"]["download_prefetch"] = prefetch
    rtc.config["processing"]["monthly"]["only"] = False
    rtc.missing.update(url for url in rtc.payloads if "fixture-2-" in url)
    result = rtc.run()[TILE]
    assert result["status"] == "failed"
    assert "Batch 2" in result["error"]
    assert result["written_scenes"] == 1
    assert result["written_months"] == ["2025-01"]
    for folder in (rtc.root, rtc.root / TILE):
        catalog = pd.read_parquet(folder / "catalog.parquet")
        assert set(catalog.product_type) == {"scenes", "smonthly"}
        assert len(catalog) == 3  # seed month plus January scene and composite
    rtc.missing.clear()
    assert rtc.run()[TILE]["status"] == "success"
    clean = rtc.directory / "clean"
    _seed(clean)
    rtc.config["output"]["base_dir"] = str(clean)
    assert rtc.run()[TILE]["status"] == "success"
    for folder in ("", TILE):
        resumed = pd.read_parquet(rtc.root / folder / "catalog.parquet")
        expected = pd.read_parquet(clean / folder / "catalog.parquet")
        assert sorted(resumed.item_id) == sorted(expected.item_id)
    stores = list(clean.glob("*/*/zarr/*.zarr"))
    assert len(stores) == 2
    for store in stores:
        actual = zarr.open_group(str(rtc.root / store.relative_to(clean)), mode="r")
        expected = zarr.open_group(str(store), mode="r")
        for name in expected.array_keys():
            np.testing.assert_array_equal(actual[name][...], expected[name][...])


def test_transient_batch_failure_and_already_complete_rerun(rtc, monkeypatch):
    rtc.config["memory"].update(batch_max_retries=1, max_download_workers="auto")
    rtc.missing.update(rtc.payloads)
    waits = []

    def recover(seconds):
        waits.append(seconds)
        rtc.missing.clear()

    monkeypatch.setattr(pipeline, "time", Namespace(perf_counter=pipeline.time.perf_counter, sleep=recover))
    assert rtc.run()[TILE]["status"] == "success"
    assert len(waits) == 1
    assert asf_io._download_executor_workers == support._resolve_download_workers("auto", 1)
    result = rtc.run()[TILE]
    assert result["status"] == "success"
    assert not result["written_months"]


def test_tracked_failure_does_not_publish_completed_batch(rtc):
    rtc.config["metadata"]["provenance"]["enabled"] = True
    rtc.missing.update(url for url in rtc.payloads if "fixture-2-" in url)
    with pytest.raises(RuntimeError, match="Tracked tile"):
        rtc.run()
    batch = rtc.root / "provenance/batches/batch-initial.json"
    assert json.loads(batch.read_text(encoding="utf-8"))["results"] is None
    rtc.missing.clear()
    assert rtc.run()[TILE]["status"] == "success"


def test_single_tile_accepts_unresolved_auto(rtc, monkeypatch):
    rtc.config["parallel"].update(enabled=True, max_workers="auto")
    rtc.config["memory"]["max_download_workers"] = "auto"
    monkeypatch.setattr(support, "detect_system_memory", lambda: 16.0)
    result = pipeline.process_single_scenes_tile(
        TILE, [("2025-01-01", "2025-01-31")], rtc.config, rtc.root, quiet=True)
    assert result["status"] == "success", result["error"]
    assert result["written_months"] == ["2025-01"]
    assert asf_io._download_executor_workers == support._resolve_download_workers("auto", 1)


def _offline_worker(*args, rows, payloads):
    # The spawned child imports fresh modules, so supply both network boundaries there.
    tile = args[0]
    assert args[2]["parallel"]["max_workers"] == 1
    workflow.get_rtc_s1_ts_metadata_from_mgrs_tiles = lambda *a, **kw: pd.DataFrame(rows).assign(mgrs_tile_id=tile)

    def download(url, **kwargs):
        if tile != TILE:
            raise ConnectionError("fixture unavailable")
        return payloads[url]

    asf_io._download_to_bytes = download
    result = pipeline._process_scenes_tile_with_memory_budget(*args)
    result["download_workers"] = asf_io._download_executor_workers
    return result


def test_parallel_auto_reaches_download_pool(rtc, monkeypatch):
    monkeypatch.chdir(rtc.directory)
    rtc.config["roi"]["manual_mgrs_tiles"] = [TILE, "17MPV"]
    rtc.config["parallel"].update(enabled=True, max_workers="auto")
    rtc.config["memory"]["max_download_workers"] = "auto"
    monkeypatch.setattr(support, "detect_system_memory", lambda: 16.0)
    monkeypatch.setattr(concurrent.futures, "ProcessPoolExecutor", partial(
        concurrent.futures.ProcessPoolExecutor, mp_context=multiprocessing.get_context("spawn")))
    monkeypatch.setattr(workflow_scenes, "_process_scenes_tile_with_memory_budget",
                        partial(_offline_worker, rows=rtc.rows, payloads=rtc.payloads))
    results = rtc.run()
    result = results[TILE]
    assert result["status"] == "success", result["error"]
    assert result["download_workers"] == support._resolve_download_workers("auto", 1)
    assert results["17MPV"]["status"] == "failed"
    catalog = pd.read_parquet(rtc.root / "catalog.parquet")
    assert set(catalog.tile_id) == {TILE}
    assert "2025-02" in set(catalog.month)
