"""The geedim runner restores SDK retries disabled by Direct's initialization."""
import importlib.util
import json
from pathlib import Path

import ee
from googleapiclient.http import HttpRequest
import httplib2
import numpy as np
import pytest

from s1_grits_grd.catalog import build_manifest
from s1_grits_grd.download import download
from s1_grits_grd.storage import write_json
from s1_grits_grd.verify import verify_run
from test_catalog import catalogue


def test_geedim_restores_sdk_retry_after_direct_initialization(tmp_path, monkeypatch):
    pytest.importorskip("geedim")
    source = Path(__file__).parents[1] / "tooling/diagnostics/20261122/geedim_run.py"
    spec = importlib.util.spec_from_file_location("geedim_initialization", source)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)

    raw = catalogue()
    raw["features"][0]["version"] = 1
    manifest = build_manifest(raw)
    reference = tmp_path / "reference"
    download(manifest, reference, workers=1, block_size=4,
             fetch=lambda asset, block: np.zeros((2, block["height"], block["width"])))
    write_json(reference / "verification.json", verify_run(reference))

    class OneUnavailableResponse:
        def __init__(self):
            self.calls = 0

        def request(self, *args, **kwargs):
            self.calls += 1
            status = 503 if self.calls == 1 else 200
            body = (b'{"error":{"message":"Earth Engine memory capacity exceeded"}}'
                    if status == 503 else b'{"ok":true}')
            return httplib2.Response({"status": str(status)}), body

    def cloud_call(transport):
        request = HttpRequest(transport, lambda response, body: json.loads(body),
                              "https://example.invalid/retry-test")
        request._sleep = lambda seconds: None
        return ee.data._execute_cloud_call(request)

    # Keep SDK retry execution real; replace authentication and API resource setup.
    monkeypatch.setattr(ee, "Initialize", lambda **kwargs: None)
    monkeypatch.setattr(ee.data, "_install_cloud_api_resource", lambda: None)
    monkeypatch.setattr(ee.data._get_state(), "max_retries", 5)
    runner.initialize(endpoint="standard")
    assert ee.data._get_state().max_retries == 0
    original = OneUnavailableResponse()
    with pytest.raises(ee.EEException, match="memory capacity exceeded"):
        cloud_call(original)
    assert original.calls == 1

    class Initialized(Exception):
        pass

    def stop_at_first_image(*args):
        assert ee.data._get_state().max_retries == 5
        restored = OneUnavailableResponse()
        assert cloud_call(restored) == {"ok": True}
        assert restored.calls == 2
        raise Initialized

    monkeypatch.setattr(ee, "Image", stop_at_first_image)
    output = tmp_path / "geedim"
    with pytest.raises(Initialized):
        runner.run(reference / "manifest.json", reference, output, "test_initialization")
    receipt = json.loads((output / "receipt.json").read_text())
    assert receipt["ee_max_retries"] == 5
    assert receipt["reference_verification_sha256"]
    run_path = reference / "run.json"
    reference_run = json.loads(run_path.read_text())
    reference_run["contract_hash"] = "different-contract"
    write_json(run_path, reference_run)
    with pytest.raises(ValueError, match="Reference identity differs"):
        runner.run(reference / "manifest.json", reference, tmp_path / "rejected", "test_initialization")
