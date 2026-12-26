"""Result-identity tests for parallel CMR subqueries (roadmap item 7).

The metadata query issues one asf.geo_search over the whole burst-ID list;
asf_search runs the per-burst subqueries sequentially. Item 7 splits the list
into chunks and runs geo_search per chunk concurrently. Because bursts are
independent and the downstream dedup + sort_values(['jpl_burst_id','acq_dt'])
is deterministic, the merged result must be BIT-IDENTICAL to the serial call.
These tests pin that invariant (including out-of-order chunk completion) with a
mocked geo_search — no network.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import geopandas as gpd
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

import s1grits.asf_tiles as at  # noqa: E402
from s1grits import time_utils, workflow  # noqa: E402

BURSTS = [
    "T018_038650_IW2", "T018_038651_IW2", "T018_038652_IW1",
    "T040_084852_IW1", "T040_084853_IW1", "T120_257741_IW1", "T142_303936_IW3",
]


class _FakeProd:
    def __init__(self, burst, t):
        scene = f"OPERA_L2_RTC-S1_{burst}_{t}"
        base = f"https://datapool.asf.alaska.edu/RTC/OPERA-S1/{scene}"
        # track number derived from burst prefix so results vary by burst
        track = int(burst.split("_")[0][1:])
        self.properties = {
            "sceneName": scene,
            "startTime": f"2026-01-{t[-2:]}T00:00:00Z",
            "pathNumber": track,
            "polarization": "VV+VH",
            "url": f"{base}_VV.tif",
            "additionalUrls": [f"{base}_VH.tif"],
        }

    def geojson(self):
        return {"geometry": {"type": "Point", "coordinates": [-79.5, -2.0]}}


def _make_geo_search(delay_last_chunk=False):
    seen = {"first": True}

    def fake_geo_search(operaBurstID=None, processingLevel=None, start=None, end=None):
        # Simulate out-of-order completion: make the FIRST-dispatched chunk slow
        # so a later chunk finishes first, stressing the merge ordering.
        if delay_last_chunk and seen["first"]:
            seen["first"] = False
            time.sleep(0.05)
        out = []
        for b in operaBurstID:
            for t in ("20260105", "20260117"):
                out.append(_FakeProd(b, t))
        return out

    return fake_geo_search


def _run(query_workers, geo_search):
    with patch.object(at.asf, "geo_search", geo_search):
        return at.get_rtc_s1_ts_metadata_by_burst_ids(
            BURSTS, "2026-01-01", "2026-01-31", "VV+VH", query_workers=query_workers
        )


@pytest.mark.parametrize("workers", [2, 3, 4, 8])
def test_parallel_matches_serial(workers):
    serial = _run(1, _make_geo_search())
    parallel = _run(workers, _make_geo_search())
    # Non-geometry columns bit-identical (order + values)
    a = serial.drop(columns="geometry").reset_index(drop=True)
    b = parallel.drop(columns="geometry").reset_index(drop=True)
    assert a.equals(b), f"workers={workers} changed the result set"
    # Geometry identical too
    assert (serial.geometry.values == parallel.geometry.values).all()


def test_out_of_order_completion_still_identical():
    serial = _run(1, _make_geo_search())
    parallel = _run(4, _make_geo_search(delay_last_chunk=True))
    a = serial.drop(columns="geometry").reset_index(drop=True)
    b = parallel.drop(columns="geometry").reset_index(drop=True)
    assert a.equals(b)


def test_chunk_list_exact_coverage():
    for n in (1, 2, 3, 4, 8, 16):
        chunks = at._chunk_list(BURSTS, n)
        flat = [x for c in chunks for x in c]
        assert flat == BURSTS               # order preserved, no drops/dupes
        assert len(chunks) <= max(1, min(n, len(BURSTS)))


def test_single_burst_not_chunked():
    assert at._chunk_list(["only"], 4) == [["only"]]


@pytest.mark.parametrize("workers", [1, 3])
def test_incomplete_burst_chunk_rejects_whole_search(workers):
    def search(operaBurstID, **kwargs):
        products = [_FakeProd(b, "20260105") for b in operaBurstID]
        return at.asf.ASFSearchResults(products) if BURSTS[-1] in operaBurstID else products

    with pytest.raises(RuntimeError, match="Incomplete ASF"):
        _run(workers, search)


def test_failed_range_is_retried_and_never_returned_as_partial_metadata(monkeypatch):
    calls = []

    def query(tiles, start_acq_dt, **kwargs):
        calls.append(start_acq_dt)
        if start_acq_dt == "2024-01-01":
            return gpd.GeoDataFrame({"opera_id": ["scene-2024"]})
        if calls.count(start_acq_dt) <= 2:
            raise ConnectionError("timeout")
        return gpd.GeoDataFrame()

    monkeypatch.setattr(workflow, "get_rtc_s1_ts_metadata_from_mgrs_tiles", query)
    ranges = [("2024-01-01", "2024-12-31"), ("2025-01-01", "2025-12-31")]
    config = {"query": {"max_retries": 1, "retry_backoff_seconds": 0}}
    with pytest.raises(RuntimeError, match="17MPU.*2025-01-01.*2025-12-31.*timeout"):
        workflow.query_rtc_metadata_for_tile("17MPU", ranges, config)
    assert calls == ["2024-01-01", "2025-01-01", "2025-01-01"]
    result = workflow.query_rtc_metadata_for_tile("17MPU", ranges, config)
    assert result.opera_id.tolist() == ["scene-2024"]


def test_later_query_failure_does_not_freeze_partial_plan(tmp_path, monkeypatch):
    from test_provenance_workflow import Case, TILE

    case = Case(tmp_path, monkeypatch)
    case.config["time"]["months"] = [1, 3]
    for row in case.rows:
        if row["acq_dt"].month == 2:
            row["acq_dt"] = row["acq_dt"].replace(month=3)

    def query(tiles, **kwargs):
        if kwargs["start_acq_dt"] == "2025-03-01":
            raise ConnectionError("timeout")
        return case.query(tiles, **kwargs)

    with patch.object(workflow, "get_rtc_s1_ts_metadata_from_mgrs_tiles", query):
        with pytest.raises(RuntimeError, match="17MPU.*2025-03-01.*timeout"):
            case.run()
    batch = case.root / "provenance/batches/batch-initial.json"
    state = json.loads(batch.read_text(encoding="utf-8"))
    assert not state["plans"] and state["results"] is None
    assert not case.calls
    assert case.run()[TILE]["written_months"] == ["2025-01", "2025-03"]


def test_incomplete_static_batch_is_retried_then_fails(monkeypatch):
    calls = []

    def search(operaBurstID, **kwargs):
        calls.append(operaBurstID)
        return [] if BURSTS[0] in operaBurstID else at.asf.ASFSearchResults([])

    monkeypatch.setattr(at.asf, "search", search)
    with pytest.raises(RuntimeError, match="RTC-STATIC batch 2/2.*Incomplete ASF"):
        at.query_rtc_static_metadata_by_burst_ids(
            BURSTS[:2], batch_size=1, max_query_retries=2, query_retry_base_delay=0
        )
    assert calls == [[BURSTS[0]], [BURSTS[1]], [BURSTS[1]]]


@pytest.mark.parametrize("manual", [False, True])
@pytest.mark.parametrize("failure", ["incomplete", "timeout"])
def test_failed_full_probe_does_not_advance_start(monkeypatch, manual, failure):
    from s1grits import mgrs_burst_data

    config = {"time": {"full": 2024}, "roi": {}}
    if manual:
        config["roi"]["manual_mgrs_tiles"] = ["17MPU"]
        monkeypatch.setattr(mgrs_burst_data, "get_burst_ids_in_mgrs_tiles", lambda _: BURSTS)
    product = _FakeProd(BURSTS[0], "20260105")
    product.properties.update(startTime="2017-01-01T12:00:00Z", polarization=["VV", "VH"])
    calls = []

    def probe(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1 and failure == "timeout":
            raise TimeoutError("test probe")
        return at.asf.ASFSearchResults([]) if len(calls) == 1 else [product]

    monkeypatch.setattr(at.asf, "geo_search" if manual else "search", probe)
    with pytest.warns(UserWarning):
        assert time_utils.parse_time_range_config(config, "") == [("2014-01-01", "2024-12-31")]
    assert len(calls) == 1


def test_capped_full_probe_does_not_treat_sample_minimum_as_earliest(monkeypatch):
    product = _FakeProd(BURSTS[0], "20260105")
    product.properties.update(startTime="2017-01-01T12:00:00Z", polarization=["VV", "VH"])
    monkeypatch.setattr(at.asf, "search", lambda maxResults, **kw: [product] * maxResults)
    assert time_utils.detect_earliest_available_date("") == "2014-01-01"


def test_noncontiguous_months_do_not_select_gaps():
    config = {"time": {"years": [2024], "months": [4, 2, 1, 1, 7]}}
    assert time_utils.parse_time_range_config(config, "") == [
        ("2024-01-01", "2024-02-29"),
        ("2024-04-01", "2024-04-30"),
        ("2024-07-01", "2024-07-31"),
    ]


def test_date_only_end_includes_last_utc_day_without_next_midnight(monkeypatch):
    def search(end, **kwargs):
        assert end == datetime(2024, 3, 1, tzinfo=timezone.utc)
        prior = _FakeProd(BURSTS[2], "20240131")
        prior.properties["startTime"] = "2024-01-31T23:59:59.900Z"
        last = _FakeProd(BURSTS[0], "20240229")
        last.properties["startTime"] = "2024-02-29T23:59:59.900Z"
        following = _FakeProd(BURSTS[1], "20240301")
        following.properties["startTime"] = "2024-03-01T00:00:00Z"
        return [prior, last, following]

    monkeypatch.setattr(at.asf, "geo_search", search)
    result = at.get_rtc_s1_ts_metadata_by_burst_ids(BURSTS[:3], "2024-02-01", "2024-02-29")
    assert result.opera_id.tolist() == [f"OPERA_L2_RTC-S1_{BURSTS[0]}_20240229"]


@pytest.mark.parametrize("stop", ["2024-02-29", "2024-02-29T00:00:00Z", datetime(2024, 2, 29)])
def test_mgrs_honors_date_only_and_explicit_stop(monkeypatch, stop):
    def search(end, **kwargs):
        expected = (3, 1) if stop == "2024-02-29" else (2, 29)
        assert end == datetime(2024, *expected, tzinfo=timezone.utc)
        empty = at.asf.ASFSearchResults([])
        empty.searchComplete = True
        return empty

    monkeypatch.setattr(at.asf, "geo_search", search)
    monkeypatch.setattr(at, "get_burst_ids_in_mgrs_tiles", lambda *args, **kw: BURSTS)
    with pytest.warns(UserWarning):
        assert at.get_rtc_s1_ts_metadata_from_mgrs_tiles(["17MPU"], stop_acq_dt=stop).empty
