"""
canonical_catalog_schema.py
===========================
Shared canonical schema for all S1-GRiTS catalog records.

ALL workflows must normalise their catalog records through
``normalize_catalog_record()`` before writing to catalog.parquet.
This ensures every per-tile and global catalog has identical columns,
regardless of which workflow (scenes, static, monthly) produced the data.

Constants:
    SCHEMA_VERSION      — bump when columns are added, removed, or renamed
    GRID_ID_VERSION     — bump when make_grid_id hash algorithm changes
    _GRID_ROUND_PRECISION — decimal places for transform/resolution rounding

Usage:
    from s1grits.canonical_catalog_schema import (
        CANONICAL_CATALOG_COLUMNS, SCHEMA_VERSION, GRID_ID_VERSION,
        normalize_catalog_record, filter_complete_records, make_grid_id,
    )

    record = normalize_catalog_record(my_dict, status="complete")
    catalog_records.append(record)
"""

import hashlib as _hashlib
import json as _json
import posixpath
from datetime import datetime as _datetime, timezone as _timezone
from pathlib import Path
from typing import Any

import pandas as pd

from s1grits.__version__ import __version__ as _SOFTWARE_VERSION
from s1grits.logger_config import get_logger

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Schema version — bump when columns are added, removed, or renamed
# ---------------------------------------------------------------------------
SCHEMA_VERSION = 8
GRID_ID_VERSION = 1       # bump when make_grid_id hash algorithm changes
_GRID_ROUND_PRECISION = 9  # decimal places for transform/resolution rounding

# Collection ↔ Product Type Mapping (P1 optimization)
COLLECTION_PRODUCT_MAPPING = {
    's1grits-monthly': 'monthly',
    's1grits-scenes': 'scenes',
    's1grits-smonthly': 'smonthly',
    's1grits-static': 'static'
}

