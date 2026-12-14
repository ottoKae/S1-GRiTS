"""Validate every cataloged smonthly/static geometry pair below one cube root."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from s1grits.resolver import CubeResolver
from s1grits.workflow_static import ALL_STATIC_LAYERS as BANDS


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    resolver = CubeResolver(root)
    dynamic = resolver.query(product_type="smonthly")
    static = resolver.query(product_type="static")
    problems: list[str] = []
    checked: list[str] = []
    if dynamic.empty:
        problems.append("No applicable smonthly/static records")

    keys = ["tile_id", "flight_direction", "geometry_group_id"]
    for (tile, direction, geometry), rows in dynamic.groupby(keys, dropna=False):
        matches = static[
            (static.tile_id == tile)
            & (static.flight_direction == direction)
            & (static.geometry_group_id == geometry)
        ]
        if matches.empty:
            problems.append(f"{geometry}: static matches=0")
            continue
        try:
            dyn = resolver._single_asset_record(rows, "smonthly")
            stat = resolver._single_asset_record(matches, "static")
            dg = resolver.open_group(dyn)
            sg = resolver.open_group(stat)
        except (ValueError, OSError, KeyError) as exc:
            problems.append(f"{geometry}: {exc}")
            continue
        shape = (dg["y"].shape[0], dg["x"].shape[0])
        bands_ok = all(b in sg and sg[b].shape == shape and sg[b].ndim == 2 for b in BANDS)
        grid_ok = (
            np.array_equal(dg["x"][:], sg["x"][:])
            and np.array_equal(dg["y"][:], sg["y"][:])
            and dg.attrs.get("transform") == sg.attrs.get("transform")
            and dg.attrs.get("grid_id") == sg.attrs.get("grid_id")
        )
        raw_ok = (
            sg.attrs.get("static_value_policy") == "raw_aligned"
            and sg.attrs.get("spatial_filter") == "none"
            and sg.attrs.get("normalization") == "none"
            and sg.attrs.get("temporal_composite") == "none"
        )
        height, width = shape
        finite = bands_ok and any(
            np.isfinite(
                sg["local_inc_angle"][y:min(y + 64, height), x:min(x + 64, width)]
            ).any()
            for y in range(0, height, 1024)
            for x in range(0, width, 1024)
        )
        geometry_ok = sg.attrs.get("geometry_group_id") == dyn.geometry_group_id
        if not (bands_ok and grid_ok and raw_ok and finite and geometry_ok):
            problems.append(
                f"{dyn.geometry_group_id}: bands={bands_ok} grid={grid_ok} "
                f"raw={raw_ok} finite={finite} geometry={geometry_ok}"
            )
        checked.append(str(dyn.geometry_group_id))

    print(json.dumps({
        "dynamic_records": len(dynamic),
        "static_records": len(static),
        "groups_checked": len(checked),
        "tiles": sorted(set(dynamic.tile_id)),
        "problems": problems,
    }, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
