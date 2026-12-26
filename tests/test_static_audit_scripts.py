"""Exercise the public static audit entry points with real cataloged groups."""
import json
from pathlib import Path
import runpy
import sys

import pytest
import xarray as xr

from s1grits.workflow_static import ALL_STATIC_LAYERS
from test_resolver_selection import TILE, product, resolver


def run_audit(name, root, monkeypatch, capsys, *args):
    script = Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py"
    monkeypatch.setattr(sys, "argv", [str(script), str(root), *args])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(script), run_name="__main__")
    return exit_info.value.code, json.loads(capsys.readouterr().out)


def test_two_months_two_tracks_with_nested_groups(tmp_path, monkeypatch, capsys):
    records, args = [], []
    for track in (18, 120):
        geometry = f"{TILE}_ASCENDING_TK{track}"
        args.extend(["--group", geometry])
        for kind in ("static", "smonthly"):
            bands = ALL_STATIC_LAYERS if kind == "static" else ["VV_dB", "VH_dB"]
            record = product(tmp_path, f"{kind}{track}", kind=kind, band=bands[0])
            path = tmp_path / TILE / record["zarr_path"]
            with xr.open_zarr(path, consolidated=False) as ds:
                source = ds.load()
            for band in bands[1:]:
                source[band] = source[bands[0]]
            source.attrs.update(
                grid_id=record["grid_id"], geometry_group_id=geometry,
                transform=[30, 0, 600000, 0, -30, 9900000],
                static_value_policy="raw_aligned", spatial_filter="none",
                normalization="none", temporal_composite="none",
            )
            source.to_zarr(path, mode="w", group="products/data", consolidated=False)
            record.update(track=track, geometry_group_id=geometry, zarr_group="products/data")
            if track == 18:
                record["zarr_path"] = f"{TILE}/{path.name}"
            records.append(record)
            if kind == "smonthly":
                record.update(month="2026-01", datetime="2026-01-01")
                records.append(dict(record, item_id=f"feb{track}", month="2026-02",
                                    datetime="2026-02-01"))
    resolver(tmp_path, records)
    code, report = run_audit("validate_static_batch", tmp_path, monkeypatch, capsys)
    assert code == 0, report
    assert report["groups_checked"] == 2
    assert report["dynamic_records"] == 4
    assert report["static_records"] == 2
    code, report = run_audit("audit_static_quality_ml", tmp_path, monkeypatch, capsys,
                             *args, "--patch-size", "2", "--patches", "1")
    assert code == 0, report
    assert len(report["groups"]) == 2
    for group in report["groups"].values():
        assert group["ml_patches"][0]["shape"] == [2, 8, 2, 2]


@pytest.mark.parametrize("kind", ["scenes", "smonthly"])
def test_no_complete_pair_is_not_success(tmp_path, monkeypatch, capsys, kind):
    record = product(tmp_path, "dynamic", kind=kind)
    resolver(tmp_path, [record])
    for script, args in [("validate_static_batch", []),
                         ("audit_static_quality_ml", ["--group", record["geometry_group_id"]])]:
        code, report = run_audit(script, tmp_path, monkeypatch, capsys, *args)
        assert code == 1
        assert report["problems"]


def test_ambiguous_monthly_asset_reported(tmp_path, monkeypatch, capsys):
    records = [product(tmp_path, key, kind="smonthly") for key in ["one", "two"]]
    records.append(product(tmp_path, "static", kind="static", band="local_inc_angle"))
    resolver(tmp_path, records)
    code, report = run_audit("audit_static_quality_ml", tmp_path, monkeypatch, capsys,
                             "--group", records[0]["geometry_group_id"])
    assert code == 1
    assert "Multiple Zarr assets" in report["problems"][0]