# ---------------------------------------------------------------------------
# Canonical column list (order is the write-order in parquet)
# ---------------------------------------------------------------------------
CANONICAL_CATALOG_COLUMNS: list[str] = [
    # ---- Identity ----
    "item_id",              # str: {TILE}_{DIR}_TK{tk}[_N{nn}]_{product} | null (_N{nn} legacy/static only)
    "collection_id",        # str: s1grits-scenes / s1grits-smonthly / s1grits-static / s1grits-monthly
    "product_type",         # str: scenes | smonthly | static | monthly
    "product_label",        # str: e.g. scenes_DESCENDING_tvbregman5_Ratio
    "schema_version",       # int: always SCHEMA_VERSION

    # ---- Spatial ----
    "tile_id",              # str: MGRS tile (e.g. "50RKV")
    "flight_direction",     # str: ASCENDING | DESCENDING | null
    "crs",                  # str: EPSG:xxxxx or WKT
    "transform",            # list[float] x 6: affine geotransform
    "width",                # int: pixels
    "height",               # int: pixels
    "grid_id",              # str: SHA-256 hash (machine join key)
    "grid_name",            # str: {TILE}_native_{res}m (human-readable)
    "grid_version",         # int: hash algorithm version
    "resolution_x",         # float: pixel width in CRS units
    "resolution_y",         # float: pixel height in CRS units
    "grid_source",          # str: workflow_scenes | mgrs_tile | null
    "reference_grid_id",    # str: source dynamic grid id for static products
    "reference_zarr_path",  # str: source dynamic Zarr path for static products
    "reference_product_type",   # str: scenes | smonthly | null
    "reference_product_label",  # str: selected dynamic product directory | null

    # ---- Temporal ----
    "datetime",             # timestamp or null (static = null)
    "start_datetime",       # timestamp or null (static = null)
    "end_datetime",         # timestamp or null (static = null)
    "month",                # str: YYYY-MM or null (static = null; scenes use acq month)

    # ---- Grouping ----
    "geometry_group_id",    # str: {TILE}_{DIR}_TK{tk}[_N{nn}] | null (_N{nn} legacy/static only)
    "track",                # int or null (monthly = null)
    "n_bursts",             # int or null (monthly = null)
    "n_scenes",             # int or null (only smonthly/monthly)

    # ---- Provenance ----
    "jpl_burst_ids",        # list[str]: JPL burst IDs composing the scene/month | null
    "opera_ids",            # list[str]: OPERA granule IDs | null
    "pass_id",              # int: absolute orbit pass id | null
    "primary_track",        # int: base track of the smonthly priority mosaic | null
    "track_coverage_json",  # str: JSON [{track, valid_px, fraction}, ...] | null

    # ---- Assets ----
    "zarr_path",            # str: relative path from tile_dir, or null
    "view_path",            # str: local virtual definition; mutually exclusive with zarr_path
    "registration_path",    # str: explicit manifest relative to the collection root, or null
    "zarr_group",           # str: optional group within the store; null means root
    "cog_path",             # str: relative path or null
    "preview_path",         # str: relative path or null
    "item_path",            # str: relative path to STAC item JSON, or null

    # ---- Processing ----
    "bands",                # str: JSON array e.g. '["VV_dB","VH_dB","Ratio"]' or null
    "processing_level",     # str: hARDCp / ARDC / tvbregman5 / null
    "product_variant",      # str: human-readable variant e.g. "scenes_tvbregman5_Ratio"
    "processing_signature", # str: "p" + sha256[:10] hash of variant values
    "processing_variant_json",  # str: JSON dict of resolved variant field values

    # ---- Status ----
    "status",               # str: "complete" | "partial" | "empty" | "failed" | "deprecated"

    # ---- Bookkeeping ----
    "created_at",           # str: UTC ISO-8601 timestamp when the record was normalised
    "software_version",     # str: s1grits package version that produced the record
]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def normalize_catalog_record(record: dict[str, Any], status: str = "complete") -> dict[str, Any]:
    """
    Normalise any catalog record dict to the canonical schema.

    Missing keys are filled with ``None``.  ``schema_version`` and
    ``status`` are always overwritten with the canonical defaults.

    Status values: ``"complete"`` (default), ``"partial"``, ``"empty"``,
    ``"failed"``, ``"deprecated"``.

    Args:
        record: Raw catalog record from any workflow.
        status: One of the five canonical status values.

    Returns:
        dict with exactly the keys in ``CANONICAL_CATALOG_COLUMNS``.
    """
    out: dict[str, Any] = {}
    for col in CANONICAL_CATALOG_COLUMNS:
        out[col] = record.get(col, None)
    out["schema_version"] = SCHEMA_VERSION
    out["status"] = status

    # Bookkeeping provenance: preserve an explicitly supplied created_at
    # (e.g. when re-normalising an existing record) but otherwise stamp now.
    out["created_at"] = record.get("created_at") or _datetime.now(
        _timezone.utc
    ).isoformat()
    out["software_version"] = record.get("software_version") or _SOFTWARE_VERSION

    # Auto-compute grid_id from spatial params if available
    _tid = out["tile_id"] or record.get("mgrs_tile_id")
    _crs = out["crs"]
    _tfm = out["transform"]
    _w = out["width"]
    _h = out["height"]
    if _tid and _crs and _tfm and _w and _h:
        _rx = abs(float(_tfm[0]))
        _ry = abs(float(_tfm[4])) if len(_tfm) >= 5 else _rx
        _computed = make_grid_id(
            str(_tid), str(_crs), list(_tfm), int(_w), int(_h),
            resolution=[_rx, _ry], version=GRID_ID_VERSION,
        )
        _existing = record.get("grid_id")
        if _existing and _existing != _computed:
            # Legacy Zarr stores used hardcoded strings (e.g. "17MQV_native_30m");
            # new records use SHA-256 hashes.  DEBUG-level only to avoid noise.
            logger.debug(
                "grid_id updated for %s: legacy=%s -> computed=%s",
                _tid, _existing, _computed,
            )
        out["grid_id"] = _computed
        out["grid_version"] = GRID_ID_VERSION
        out["resolution_x"] = round(_rx, _GRID_ROUND_PRECISION)
        out["resolution_y"] = round(_ry, _GRID_ROUND_PRECISION)
        out["grid_name"] = record.get("grid_name") or _format_grid_name(str(_tid), list(_tfm), str(_crs))
    else:
        _legacy_grid = record.get("grid_id")
        if _legacy_grid and not out.get("grid_name"):
            out["grid_name"] = str(_legacy_grid)

    # Ensure bands is always a JSON string
    if out["bands"] is not None and not isinstance(out["bands"], str):
        out["bands"] = _json.dumps(out["bands"])

    # Ensure processing_variant_json is always a JSON string
    _pvj = out.get("processing_variant_json")
    if _pvj is not None and not isinstance(_pvj, str):
        out["processing_variant_json"] = _json.dumps(_pvj, sort_keys=True, ensure_ascii=False)

    # Auto-compute item_path if not provided (for monthly workflow)
    if not out.get("item_path"):
        _item_id = out.get("item_id")
        _product_label = out.get("product_label")
        _tile_id = out.get("tile_id")

        if _tile_id and _product_label and _item_id:
            out["item_path"] = f"items/{_product_label}/{_item_id}.json"
            logger.debug(
                "Auto-computed item_path for item_id=%s: %s",
                _item_id, out["item_path"],
            )
        elif not _item_id:
            logger.debug(
                "Cannot auto-compute item_path: item_id is None "
                "(product_type=%s, tile_id=%s). "
                "Workflows with product-type-specific item generation "
                "should compute this manually.",
                out.get("product_type"), _tile_id,
            )

    return out


