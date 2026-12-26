from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

zarr = pytest.importorskip("zarr")
from rasterio.transform import Affine  # noqa: E402
import s1grits.workflow_static as ws  # noqa: E402


@pytest.fixture
def static_group(tmp_path, monkeypatch):
    tile = "17MPU"
    direction = "DESCENDING"
    static_dir = tmp_path / tile / f"static_{direction}"
    scene_path = tmp_path / tile / f"scenes_{direction}_ARDC" / "zarr" / \
        f"s1grits_scenes_{tile}_{direction}_TK40.zarr"
    scene_path.parent.mkdir(parents=True)

    transform = Affine(30.0, 0.0, 100.0, 0.0, -30.0, 200.0)
    x = np.array([115.0, 145.0], dtype=np.float64)
    y = np.array([185.0, 155.0], dtype=np.float64)
    expected = np.array([[10.0, np.nan], [12.0, 13.0]], dtype=np.float32)
    calls = []

    def fake_download(urls, **kwargs):
        calls.append(list(urls))
        return [expected.copy()], [{"transform": transform, "crs": "EPSG:32617"}], [None]

    monkeypatch.setattr(ws, "read_asf_rtc_image_data", fake_download)
    rows = pd.DataFrame({
        "url_local_inc_angle": ["https://example.test/static-lia.tif"],
        "acq_dt": ["2024-01-01T00:00:00Z"],
    })
    reference = {
        "path": scene_path,
        "product_label": f"scenes_{direction}_ARDC",
        "grid_id": "reference-grid",
    }

    # Match the canonical id that a real scenes store would carry.
    from s1grits.canonical_catalog_schema import make_grid_id
    reference["grid_id"] = make_grid_id(
        tile, "EPSG:32617", list(transform)[:6], len(x), len(y)
    )
    kwargs = dict(
        rows=rows,
        layers=["local_inc_angle"],
        static_dir=static_dir,
        mgrs_tile_id=tile,
        direction_label=direction,
        track_token="40",
        n_bursts=1,
        master_transform=transform,
        width=2,
        height=2,
        target_crs="EPSG:32617",
        cog_block=16,
        overwrite=False,
        max_workers=1,
        retry_timeout=30.0,
        config={"static_layers": {"enabled": True}},
        product_label=f"static_{direction}",
        generate_zarr=True,
        chunk_y=2,
        chunk_x=2,
        x_coords=x,
        y_coords=y,
        reference_grid=reference,
    )

    return kwargs, calls, expected


def test_static_accepts_only_the_same_grid_from_legacy_scenes(static_group):
    kwargs, _, _ = static_group
    reference = kwargs["reference_grid"]
    canonical = reference["grid_id"]
    reference["grid_id"] = "45496ad4b52f"  # pre-fix hash of the fixture grid
    result = ws._process_one_static_group(**kwargs)
    g = zarr.open_group(result["zarr_path"], mode="r")
    assert g.attrs["grid_id"] == g.attrs["reference_grid_id"] == canonical
    assert reference["grid_id"] == "45496ad4b52f"
    reference["grid_id"] = "unrelated"
    with pytest.raises(RuntimeError, match="grid_id mismatch"):
        ws._process_one_static_group(**dict(kwargs, layers=[*kwargs["layers"], "ls_map"]))
    assert "ls_map" not in zarr.open_group(result["zarr_path"], mode="r")


