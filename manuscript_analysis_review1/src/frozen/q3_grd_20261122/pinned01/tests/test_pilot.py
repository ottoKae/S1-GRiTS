import importlib.util
import json
from pathlib import Path

import pytest

from test_verify import scene


def test_pilot_reference_window_uses_independent_masks_and_all_intersections(scene):
    source = Path(__file__).parents[1] / "tooling/diagnostics/20261122/pilot.py"
    spec = importlib.util.spec_from_file_location("grd_pilot", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    manifest, values, _, reference = scene
    asset = manifest["assets"][0]
    accepted = json.loads((reference / "receipt.json").read_text())
    parts = []
    for record in accepted["files"]:
        left, top, right, bottom = record["native_window"]
        parts.append(dict(record, col=left, row=top, width=right-left, height=bottom-top))
    block = dict(key="seam", col=2, row=1, width=4, height=4)
    data = values[:, 1:5, 2:6].copy()
    verified = {}
    report = module.compare_window(data, asset, block, parts, reference, verified)
    assert report["passed"] and report["all_window_pixels_compared"] and len(verified) == 2
    data[1, 0, 0] += 0.1
    with pytest.raises(ValueError, match="tolerance"):
        module.compare_window(data, asset, block, parts, reference, verified)