# ---------------------------------------------------------------------------
# Path rebasing (per-tile -> global catalog)
# ---------------------------------------------------------------------------

# Catalog columns that hold filesystem-relative paths to assets / STAC items.
CATALOG_PATH_COLUMNS: tuple[str, ...] = (
    "zarr_path", "view_path", "cog_path", "preview_path", "item_path", "registration_path",
)


def deduplicate_catalog(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize times to UTC and keep the latest row per track, asset and period."""
    if df.empty:
        return df
    for field in ("datetime", "start_datetime", "end_datetime"):
        if field in df:
            df[field] = pd.to_datetime(df[field], format="mixed", utc=True, errors="coerce").dt.tz_localize(None)
    keys = df.reindex(columns=[
        "tile_id", "flight_direction", "product_type", "geometry_group_id",
        "datetime", "month", "zarr_group",
    ]).copy()
    if "mgrs_tile_id" in df:
        keys["tile_id"] = keys["tile_id"].fillna(df["mgrs_tile_id"])
    # Legacy static IDs append the number of bursts, not a different track.
    geometry = keys["geometry_group_id"].astype("string").str.replace(
        r"^.*_TK(\d+)(?:_N\d+)?$", r"\1", regex=True,
    )
    if "track" in df:
        geometry = geometry.fillna(df["track"].astype("string").str.replace(r"\.0$", "", regex=True))
    keys["geometry_group_id"] = geometry
    keys["zarr_group"] = keys["zarr_group"].astype("string").fillna("").str.strip("/")

    # A monthly composite can get a new representative date on replacement.
    monthly = keys["product_type"].isin(["smonthly", "monthly"]) & keys["month"].notna()
    static = keys["product_type"].eq("static")
    keys.loc[monthly | static, "datetime"] = pd.NaT
    keys.loc[static | keys["datetime"].notna(), "month"] = None

    # One store/group has one active variant. Its path survives a replacement
    # even when older rows lack a processing signature or use a tile prefix.
    asset = pd.Series(index=df.index, dtype="string")
    if "zarr_path" in df:
        asset = df["zarr_path"].astype("string").str.replace("\\", "/", regex=False)
        asset = pd.Series(
            [path.removeprefix(f"{tile}/") if isinstance(path, str) else path
             for path, tile in zip(asset, keys["tile_id"])],
            index=df.index, dtype="string",
        )
    for field in ("view_path", "processing_signature", "product_label", "item_id"):
        if field in df:
            asset = asset.fillna(df[field])
    keys["asset"] = asset
    if "registration_path" in df and "item_id" in df:
        keys["registration"] = df["item_id"].where(df["registration_path"].notna())
    return df.loc[~keys.duplicated(keep="last")]


def read_tile_catalog_for_merge(path: str | Path) -> pd.DataFrame:
    """Preserve legacy tile-relative production paths in incremental catalogs."""
    frame = pd.read_parquet(path)
    if "registration_path" in frame:
        # resync writes external registrations relative to each catalog's parent.
        registered = frame["registration_path"].notna()
        if registered.any():
            frame.loc[registered] = rebase_catalog_paths(frame.loc[registered].copy(), Path(path).parent.name)
    return frame


def merge_workflow_catalogs(global_path: Path, results: dict[str, dict]) -> pd.DataFrame:
    """Require every input catalog, including batches published before a tile failed."""
    paths = [row["catalog_path"] for row in results.values() if row.get("catalog_path")]
    if not paths:
        return pd.DataFrame()
    frames = [pd.read_parquet(global_path)] if global_path.exists() else []
    frames.extend(read_tile_catalog_for_merge(path) for path in paths)
    return deduplicate_catalog(pd.concat(frames, ignore_index=True))


def rebase_catalog_paths(df: "pd.DataFrame", tile_prefix: str) -> "pd.DataFrame":
    """Rebase a per-tile catalog's asset/item paths to be output-root-relative.

    Per-tile catalogs are written with paths relative to their own tile
    directory (scenes / smonthly / static), while the legacy monthly workflow
    already writes paths relative to the output root.  The global catalog
    (consumed by :class:`s1grits.resolver`) must resolve every path against the
    output root, so when merging per-tile catalogs each record is rebased by
    prepending the tile directory's path *relative to the output root*
    (``tile_prefix``, e.g. ``"49QGF"`` or ``"49QGF/merged"``).

    The prefix is prepended only when a value does not already start with it,
    so catalogs in either convention normalise to a single output-root-relative
    form without double-prefixing.  This relies on the output layout in which a
    per-tile product subdirectory (``scenes_*``, ``monthly``, ``items``, ...)
    never shares the leading ``tile_prefix`` segment, making the
    "already prefixed" test unambiguous.

    The DataFrame is modified in place and also returned.
    """
    tile_prefix = str(tile_prefix).replace("\\", "/").strip("/")
    if not tile_prefix or tile_prefix == ".":
        return df
    _lead = tile_prefix + "/"

    def _rebase(v: Any) -> Any:
        if not isinstance(v, str) or not v:
            return v
        p = v.replace("\\", "/")
        if p == tile_prefix or p.startswith(_lead) or Path(p).is_absolute():
            return p
        return posixpath.normpath(_lead + p)

    for col in CATALOG_PATH_COLUMNS:
        if col in df.columns:
            df[col] = df[col].map(_rebase)
    return df


# ---------------------------------------------------------------------------
# Grid name formatting
# ---------------------------------------------------------------------------

def _guess_unit(crs_str: str) -> str:
    """
    Guess the unit of measurement for a CRS.

    Projected CRS (UTM, Web Mercator, etc.) → "m"
    Geographic CRS (WGS84, NAD83, etc.)      → "deg"

    Args:
        crs_str: Any pyproj-recognised CRS string.

    Returns:
        ``"m"`` or ``"deg"``.
    """
    try:
        import pyproj
        _obj = pyproj.CRS.from_user_input(crs_str)
        return "deg" if _obj.is_geographic else "m"
    except Exception:
        return "m"


def _format_grid_name(tile_id: str, transform: list[float], crs_str: str) -> str:
    """
    Build a human-readable grid name with CRS-aware unit suffix.

    Examples:
        UTM 30m:   ``50RKV_native_30m``
        UTM 10m:   ``50RKV_native_10m``
        WGS84:     ``50RKV_native_0.00025deg``
        Non-square: ``50RKV_native_30x20m``
    """
    unit = _guess_unit(crs_str)
    rx = abs(float(transform[0]))
    ry = abs(float(transform[4])) if len(transform) >= 5 else rx
    if abs(rx - ry) < 1e-9:
        suffix = f"{rx:g}{unit}"
    else:
        suffix = f"{rx:g}x{ry:g}{unit}"
    return f"{tile_id}_native_{suffix}"


# ---------------------------------------------------------------------------
# Grid identity helper
# ---------------------------------------------------------------------------

def make_grid_id(
    tile_id: str,
    crs: str,
    transform: list[float],
    width: int,
    height: int,
    resolution: float | list[float] | None = None,
    version: int = 1,
) -> str:
    """
    Generate a stable, deterministic grid identity from spatial parameters.

    Normalises CRS to authority form (EPSG:xxxxx), rounds transform values
    to 9 decimal places, and produces a JSON-sorted SHA-256 payload.
    Different CRS representations (e.g. EPSG:32618, 32618, PROJ string)
    that refer to the same CRS will produce the same hash.

    The hash describes the SPATIAL grid only — not the product type.
    Same grid (tile, CRS, transform, width, height) = same grid_id,
    regardless of whether the data is scenes, static, or monthly.

    Args:
        tile_id: MGRS tile (e.g. "50RKV")
        crs: Any pyproj-recognised CRS string
        transform: Affine geotransform [a, b, c, d, e, f]
        width, height: Grid dimensions in pixels
        resolution: Defaults to both pixel sizes from the affine transform.
        version: Hash algorithm version (bump if rules change)

    Returns:
        12-character hex string (48 bits)
    """
    # Affine iterates over all nine matrix entries; only six define the grid.
    transform = transform[:6]
    if resolution is None:
        resolution = [abs(float(transform[0])), abs(float(transform[4]))]
    return _grid_hash(tile_id, crs, transform, width, height, resolution, version)


def _canonical_grid_pair(first, second, tile_id, crs, transform, width, height) -> str | None:
    """Recognize only the legacy and current IDs of the same declared grid."""
    if any(v is None for v in (tile_id, crs, transform, width, height)):
        return None
    grid = (tile_id, crs, transform[:6], width, height)
    canonical = make_grid_id(*grid)
    legacy = _grid_hash(*grid, resolution=None, version=1)
    return canonical if {first, second} == {canonical, legacy} else None


def _grid_hash(tile_id, crs, transform, width, height, resolution, version):
    """A missing resolution reproduces pre-fix Zarr IDs for compatibility checks."""
    from pyproj import CRS as _CRS

    _crs_obj = _CRS.from_user_input(crs)
    _auth = _crs_obj.to_authority()
    if _auth:
        _crs_norm = f"{_auth[0]}:{_auth[1]}"
    else:
        # Normalise WKT: strip whitespace, uppercase
        _crs_norm = "".join(_crs_obj.to_wkt().split()).upper()

    # Force Python native float (not numpy.float64) for JSON serialisation
    _t_norm = [round(float(v), _GRID_ROUND_PRECISION) for v in transform]

    _payload: dict = {
        "v": version,
        "tile": str(tile_id).upper(),
        "crs": _crs_norm,
        "transform": [float(v) for v in _t_norm],
        "w": int(width),
        "h": int(height),
    }

    if resolution is not None:
        if isinstance(resolution, (list, tuple)):
            _payload["res"] = [round(float(r), _GRID_ROUND_PRECISION) for r in resolution]
        else:
            _payload["res"] = round(float(resolution), _GRID_ROUND_PRECISION)

    _text = _json.dumps(_payload, sort_keys=True, separators=(",", ":"))
    return _hashlib.sha256(_text.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# Resolver helpers
# ---------------------------------------------------------------------------

def filter_complete_records(
    catalog: str | Path | pd.DataFrame,
    schema_version: int = SCHEMA_VERSION,
    require_grid: bool = False,
) -> pd.DataFrame:
    """
    Return only records that are complete and schema-compatible.

    Filters for ``status == 'complete'`` and ``schema_version == schema_version``.
    When ``require_grid=True``, additionally excludes records with null ``grid_id``.

    Accepts a path to a parquet file or an existing DataFrame.
    """
    df = pd.read_parquet(catalog) if isinstance(catalog, (str, Path)) else catalog.copy()
    if "status" not in df.columns or "schema_version" not in df.columns:
        return df  # legacy catalog — return as-is
    mask = (df["status"] == "complete") & (df["schema_version"] == schema_version)
    if require_grid and "grid_id" in df.columns:
        mask &= df["grid_id"].notna()
    return df[mask].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Virtual index — cross-CRS product stacking
# ---------------------------------------------------------------------------

def find_virtual_stack(
    df: pd.DataFrame,
    tile_id: str,
    target_grid_id: str | None = None,
    require_same_processing: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Return products that can be directly stacked AND those that can be
    virtually indexed for a given tile.

    Direct stack:   same tile_id + same grid_id (no reprojection needed)
    Virtual index:  same tile_id + different grid_id (may need reprojection)

    When require_same_processing=True, raises ValueError if the direct-stack
    group contains multiple processing_signatures for the same product_type.

    Args:
        df: Catalog DataFrame (pre-filtered via ``filter_complete_records``).
        tile_id: Target MGRS tile (e.g. ``"50RKV"``).
        target_grid_id: Optional hash to filter the direct-stack group.
        require_same_processing: If True, enforce uniform processing_signature
            within each product_type in the direct-stack group.

    Returns:
        ``(same_grid, virtual)`` tuple of DataFrames.
        ``same_grid`` contains products that share ``target_grid_id``
        (or all non-null grid_id if ``target_grid_id`` is None).
        ``virtual`` contains products on the same tile but different grid_id.

    Raises:
        ValueError: If require_same_processing=True and multiple signatures found.
    """
    _same_tile = df[df["tile_id"] == tile_id]
    if _same_tile.empty:
        return (_same_tile, _same_tile)

    if target_grid_id:
        _same_grid = _same_tile[_same_tile["grid_id"] == target_grid_id]
        _virtual = _same_tile[_same_tile["grid_id"] != target_grid_id]
    else:
        _same_grid = _same_tile[_same_tile["grid_id"].notna()]
        _virtual = pd.DataFrame()

    # Enforce processing_signature consistency
    if require_same_processing and "processing_signature" in _same_grid.columns:
        for pt in _same_grid["product_type"].dropna().unique():
            _pt_df = _same_grid[_same_grid["product_type"] == pt]
            _sigs = _pt_df["processing_signature"].dropna().unique()
            if len(_sigs) > 1:
                raise ValueError(
                    f"require_same_processing=True but product_type '{pt}' "
                    f"on tile '{tile_id}' has {len(_sigs)} distinct "
                    f"processing_signatures: {list(_sigs)}. "
                    f"Filter by processing_signature before stacking."
                )

    return (_same_grid.reset_index(drop=True), _virtual.reset_index(drop=True))


# ---------------------------------------------------------------------------
# Collection ID validation
# ---------------------------------------------------------------------------

def validate_collection_mapping(
    df: pd.DataFrame,
    raise_on_error: bool = True,
) -> list[tuple[str, str, list[str]]]:
    """
    Validate product_type <-> collection_id mapping consistency.

    Checks that all records with a given product_type use the correct
    collection_id according to COLLECTION_PRODUCT_MAPPING.

    Args:
        df: Catalog DataFrame with 'product_type' and 'collection_id' columns.
        raise_on_error: If True, raise ValueError on first violation.
                       If False, collect all errors and return list.

    Returns:
        List of error tuples: [(product_type, expected_cid, [actual_cids]), ...]
        Empty list if no violations found.

    Raises:
        ValueError: If raise_on_error=True and violations are detected.
    """
    if "product_type" not in df.columns or "collection_id" not in df.columns:
        return []

    errors: list[tuple[str, str, list[str]]] = []

    # Build reverse mapping: product_type -> collection_id
    reverse_map = {v: k for k, v in COLLECTION_PRODUCT_MAPPING.items()}

    for product_type, expected_cid in reverse_map.items():
        subset = df[df["product_type"] == product_type]
        if subset.empty:
            continue

        # Find records with wrong collection_id
        wrong = subset[subset["collection_id"] != expected_cid]
        if not wrong.empty:
            bad_cids = sorted(wrong["collection_id"].dropna().unique().tolist())
            errors.append((product_type, expected_cid, bad_cids))

            if raise_on_error:
                raise ValueError(
                    f"Collection mapping violation detected:\n"
                    f"  product_type='{product_type}' expects collection_id='{expected_cid}'\n"
                    f"  but found: {bad_cids}\n"
                    f"  Affected rows: {len(wrong)}"
                )

    if not raise_on_error:
        for product_type, expected_cid, bad_cids in errors:
            logger.warning(
                "Collection mapping violation: product_type='%s' expected '%s' but found %s",
                product_type, expected_cid, bad_cids,
            )

    return errors
