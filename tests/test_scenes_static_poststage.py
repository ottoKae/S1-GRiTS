from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

import s1grits.workflow_scenes as scenes  # noqa: E402
import s1grits.workflow_static as static  # noqa: E402


def test_poststage_processes_only_successful_scene_tiles(monkeypatch):
    calls = []

    def fake_static(config_path, overrides=None, tile_ids=None):
        calls.append((config_path, overrides, tile_ids))
        return {tile: {"status": "success", "groups_written": [{}]} for tile in tile_ids}

    monkeypatch.setattr(static, "run_static_layer_workflow", fake_static)
    results = {
        "17MPU": {"status": "success"},
        "17MPV": {"status": "failed", "error": "no scenes"},
    }
    out = scenes._run_static_poststage(
        "scenes.yaml",
        {"static_layers": {"run_after_scenes": True}},
        {"overwrite": True},
        results,
    )
    assert calls == [("scenes.yaml", {"overwrite": True}, ["17MPU"])]
    assert out["17MPU"]["static_status"] == "success"
    assert "static" not in out["17MPV"]


@pytest.mark.parametrize("policy", ["warn", "fail"])
def test_poststage_failure_policy(tmp_path, monkeypatch, policy):
    import pandas as pd
    from test_smonthly_static_contract import DIRN, TILE, TRACK, _write_smonthly

    def fail_query(**_):
        raise RuntimeError("ASF metadata unavailable")

    _write_smonthly(tmp_path)
    config = {
        "output": {"base_dir": str(tmp_path)},
        "roi": {"flight_direction": DIRN},
        "static_layers": {"run_after_scenes": True, "on_failure": policy},
    }
    lut = pd.DataFrame({"jpl_burst_id": ["a"], "track_number": [TRACK]})
    monkeypatch.setattr(static, "load_config", lambda _: config)
    monkeypatch.setattr(static, "_get_lut_for_tile", lambda *args: lut)
    monkeypatch.setattr("s1grits.asf_tiles.query_rtc_static_metadata_by_burst_ids", fail_query)
    results = {TILE: {"status": "success"}}
    if policy == "fail":
        with pytest.raises(scenes.ScenesWorkflowError, match="ASF metadata unavailable") as exc:
            scenes._run_static_poststage("scenes.yaml", config, None, results)
        assert exc.value.results[TILE]["status"] == "failed"
    else:
        scenes._run_static_poststage("scenes.yaml", config, None, results)
        assert results[TILE]["status"] == "success"
    assert results[TILE]["static_status"] == "failed"
    assert "ASF metadata unavailable" in results[TILE]["static"]["error"]
    assert not (tmp_path / "catalog.parquet").exists()