def test_downloaded_static_layer_is_written_on_reference_grid(static_group):
    kwargs, calls, expected = static_group
    result = ws._process_one_static_group(**kwargs)
    assert result["status"] == "success"
    assert calls == [["https://example.test/static-lia.tif"]]
    g = zarr.open_group(result["zarr_path"], mode="r")
    np.testing.assert_array_equal(g["local_inc_angle"][:], expected)
    np.testing.assert_array_equal(g["x"][:], kwargs["x_coords"])
    np.testing.assert_array_equal(g["y"][:], kwargs["y_coords"])
    assert g.attrs["grid_id"] == kwargs["reference_grid"]["grid_id"]
    assert g.attrs["reference_grid_id"] == g.attrs["grid_id"]
    assert g.attrs["geometry_group_id"] == "17MPU_DESCENDING_TK40"
    assert g.attrs["grid_source"] == "workflow_scenes"

    # Zarr v3 arrays do not implement len(); an idempotent rerun must validate
    # shape through array.shape and return before any network download.
    calls.clear()
    rerun = ws._process_one_static_group(**kwargs)
    assert rerun["status"] == "skipped"
    kwargs["reference_grid"] = None
    rerun = ws._process_one_static_group(**kwargs)
    assert rerun["grid_source"] == "workflow_scenes"
    assert rerun["reference_zarr_path"] == result["reference_zarr_path"]
    assert calls == []


def test_restore_missing_format_and_band_without_redownload(static_group):
    kwargs, calls, expected = static_group
    first = ws._process_one_static_group(**dict(kwargs, generate_zarr=False))
    layer = "local_inc_angle"
    cog = Path(first["layers_written"][layer])
    mtime = cog.stat().st_mtime_ns
    calls.clear()
    result = ws._process_one_static_group(**kwargs)
    assert result["status"] == "success"
    group = zarr.open_group(result["zarr_path"], mode="r+")
    np.testing.assert_array_equal(group[layer][:], expected)
    del group[layer]
    assert ws._process_one_static_group(**kwargs)["status"] == "success"
    np.testing.assert_array_equal(group[layer][:], expected)
    assert cog.stat().st_mtime_ns == mtime
    cog.unlink()
    root = Path(result["zarr_path"])
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}
    assert ws._process_one_static_group(**kwargs)["status"] == "success"
    assert all(path.stat().st_mtime_ns == stamp for path, stamp in before.items())
    with ws.rasterio.open(cog) as src:
        np.testing.assert_array_equal(src.read(1, masked=True).filled(np.nan), expected)
    assert not calls


@pytest.mark.parametrize("error", ["network_error", "not_found"])
def test_partial_burst_download_only_retries_network_errors(static_group, monkeypatch, error):
    kwargs, calls, expected = static_group
    kwargs.update(rows=pd.DataFrame({"url_local_inc_angle": ["a", "b"]}), n_bursts=2)
    profile = {"transform": kwargs["master_transform"], "crs": kwargs["target_crs"]}

    def download(urls, **_):
        calls.append(urls)
        if len(calls) == 1:
            return [expected, None], [profile, None], [None, error]
        return [expected, np.full_like(expected, 33)], [profile, profile], [None, None]

    monkeypatch.setattr(ws, "read_asf_rtc_image_data", download)
    first = ws._process_one_static_group(**kwargs)
    if error == "network_error":
        assert first["status"] == "failed" and first["zarr_path"] is None
        assert not list(kwargs["static_dir"].rglob("*.tif"))
        result = ws._process_one_static_group(**kwargs)
        assert result["status"] == "success" and len(calls) == 2
        assert zarr.open_group(result["zarr_path"], mode="r")["local_inc_angle"][0, 1] == 33
    else:
        assert first["status"] == "success"
        assert ws._process_one_static_group(**kwargs)["status"] == "skipped"
        assert len(calls) == 1


def test_different_static_resampling_requires_rebuild(static_group):
    kwargs, calls, _ = static_group
    first = ws._process_one_static_group(**kwargs)
    kwargs["config"]["processing"] = {"resampling_method": "bilinear"}
    with pytest.raises(RuntimeError, match="resampling"):
        ws._process_one_static_group(**dict(kwargs, layers=[*kwargs["layers"], "ls_map"]))
    assert "ls_map" not in zarr.open_group(first["zarr_path"], mode="r")
    assert len(calls) == 1
    kwargs["overwrite"] = True
    assert ws._process_one_static_group(**kwargs)["status"] == "success"
    assert zarr.open_group(first["zarr_path"], mode="r").attrs["resampling_method"] == "bilinear"


