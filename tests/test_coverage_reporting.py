"""Coverage reports accept both canonical and historical catalog tile names."""
import pandas as pd
import pytest

from s1grits.analysis.reporting import (
    analyze_temporal_gaps, generate_coverage_report, get_tile_statistics,
)


@pytest.mark.parametrize('tile_column', ['tile_id', 'mgrs_tile_id'])
def test_catalog_tile_names(tmp_path, tile_column):
    pd.DataFrame({tile_column: ['17MPU', '17MPU', '17MQV'],
                  'datetime': ['2026-01-01', '2026-03-01', '2026-02-01'],
                  'flight_direction': ['ASCENDING'] * 3}).to_parquet(tmp_path / 'catalog.parquet')
    report = generate_coverage_report(tmp_path)
    assert report['success'], report['message']
    assert report['overall']['total_records'] == 3
    assert report['overall']['tile_count'] == 2
    assert report['overall']['date_range'] == ('2026-01-01', '2026-03-01')
    tiles = {row['tile_id']: row for row in report['tiles']}
    assert tiles['17MPU']['missing_list'] == ['2026-02']
    assert tiles['17MQV']['missing_months'] == 0


@pytest.mark.parametrize('tile,direction,product', [
    ('tile_id', 'flight_direction', 'product_type'),
    ('mgrs_tile_id', 'direction', 'output_type'),
])
def test_months_by_direction_ignore_static_and_duplicates(tmp_path, tile, direction, product):
    df = pd.DataFrame({
        tile: ['17MPU'] * 5 + ['17MQV'],
        direction: ['ASCENDING'] * 4 + ['DESCENDING', None],
        product: ['scenes'] * 3 + ['static', 'scenes', 'static'],
        'datetime': ['2026-01-01', '2026-01-10', '2026-03-01', None, '2026-02-01', '2025-01-01'],
    })
    df.to_parquet(tmp_path / 'catalog.parquet')
    report = generate_coverage_report(tmp_path)
    assert report['success'], report['message']
    assert report['overall']['total_records'] == 6
    assert report['overall']['date_range'] == ('2026-01-01', '2026-03-01')
    asc, desc, static = report['tiles']
    assert asc['records'] == 4 and asc['months'] == 2
    assert asc['missing_list'] == ['2026-02']
    assert asc['completeness'] == pytest.approx(200 / 3)
    assert desc['months'] == 1 and desc['completeness'] == 100
    assert static['months'] == 0 and static['completeness'] is None
    assert report['gaps']['tiles_complete'] == 1
    gaps = analyze_temporal_gaps(df, '17MPU', 'ASCENDING')
    assert gaps['completeness'] == asc['completeness']
    stats = get_tile_statistics(df, '17MPU')
    assert stats['months'] == 3 and stats['directions']['ASCENDING']['months'] == 2
    assert get_tile_statistics(df, '17MQV')['date_range'] == (None, None)


def test_missing_datetime_reports_schema_error():
    gaps = analyze_temporal_gaps(pd.DataFrame({'tile_id': ['17MPU']}))
    assert not gaps['has_gaps'] and 'datetime' in gaps['error']
