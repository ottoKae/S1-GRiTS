"""
Reporting API for data coverage analysis

This module provides functions for generating coverage reports,
analyzing temporal gaps, and computing statistics from catalog data.

Functions:
    generate_coverage_report: Generate comprehensive coverage report
    analyze_temporal_gaps: Analyze temporal gaps in time series
    get_tile_statistics: Get statistics for a specific tile
"""

from pathlib import Path
from typing import Any, Dict, Union, Optional
import pandas as pd


def generate_coverage_report(output_dir: Union[str, Path], *, tile_id=None, direction=None) -> Dict[str, Any]:
    """
    Generate comprehensive coverage report from catalog

    Counts distinct months in dynamic record dates. A single record may point
    to a multi-month asset whose internal time axis is not inspected.

    Args:
        output_dir: Output directory containing catalog.parquet
        tile_id: Optional MGRS tile selection
        direction: Optional orbit direction

    Returns:
        dict: Coverage report with keys:
            - success (bool): Whether operation succeeded
            - message (str): Status message
            - overall (dict): Overall statistics
            - tiles (list): Per-tile coverage information
            - gaps (dict): Temporal gaps analysis

    Example:
        >>> report = generate_coverage_report("./output")
        >>> if report['success']:
        ...     print(f"Total tiles: {report['overall']['tile_count']}")
        ...     for tile in report['tiles']:
        ...         print(f"{tile['tile_id']}: {tile['months']} dated months")
    """
    output_dir = Path(output_dir)
    catalog_path = output_dir / "catalog.parquet"

    if not catalog_path.exists():
        return {
            'success': False,
            'message': f"Catalog not found: {catalog_path}"
        }

    try:
        df = _catalog_records(pd.read_parquet(catalog_path), tile_id, direction)
        if df.empty and tile_id:
            return {'success': False, 'message': f"No data found for tile {tile_id} {direction or ''}"}
        stats = _date_stats(df)
        overall = {
            'total_records': len(df),
            'tile_count': df['tile_id'].nunique(),
            'date_range': stats['date_range'],
            'total_months': stats['months'],
            'directions': df['flight_direction'].dropna().unique().tolist(),
        }

        tile_coverage = []
        for (tile, direction), group in df.groupby(['tile_id', 'flight_direction'], dropna=False):
            gaps = _month_gaps(group['datetime'])
            info = {
                'tile_id': tile,
                'records': len(group),
                'months': gaps['present_months'],
                'expected_months': gaps['total_months'],
                'missing_months': gaps['missing_months'],
                'completeness': gaps['completeness'],
                'start_date': gaps['date_range'][0],
                'end_date': gaps['date_range'][1],
                'missing_list': gaps['missing_list'],
            }
            if pd.notna(direction):
                info['direction'] = direction
            tile_coverage.append(info)

        dated = [row for row in tile_coverage if row['months']]
        tiles_with_gaps = [row for row in dated if row['missing_months']]
        gaps_summary = {
            'total_tiles': len(tile_coverage),
            'tiles_with_gaps': len(tiles_with_gaps),
            'tiles_complete': len(dated) - len(tiles_with_gaps),
            'gap_details': tiles_with_gaps,
        }

        return {
            'success': True,
            'message': f"Coverage report generated for {len(tile_coverage)} tile-direction combinations",
            'overall': overall,
            'tiles': tile_coverage,
            'gaps': gaps_summary
        }

    except Exception as e:
        return {
            'success': False,
            'message': f"Failed to generate coverage report: {str(e)}"
        }


def analyze_temporal_gaps(catalog_df: pd.DataFrame, tile_id: Optional[str] = None,
                         direction: Optional[str] = None) -> Dict[str, Any]:
    """
    Analyze temporal gaps in time series

    Count UTC months represented by dynamic catalog records, without opening assets.

    Args:
        catalog_df: Catalog DataFrame with datetime column
        tile_id: Optional tile ID to filter by
        direction: Optional direction to filter by

    Returns:
        dict: Gap analysis with keys:
            - has_gaps (bool): Whether gaps exist
            - total_months (int): Total months in range
            - present_months (int): Months with data
            - missing_months (int): Number of missing months
            - completeness (float or None): Percentage, unavailable without dated records
            - missing_list (list): List of missing month strings
            - date_range (tuple): (start_date, end_date)

    Example:
        >>> df = pd.read_parquet("output/catalog.parquet")
        >>> gaps = analyze_temporal_gaps(df, tile_id="50RKV", direction="ASCENDING")
        >>> if gaps['has_gaps']:
        ...     print(f"Missing {gaps['missing_months']} months")
    """
    if 'datetime' not in catalog_df:
        return {'has_gaps': False, 'error': 'No datetime column in catalog'}
    df = _catalog_records(catalog_df, tile_id, direction)
    return _month_gaps(df['datetime'])


def get_tile_statistics(catalog_df: pd.DataFrame, tile_id: str) -> Dict[str, Any]:
    """
    Get statistics for a specific tile

    Computes detailed statistics for a single tile, including per-direction
    coverage if applicable.

    Args:
        catalog_df: Catalog DataFrame
        tile_id: MGRS tile ID

    Returns:
        dict: Tile statistics with keys:
            - tile_id (str): Tile ID
            - total_records (int): Total number of records
            - date_range (tuple): (start_date, end_date)
            - months (int): Number of unique months
            - directions (dict): Per-direction statistics (if applicable)

    Example:
        >>> df = pd.read_parquet("output/catalog.parquet")
        >>> stats = get_tile_statistics(df, "50RKV")
        >>> print(f"Tile {stats['tile_id']} has {stats['total_records']} records")
    """
    tile = _catalog_records(catalog_df, tile_id)
    if tile.empty:
        return {'tile_id': tile_id, 'error': 'No data found for this tile'}

    stats = {'tile_id': tile_id, 'total_records': len(tile), **_date_stats(tile)}
    stats['directions'] = {
        direction: {'records': len(group), **_date_stats(group)}
        for direction, group in tile.groupby('flight_direction')
    }
    return stats


def _catalog_records(df, tile_id=None, direction=None):
    """Select current or legacy record fields without reading the underlying assets."""
    aliases = {'tile_id': 'mgrs_tile_id', 'flight_direction': 'direction', 'product_type': 'output_type'}
    records = pd.DataFrame(index=df.index)
    for name, legacy in aliases.items():
        records[name] = df.get(name, df.get(legacy))
    dates = pd.to_datetime(df['datetime'], format='mixed', utc=True, errors='coerce')
    records['datetime'] = dates.dt.tz_localize(None).mask(records['product_type'] == 'static')
    if tile_id:
        records = records[records['tile_id'] == tile_id]
    if direction:
        records = records[records['flight_direction'] == direction]
    return records


def _date_stats(df):
    dates = df['datetime'].dropna()
    return {
        'date_range': (dates.min().date().isoformat(), dates.max().date().isoformat())
                      if len(dates) else (None, None),
        'months': dates.dt.to_period('M').nunique(),
    }


def _month_gaps(dates):
    months = pd.PeriodIndex(dates.dropna(), freq='M').unique().sort_values()
    expected = pd.period_range(months[0], months[-1], freq='M') if len(months) else months
    missing = expected.difference(months)
    return {
        'has_gaps': bool(len(missing)),
        'total_months': len(expected),
        'present_months': len(months),
        'missing_months': len(missing),
        'completeness': 100 * len(months) / len(expected) if len(expected) else None,
        'missing_list': missing.astype(str).tolist(),
        'date_range': (str(months[0]), str(months[-1])) if len(months) else (None, None),
    }