@pytest.mark.parametrize("all_nodata", [False, True])
def test_legacy_empty_band_checked_against_cog(static_group, all_nodata):
    kwargs, calls, expected = static_group
    if all_nodata:
        expected[:] = np.nan
    result = ws._process_one_static_group(**kwargs)
    group = zarr.open_group(result["zarr_path"], mode="r+")
    band = group["local_inc_angle"]
    band[:] = np.nan
    del band.attrs["static_write_complete"]
    calls.clear()
    result = ws._process_one_static_group(**kwargs)
    assert result["status"] == ("skipped" if all_nodata else "success")
    np.testing.assert_array_equal(band[:], expected)
    assert not calls


def test_interruption_after_cog_resumes_band_write(static_group, monkeypatch):
    kwargs, calls, expected = static_group
    write = zarr.Array.__setitem__

    def interrupt(array, key, value):
        if array.name.endswith("local_inc_angle"):
            raise OSError("interrupted")
        write(array, key, value)

    with monkeypatch.context() as patch:
        patch.setattr(zarr.Array, "__setitem__", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            ws._process_one_static_group(**kwargs)
    assert list(kwargs["static_dir"].rglob("*.tif"))
    assert not list(kwargs["static_dir"].rglob("*.zarr"))
    calls.clear()
    with pytest.raises(RuntimeError, match="resampling"):
        ws._process_one_static_group(**dict(kwargs, config={"processing": {"resampling_method": "bilinear"}}))
    result = ws._process_one_static_group(**kwargs)
    assert result["status"] == "success"
    group = zarr.open_group(result["zarr_path"], mode="r")
    np.testing.assert_array_equal(group["local_inc_angle"][:], expected)
    assert not calls


def test_completed_nodata_band_can_restore_cog(static_group):
    kwargs, calls, expected = static_group
    expected[:] = np.nan
    result = ws._process_one_static_group(**kwargs)
    assert result["status"] == "success"
    calls.clear()
    assert ws._process_one_static_group(**kwargs)["status"] == "skipped"
    cog = Path(result["layers_written"]["local_inc_angle"])
    cog.unlink()
    assert ws._process_one_static_group(**kwargs)["status"] == "success"
    with ws.rasterio.open(cog) as src:
        assert src.read(1, masked=True).mask.all()
    assert not calls


@pytest.mark.parametrize("zarr_exists", [False, True])
def test_inconsistent_grid_refused(static_group, zarr_exists):
    kwargs, calls, _ = static_group
    ws._process_one_static_group(**dict(kwargs, generate_zarr=zarr_exists))
    calls.clear()
    if zarr_exists:
        kwargs["x_coords"] = kwargs["x_coords"] + 1
    else:
        kwargs["reference_grid"] = None
        kwargs["master_transform"] *= Affine.translation(1, 0)
    with pytest.raises(RuntimeError, match="mismatch"):
        ws._process_one_static_group(**kwargs)
    assert not calls


def test_two_tracks_six_layers_partial_failure_and_resume(tmp_path, monkeypatch):
    tile, direction = "17MQV", "ASCENDING"
    transform = Affine(30, 0, 600000, 0, -30, 9900000)
    x, y = np.array([600015., 600045.]), np.array([9899985., 9899955.])
    tracks = [18, 120]
    layers = ws.ALL_STATIC_LAYERS
    lut = pd.DataFrame({
        "jpl_burst_id": ["A", "B"], "mgrs_tile_id": tile, "track_number": tracks,
        "orbit_pass": direction, "acq_group_id_within_mgrs_tile": [1, 2],
    })
    rows = pd.DataFrame({"jpl_burst_id": ["A", "B"], "flight_direction": direction})
    values, calls = {}, []
    for index, layer in enumerate(layers):
        keys = [f"{track}/{layer}" for track in tracks]
        rows[ws._LAYER_URL_COL[layer]] = keys
        for track, key in zip(tracks, keys):
            values[key] = np.array([[index, np.nan], [track, index + 1]], dtype="f4")

    def download(urls, max_workers, **kwargs):
        key = urls[0]
        calls.append((key, max_workers))
        if key == "120/inc_angle" and len(calls) <= 12:
            return [None], [None], ["network_error"]
        return [values[key]], [{"transform": transform, "crs": "EPSG:32717"}], [None]

    monkeypatch.setattr(ws, "_build_grid_from_mgrs_tile", lambda *args: (transform, 2, 2, x, y))
    monkeypatch.setattr(ws, "read_asf_rtc_image_data", download)
    cfg = {"roi": {"flight_direction": direction}, "memory": {"max_download_workers": "auto"}}
    first = ws.process_static_for_tile(tile, cfg, tmp_path, layers, rows, lut)
    assert first["status"] == "failed", first
    assert [g["status"] for g in first["groups_written"]] == ["success", "failed"]
    assert pd.read_parquet(first["catalog_path"]).track.tolist() == [18]
    assert len(calls) == 12
    assert {n for _, n in calls} == {ws._resolve_download_workers("auto", 1)}
    cfg["memory"]["max_download_workers"] = 3
    done = ws.process_static_for_tile(tile, cfg, tmp_path, layers, rows, lut)
    assert done["status"] == "success", done
    assert calls[12:] == [("120/inc_angle", 3)]
    assert sorted(pd.read_parquet(done["catalog_path"]).track) == tracks
    for track, result in zip(tracks, done["groups_written"]):
        group = zarr.open_group(result["zarr_path"], mode="r")
        assert group.attrs["geometry_group_id"] == f"{tile}_{direction}_TK{track}"
        assert group.attrs["transform"] == list(transform)[:6]
        np.testing.assert_array_equal(group["x"][:], x)
        np.testing.assert_array_equal(group["y"][:], y)
        for layer in layers:
            expected = values[f"{track}/{layer}"]
            np.testing.assert_array_equal(group[layer][:], expected)
            with ws.rasterio.open(result["layers_written"][layer]) as cog:
                assert cog.transform == transform
                np.testing.assert_array_equal(cog.read(1, masked=True).filled(np.nan), expected)


def test_static_poststage_uses_dynamic_grid_and_auto_workers(tmp_path, monkeypatch):
    from test_smonthly_static_contract import DIRN, TILE, TRACK, _write_smonthly

    dynamic = zarr.open_group(_write_smonthly(tmp_path), mode="r")
    transform = Affine(*dynamic.attrs["transform"][:6])
    calls = []

    def download(urls, max_workers, **kwargs):
        calls.append(max_workers)
        return [np.ones((6, 8), dtype="f4")], [
            {"transform": transform, "crs": dynamic.attrs["crs"]}
        ], [None]

    monkeypatch.setattr(ws, "read_asf_rtc_image_data", download)
    cfg = {
        "roi": {"flight_direction": DIRN},
        "static_layers": {"run_after_scenes": True},
        "memory": {"max_download_workers": "auto"},
    }
    lut = pd.DataFrame([{
        "jpl_burst_id": "A", "mgrs_tile_id": TILE, "track_number": TRACK,
        "orbit_pass": DIRN, "acq_group_id_within_mgrs_tile": 1,
    }])
    rows = pd.DataFrame([{"jpl_burst_id": "A", "url_inc_angle": "test-angle"}])
    result = ws.process_static_for_tile(TILE, cfg, tmp_path, ["inc_angle"], rows, lut)
    assert result["status"] == "success", result
    assert calls == [ws._resolve_download_workers("auto", 1)]
    group = result["groups_written"][0]
    assert group["grid_source"] == "workflow_smonthly"
    assert group["grid_id"] == dynamic.attrs["grid_id"]
    np.testing.assert_array_equal(zarr.open_group(group["zarr_path"], mode="r")["inc_angle"][:],
                                  np.ones((6, 8), dtype="f4"))
