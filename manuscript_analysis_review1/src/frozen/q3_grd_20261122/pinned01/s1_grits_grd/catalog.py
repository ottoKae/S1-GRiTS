"""Freeze complete Earth Engine assets and partition their native pixel grids."""

from datetime import datetime, timezone
import hashlib
import json
import math
import re

from rasterio.crs import CRS
from rasterio.transform import Affine


COLLECTION = "COPERNICUS/S1_GRD"
BANDS = ("VV", "VH")


def build_manifest(raw: dict) -> dict:
    """Import a complete catalogue without changing asset order or coverage."""
    if not isinstance(raw, dict) or raw.get("complete") is not True:
        raise ValueError("The source catalogue must be marked complete")
    features = raw.get("features")
    if not isinstance(features, list) or not features:
        raise ValueError("The source catalogue contains no images")
    if raw.get("raw_count") != len(features):
        raise ValueError("The source catalogue count differs from its image list")
    query = raw.get("query")
    _validate_query(query)
    assets = [_asset_from_metadata(feature) for feature in features]
    _validate_asset_set(assets, query)
    return dict(schema_version=1, collection=COLLECTION, query=query, assets=assets)


def validate_manifest(manifest: dict) -> dict:
    """Validate a manifest loaded from disk at the application boundary."""
    if (not isinstance(manifest, dict) or manifest.get("schema_version") != 1
            or manifest.get("collection") != COLLECTION):
        raise ValueError("Unsupported manifest schema or collection")
    _validate_query(manifest.get("query"))
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ValueError("The manifest contains no assets")
    for asset in assets:
        if not isinstance(asset, dict) or "source_metadata" not in asset:
            raise ValueError("An asset is missing source metadata")
        expected = _asset_from_metadata(asset["source_metadata"])
        if asset != expected:
            raise ValueError("Manifest asset does not match its native source metadata")
    _validate_asset_set(assets, manifest["query"])
    return manifest


def manifest_hash(manifest: dict) -> str:
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def blocks(asset: dict, block_size: int):
    if type(block_size) is not int or block_size <= 0:
        raise ValueError("block_size must be a positive integer")
    for row in range(0, asset["height"], block_size):
        for col in range(0, asset["width"], block_size):
            yield dict(key=f"r{row:06d}_c{col:06d}", col=col, row=row,
                       width=min(block_size, asset["width"] - col),
                       height=min(block_size, asset["height"] - row))


def pixel_grid(asset: dict, block: dict) -> dict:
    transform = Affine(*asset["transform"]) * Affine.translation(block["col"], block["row"])
    return {
        "dimensions": {"width": block["width"], "height": block["height"]},
        "crsCode": asset["crs"],
        "affineTransform": {
            "scaleX": transform.a, "shearX": transform.b, "translateX": transform.c,
            "shearY": transform.d, "scaleY": transform.e, "translateY": transform.f,
        },
    }


def discover(aoi: dict, start: str, end: str) -> dict:
    """Query metadata using an already initialized Earth Engine client."""
    import ee

    query = dict(collection=COLLECTION, start=start, end_exclusive=end, geometry=aoi)
    _validate_query(query)
    kind = aoi.get("type")
    if kind == "FeatureCollection":
        geometry = ee.FeatureCollection(aoi).geometry()
    elif kind == "Feature":
        geometry = ee.Feature(aoi).geometry()
    elif kind in {"Polygon", "MultiPolygon"}:
        geometry = ee.Geometry(aoi)
    else:
        raise ValueError("AOI must be a polygon GeoJSON geometry, Feature or FeatureCollection")
    collection = (ee.ImageCollection(COLLECTION)
                  .filterBounds(geometry).filterDate(start, end)
                  .filter(ee.Filter.eq("instrumentMode", "IW"))
                  .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
                  .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VH"))
                  .sort("system:index"))
    count = collection.size().getInfo()
    features = collection.getInfo()["features"]
    return build_manifest(dict(query=query, complete=True, raw_count=count, features=features))


def _validate_query(query):
    if not isinstance(query, dict) or query.get("collection") != COLLECTION:
        raise ValueError("Only COPERNICUS/S1_GRD catalogues are supported")
    start = _utc(query.get("start"))
    end = _utc(query.get("end_exclusive"))
    if start >= end:
        raise ValueError("The UTC query interval must have start < end_exclusive")
    if not isinstance(query.get("geometry"), dict):
        raise ValueError("The query must retain its AOI geometry")


def _utc(value):
    if not isinstance(value, str):
        raise ValueError("Dates must be ISO UTC strings")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("Dates must be ISO UTC strings") from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    if parsed.utcoffset().total_seconds() != 0:
        raise ValueError("Dates must use UTC")
    return parsed


def _asset_from_metadata(metadata):
    if not isinstance(metadata, dict) or metadata.get("type") != "Image":
        raise ValueError("Catalogue entries must be EE images")
    identifier = metadata.get("id", "")
    key = identifier.removeprefix(COLLECTION + "/")
    if not identifier.startswith(COLLECTION + "/") or not re.fullmatch(r"[A-Za-z0-9_-]+", key):
        raise ValueError("Invalid Sentinel-1 source asset ID")
    properties = metadata.get("properties", {})
    if (properties.get("instrumentMode") != "IW"
            or not set(BANDS).issubset(properties.get("transmitterReceiverPolarisation", []))):
        raise ValueError("Only IW dual-polarization VV/VH images are supported")
    if properties.get("system:index") != key:
        raise ValueError("Asset ID and system:index disagree")
    selected = [band for band in metadata.get("bands", []) if band.get("id") in BANDS]
    if len(selected) != 2 or {band["id"] for band in selected} != set(BANDS):
        raise ValueError("The image must contain exactly one VV and one VH band")
    first, second = selected
    for field in ("dimensions", "crs", "crs_transform", "data_type"):
        if first.get(field) != second.get(field):
            raise ValueError(f"VV/VH native {field} differs")
    dimensions = first.get("dimensions")
    if (not isinstance(dimensions, list) or len(dimensions) != 2
            or any(type(n) is not int or n <= 0 for n in dimensions)):
        raise ValueError("Native image dimensions must be positive integers")
    transform = first.get("crs_transform")
    if (not isinstance(transform, list) or len(transform) != 6
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in transform)):
        raise ValueError("Native affine must contain six finite numbers")
    if Affine(*transform).determinant == 0:
        raise ValueError("Native affine is singular")
    crs = first.get("crs")
    if not isinstance(crs, str) or not crs:
        raise ValueError("Native CRS is missing")
    CRS.from_string(crs)
    precision = first.get("data_type", {}).get("precision")
    if precision not in ("float", "double"):
        raise ValueError("VV/VH source precision must be float or double")
    return dict(id=identifier, key=key, width=dimensions[0], height=dimensions[1],
                crs=crs, transform=transform, dtype={"float": "float32", "double": "float64"}[precision],
                properties=properties, source_metadata=metadata)


def _validate_asset_set(assets, query):
    if len({asset["id"] for asset in assets}) != len(assets):
        raise ValueError("Duplicate source asset IDs")
    start, end = (_utc(query[field]).timestamp() * 1000 for field in ("start", "end_exclusive"))
    for asset in assets:
        timestamp = asset["properties"].get("system:time_start")
        if type(timestamp) not in (int, float) or not start <= timestamp < end:
            raise ValueError("Asset acquisition time falls outside the frozen UTC interval")
