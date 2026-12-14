from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import zarr
from rasterio.transform import Affine

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

import s1grits.workflow_static as ws  # noqa: E402


def test_catalog_ensure_derives_all_identity_from_dynamic_catalog(tmp_path, monkeypatch):
    pd.DataFrame([{
        "product_type": "smonthly",
        "product_label": "smonthly_ASCENDING",
        "tile_id": "17MPU",
        "flight_direction": "ASCENDING",
        "geometry_group_id": "17MPU_ASCENDING_TK18-19",
        "zarr_path": "smonthly_ASCENDING/zarr/a.zarr",
    }]).to_parquet(tmp_path / "catalog.parquet", index=False)
    captured = {}

    def fake_run(config_path, **kwargs):
        captured.update(kwargs)
        return {"17MPU": {"status": "success"}}

    monkeypatch.setattr(ws, "run_static_layer_workflow", fake_run)
    result = ws.ensure_static_from_catalog(
        tmp_path, "smonthly_ASCENDING", ["17MPU"]
    )
    assert result["17MPU"]["status"] == "success"
    cfg = captured["config_data"]
    assert cfg["roi"] == {
        "manual_mgrs_tiles": ["17MPU"], "flight_direction": "ASCENDING"
    }
    assert cfg["static_layers"]["grid_reference"] == "required"
    assert cfg["static_layers"]["reference_product_label"] == "smonthly_ASCENDING"
    assert "processing" not in cfg
    assert "layers" not in cfg["static_layers"]


def test_catalog_ensure_rejects_uncataloged_label(tmp_path):
    pd.DataFrame(columns=[
        "product_type", "product_label", "tile_id", "flight_direction", "zarr_path"
    ]).to_parquet(tmp_path / "catalog.parquet", index=False)
    with pytest.raises(ValueError, match="No cataloged dynamic stores"):
        ws.ensure_static_from_catalog(tmp_path, "smonthly_ASCENDING")


def test_catalog_ensure_uses_each_dynamic_grid_for_resampling_and_signature(tmp_path, monkeypatch):
    from test_smonthly_static_contract import DIRN, TILE, _write_smonthly
    from s1grits.analysis.catalog import resync_catalog_from_filesystem

    _write_smonthly(tmp_path, track=18, resolution=10)
    _write_smonthly(tmp_path, track=120, resolution=30)
    assert resync_catalog_from_filesystem(tmp_path, write_stac=False)["success"]
    lut = pd.DataFrame({
        "jpl_burst_id": ["a", "b"], "track_number": [18, 120], "mgrs_tile_id": TILE,
        "orbit_pass": DIRN, "acq_group_id_within_mgrs_tile": [1, 2],
    })
    rows = pd.DataFrame({"jpl_burst_id": ["a", "b"], "flight_direction": DIRN})
    for field in ws._LAYER_URL_COL.values():
        rows[field] = ["a", "b"]

    def download(urls, **_):
        source = np.array([[1, 4], [1, 4]], dtype="f4")
        return [source], [{"transform": Affine(30, 0, 500000, 0, -30, 10000000), "crs": "EPSG:32617"}], [None]

    monkeypatch.setattr(ws, "_get_lut_for_tile", lambda *args: lut)
    monkeypatch.setattr(ws, "_query_static_metadata_for_tile", lambda *args: rows)
    monkeypatch.setattr(ws, "read_asf_rtc_image_data", download)
    result = ws.ensure_static_from_catalog(tmp_path, "smonthly_ASCENDING")
    assert result[TILE]["status"] == "success", result
    catalog = pd.read_parquet(tmp_path / "catalog.parquet")
    static = catalog[catalog.product_type == "static"].set_index("track")
    assert static.processing_signature.nunique() == 2
    assert resync_catalog_from_filesystem(tmp_path, stac_format="json")["success"]
    for track, resolution, method in [(18, 10, "bilinear"), (120, 30, "nearest")]:
        record = static.loc[track]
        group = zarr.open_group(tmp_path / TILE / record.zarr_path, mode="r")
        assert group.attrs["target_resolution_m"] == resolution
        assert group.attrs["resampling_method"] == method
        assert group.attrs["processing_signature"] == record.processing_signature
        params = json.loads(record.processing_variant_json)
        assert params["processing.target_resolution"] == resolution
        assert params["processing.resampling_method"] == method
        props = json.loads((tmp_path / TILE / record.item_path).read_text(encoding="utf-8"))["properties"]
        assert props["s1grits:reference_grid_id"] == record.grid_id
        assert props["s1grits:processing_signature"] == record.processing_signature
        if resolution == 10:
            assert group["local_inc_angle"][1, 2] == pytest.approx(2)
            assert group["ls_map"][1, 2] == 1


@pytest.mark.parametrize(("broken", "status"), [("global", "success"), ("tile", "skipped")])
def test_static_catalog_merge_keeps_previous_root_on_read_failure(tmp_path, monkeypatch, broken, status):
    global_path = tmp_path / "catalog.parquet"
    tile_path = tmp_path / "17MPU" / "catalog.parquet"
    tile_path.parent.mkdir()
    for path, tile in [(global_path, "17MQV"), (tile_path, "17MPU")]:
        pd.DataFrame([{"tile_id": tile, "product_type": "static",
                       "collection_id": "s1grits-static"}]).to_parquet(path)
    (global_path if broken == "global" else tile_path).write_bytes(b"truncated")
    before = global_path.read_bytes()
    monkeypatch.setattr(ws, "process_static_for_tile", lambda **_: {
        "status": status, "catalog_path": str(tile_path),
    })
    config = {"output": {"base_dir": str(tmp_path)}, "static_layers": {"run_after_scenes": True}}
    result = ws.run_static_layer_workflow(None, tile_ids=["17MPU"], config_data=config)
    assert result["17MPU"]["status"] == "failed"
    assert "catalog" in result["17MPU"]["error"].lower()
    assert global_path.read_bytes() == before
