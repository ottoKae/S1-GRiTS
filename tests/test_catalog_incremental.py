"""Catalog identity must survive production and legacy monthly updates."""
import numpy as np
import pandas as pd
import pytest
import zarr

from s1grits.asf_output_writing import _upsert_tile_catalog, merge_tile_catalogs
from s1grits.canonical_catalog_schema import deduplicate_catalog, normalize_catalog_record
from s1grits.resolver import CubeResolver
from s1grits.workflow_static import _init_zarr_static
import test_provenance_workflow as fixtures


def test_default_incremental_preserves_both_static_tracks(tmp_path, monkeypatch):
    tile = "17MQV"
    monkeypatch.setattr(fixtures, "TILE", tile)
    case = fixtures.Case(tmp_path, monkeypatch)
    case.config["metadata"]["provenance"]["enabled"] = False
    for row in case.rows:
        if row["track_number"] == 19:
            row.update(track_number=120, track_token="120", pass_id=120)

    tile_dir = case.root / tile
    records = pd.read_parquet(tile_dir / "catalog.parquet").to_dict("records")
    dynamic = zarr.open_group(str(tile_dir / records[0]["zarr_path"]), mode="r")
    for track in (18, 120):
        geometry = f"{tile}_ASCENDING_TK{track}"
        path = f"static_ASCENDING/zarr/s1grits_static_{geometry}_N01.zarr"
        group = _init_zarr_static(
            tile_dir / path, dynamic["x"][:], dynamic["y"][:], fixtures.CRS,
            fixtures.TRANSFORM, 2, 2, band_names=["local_inc_angle"],
        )
        group["local_inc_angle"][:] = np.full((3, 4), track / 2, dtype="f4")
        records.append(normalize_catalog_record(dict(
            tile_id=tile, flight_direction="ASCENDING", product_type="static",
            collection_id="s1grits-static", geometry_group_id=geometry, track=track,
            grid_id=records[0]["grid_id"], item_id=geometry + "_N01_static", zarr_path=path,
        )))
    pd.DataFrame(records).to_parquet(tile_dir / "catalog.parquet")
    other = dict(records[-1], tile_id="17MPU", geometry_group_id="17MPU_ASCENDING_TK120")
    pd.DataFrame([*records, other]).to_parquet(case.root / "catalog.parquet")

    for months in ([1], [1, 2], [1, 2]):
        case.config["time"]["months"] = months
        result = case.run()
        assert result[tile]["status"] == "success", result
        for root in (tile_dir, case.root):
            reader = CubeResolver(root)
            static = reader.query(tile_id=tile, product_type="static")
            assert sorted(static.track) == [18, 120]
            for _, record in static.iterrows():
                assert reader.open_group(record)["local_inc_angle"][0, 0] == record.track / 2
            monthly = reader.query(tile_id=tile, product_type="smonthly")
            assert len(monthly) == 1 + 2 * len(months)
        assert len(reader.query(tile_id="17MPU")) == 1


def test_unreadable_tile_blocks_upsert_and_global_rebuild(tmp_path):
    tile = tmp_path / "17MPU"
    tile.mkdir()
    broken = tile / "catalog.parquet"
    broken.write_bytes(b"unreadable")
    other = tmp_path / "17MQV"
    other.mkdir()
    frame = pd.DataFrame([{"tile_id": "17MQV", "track": 18}])
    frame.to_parquet(other / "catalog.parquet")
    root = tmp_path / "catalog.parquet"
    frame.to_parquet(root)
    before = root.read_bytes()
    with pytest.raises(ValueError):
        _upsert_tile_catalog(str(broken), [{"tile_id": "17MPU", "track": 40}])
    with pytest.raises(ValueError):
        merge_tile_catalogs(str(tmp_path))
    assert broken.read_bytes() == b"unreadable"
    assert root.read_bytes() == before


def test_monthly_upsert_preserves_variants_groups_and_latest_record(tmp_path):
    path = tmp_path / "catalog.parquet"
    row = dict(tile_id="17MQV", flight_direction="ASCENDING", product_type="smonthly",
               month="2025-01", datetime=pd.Timestamp("2025-01-05"), geometry_group_id="17MQV_ASCENDING_TK18",
               zarr_path="17MQV/a.zarr", processing_signature=None, zarr_group="a")
    _upsert_tile_catalog(str(path), [row, dict(row, geometry_group_id="17MQV_ASCENDING_TK120",
                                              zarr_path="b.zarr"), dict(row, zarr_group="b")])
    new = dict(row, datetime=pd.Timestamp("2025-01-15"), zarr_path="a.zarr", processing_signature="v1")
    variant = dict(new, zarr_path="alt/a.zarr", processing_signature="v2")
    assert _upsert_tile_catalog(str(path), [new, variant]) == 4
    actual = pd.read_parquet(path)
    assert set(actual.processing_signature.dropna()) == {"v1", "v2"}
    assert _upsert_tile_catalog(str(path), [new, variant]) == 4


def test_equivalent_legacy_keys_preserve_other_assets():
    row = dict(tile_id="17MQV", flight_direction="ASCENDING", product_type="scenes",
               datetime=pd.Timestamp("2025-02-01"), track=18, geometry_group_id="17MQV_ASCENDING_TK18",
               zarr_path="a.zarr", zarr_group=None)
    records = [
        dict(row, geometry_group_id=None, zarr_path="17MQV/a.zarr", zarr_group="/",
             datetime=pd.Timestamp("2025-02-01", tz="UTC")),
        dict(row, zarr_path="17MPU/a.zarr"),
        row,
        dict(row, product_type="static", geometry_group_id="17MQV_ASCENDING_TK18_N03", zarr_group=""),
        dict(row, product_type="static", datetime=None),
    ]
    assert deduplicate_catalog(pd.DataFrame(records)).index.tolist() == [1, 2, 4]
