import json

import numpy as np
import pytest
import rasterio

from s1_grits_grd.catalog import blocks, build_manifest
from s1_grits_grd.cli import main
from s1_grits_grd.download import classify_error, decode_response, download, fetch_block
from s1_grits_grd.verify import verify_run
from test_catalog import catalogue


def response_for(asset, block):
    response = np.zeros((block["height"], block["width"]),
                        dtype=[("VV", asset["dtype"]), ("VH", asset["dtype"]),
                               ("VV_valid", "uint8"), ("VH_valid", "uint8")])
    response["VV_valid"] = 1
    response["VH_valid"] = 1
    response["VH"] = -15
    response["VV_valid"][0, 0] = 0
    return response


def test_decode_keeps_valid_zero_and_independent_masks():
    asset = build_manifest(catalogue())["assets"][0]
    block = next(blocks(asset, 3))
    response = response_for(asset, block)
    data = decode_response(response, asset, block)
    assert np.isnan(data[0, 0, 0]) and data[1, 0, 0] == -15
    assert data[0, 0, 1] == 0
    response["VH"][0, 0] = np.inf
    with pytest.raises(ValueError, match="nonfinite"):
        decode_response(response, asset, block)
    with pytest.raises(ValueError, match="fields"):
        decode_response(np.zeros((3, 3)), asset, block)


def test_interrupted_run_orphan_and_corrupt_block_resume(tmp_path):
    manifest = build_manifest(catalogue())
    asset = manifest["assets"][0]
    expected_blocks = list(blocks(asset, 3))
    fetched = []

    def fetch(asset, block):
        fetched.append(block["key"])
        return decode_response(response_for(asset, block), asset, block)

    def interrupted(asset, block):
        if block["key"] == expected_blocks[2]["key"]:
            raise ConnectionError("test connection interruption")
        return fetch(asset, block)

    root = tmp_path / "delivery"
    with pytest.raises(ConnectionError):
        download(manifest, root, block_size=3, workers=1, fetch=interrupted)
    state = json.loads((root / "run.json").read_text())
    assert not state["completed"] and state["phase"] == "failed"
    assert len(fetched) == 2 and not (root / asset["key"] / "image.vrt").exists()
    fetched.clear()
    run = download(manifest, root, block_size=3, workers=1, resume=True, fetch=fetch)
    assert len(fetched) == len(expected_blocks) - 2 and run["completed"]
    assert verify_run(root)["passed"]

    scene = root / asset["key"]
    ledger = json.loads((scene / "blocks.json").read_text())
    orphan = expected_blocks[0]["key"]
    corrupt = expected_blocks[1]["key"]
    del ledger["blocks"][orphan]
    (scene / "blocks.json").write_text(json.dumps(ledger))
    (scene / "blocks" / f"{corrupt}.tif").write_bytes(b"damaged TIFF")
    fetched.clear()
    run = download(manifest, root, block_size=3, workers=1, resume=True, fetch=fetch)
    assert fetched == [corrupt]
    assert (root / "coverage.attempt002.json").exists()
    assert len(run["attempts"]) == 3 and run["attempts"][-1]["fresh_effective_bytes_per_second"] is None
    assert verify_run(root)["passed"]
    with rasterio.open(scene / "image.vrt") as image:
        assert image.shape == (5, 7)

    with pytest.raises(ValueError, match="Resume"):
        download(manifest, root, block_size=4, workers=1, resume=True, fetch=fetch)
    with pytest.raises(FileExistsError):
        download(manifest, root, block_size=3, workers=1, fetch=fetch)


def test_api_retry_is_bounded_and_keeps_attempt_records(monkeypatch):
    import ee
    from googleapiclient.errors import HttpError
    import httplib2

    asset = build_manifest(catalogue())["assets"][0]
    block = next(blocks(asset, 3))
    calls, events = [], []
    error = HttpError(httplib2.Response({"status": "429"}), b'{"error":{"message":"quota"}}')
    assert classify_error(error) == (True, 429)

    def backend(request):
        calls.append(request)
        raise error

    monkeypatch.setattr(ee.data, "computePixels", backend)
    monkeypatch.setattr("s1_grits_grd.download.time.sleep", lambda _: None)
    with pytest.raises(RuntimeError, match="HTTP 429"):
        fetch_block(asset, block, object(), events.append)
    assert len(calls) == 4
    assert [e["status"] for e in events] == ["retry", "retry", "retry", "failed"]


def test_offline_cli_plan_and_oversized_request(tmp_path):
    raw = tmp_path / "raw.json"
    raw.write_text(json.dumps(catalogue()))
    output = tmp_path / "manifest.json"
    assert main(["plan", "--catalog", str(raw), "--output", str(output)]) == 0
    assert main(["plan", "--catalog", str(raw), "--output", str(output)]) == 2
    manifest = json.loads(output.read_text())
    with pytest.raises(ValueError, match="48 MB"):
        download(manifest, tmp_path / "oversized", block_size=2048, fetch=lambda *_: None)
    assert not (tmp_path / "oversized").exists()
