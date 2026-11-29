"""Describe all completed Q1 comparison groups without treating pixels as replicates."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from functools import partial
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

GROUP = ['platform', 'pair_type', 'family', 'orbit_pair_id']
IDENTITY = GROUP + ['role']
METRICS = ['mean_diff', 'abs_mean_diff', 'mean_abs_diff', 'SD_delta', 'RMSD',
           'pair_gt1', 'pair_gt5', 'loyo_mean_gain', 'mean_abs_minus_abs_mean']
SUMS = ['n_pixels', 'sum', 'sum_abs', 'sum_square', 'positive_pixels', 'negative_pixels', 'zero_pixels']
SUPPORT = ['grid_pixels', 'static_frame_pixels', 'zero_pair_grid_pixels', 'one_pair_pixels',
           'qualified_pixels', 'valid_pixel_pairs', 'qualified_pixel_pairs', 'loyo_pixels', 'loyo_pixel_folds']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--workers', type=int, choices=[1, 2, 4], default=1)
    args = parser.parse_args()
    summarize(args.input, args.out, args.workers)


def summarize(source, out, workers=1):
    source, out = Path(source), Path(out)
    contract = json.loads((source/'contract.json').read_text())
    accepted = json.loads((source/'full_acceptance.json').read_text())
    contract_hash = digest(source/'contract.json')
    assert accepted['passed'] and accepted['contract_sha256'] == contract_hash
    blocks = contract['blocks']
    assert len(blocks) == accepted['blocks'] and len({tuple(b) for b in blocks}) == len(blocks)
    comparison = pd.read_csv(source/'comparison_support.csv')
    pairs = pd.read_csv(source/'pairs.csv')
    assert not comparison.duplicated(GROUP).any() and int(comparison.pairs.sum()) == len(pairs) == accepted['pairs']
    assert set(map(tuple, pairs[GROUP].drop_duplicates().to_numpy())) <= set(map(tuple, comparison[GROUP].to_numpy()))
    counts = pairs.groupby(GROUP).size().to_dict()
    directions = pairs.groupby(GROUP).difference_direction.agg(lambda s: '|'.join(sorted(set(s)))).to_dict()
    assert all('|' not in value for value in directions.values()), 'A comparison has inconsistent signed differences'
    for row in comparison.itertuples(index=False):
        key = tuple(getattr(row, name) for name in GROUP)
        assert int(row.pairs) == counts.get(key, 0)
    area = abs(contract['grid']['transform'][0]*contract['grid']['transform'][4])/1e6
    rows, support_rows, provenance = [], [], []
    positive_groups = {key for key, n in counts.items() if n}
    worker = partial(summarize_block, source=source, contract=contract, contract_hash=contract_hash,
                     comparison=comparison, directions=directions, positive_groups=positive_groups)
    with (ProcessPoolExecutor(max_workers=workers) if workers > 1 else nullcontext()) as pool:
        results = pool.map(worker, blocks) if pool else map(worker, blocks)
        for block_rows, block_support, block_provenance in results:
            rows.extend(block_rows)
            support_rows.extend(block_support)
            provenance.extend(block_provenance)
    out.mkdir(parents=True, exist_ok=True)
    keys = IDENTITY+['catalogue_pairs', 'difference_direction']
    block = add_descriptive_columns(pd.DataFrame(rows), area)
    grouped = block.groupby(keys+['metric'], sort=True, dropna=False)
    tile = grouped[SUMS].sum().join(grouped['min'].min()).join(grouped['max'].max()).reset_index()
    tile = add_descriptive_columns(tile, area)
    block_support = pd.DataFrame(support_rows)
    tile_support = block_support.groupby(keys, sort=True, dropna=False)[SUPPORT].sum().reset_index()
    assert tile_support.grid_pixels.eq(int(np.prod(contract['grid']['shape']))).all()
    for table in [block_support, tile_support]:
        table['qualified_area_km2'] = table.qualified_pixels*area
        table['loyo_area_km2'] = table.loyo_pixels*area
    for name, table in [('block_summary', block), ('tile_summary', tile),
                        ('support_by_block', block_support), ('support_by_tile', tile_support)]:
        table.to_csv(out/(name+'.csv'), index=False)
    for level, table, dimensions in [('block', block, ['block_y', 'block_x']+keys), ('tile', tile, keys)]:
        selected = table[table.metric.isin(['abs_mean_diff', 'mean_abs_diff', 'mean_abs_minus_abs_mean'])]
        baseline = selected.pivot(index=dimensions, columns='metric', values='mean').reset_index()
        sample = selected[selected.metric.eq('mean_abs_diff')][dimensions+['n_pixels', 'area_km2']]
        baseline.merge(sample, on=dimensions, validate='one_to_one').to_csv(out/f'baseline_difference_by_{level}.csv', index=False)
    pd.DataFrame(provenance).to_csv(out/'input_array_provenance.csv', index=False)
    receipts = {str(source/f'y{by}_x{bx}'/'complete.json'): digest(source/f'y{by}_x{bx}'/'complete.json') for by, bx in blocks}
    sources = {str(source/name): digest(source/name) for name in ['contract.json','full_acceptance.json','comparison_support.csv','pairs.csv']}
    scope = dict(passed=True, tile_id=contract.get('tile_id'), stage='Q1_all_comparison_descriptive_summary',
        created_utc=datetime.now(timezone.utc).isoformat(), source=str(source), blocks=len(blocks), workers=workers,
        catalogue_comparisons=len(comparison), comparison_role_groups=len(comparison)*2,
        zero_pair_comparisons=int(comparison.pairs.eq(0).sum()), arrays_read=len(provenance),
        input_contract_sha256=contract_hash, input_metadata_sha256=sources, complete_receipts_sha256=receipts,
        source_sha256=digest(Path(__file__)), array_read_scope='Only saved 1D metrics, n_pairs and loyo_n_folds; annual moments not read',
        hash_scope='Metadata/receipts freshly hashed; NPZ hashes copied from completed computation receipts, not recomputed',
        numerical_checks=['abs_mean_diff=abs(mean_diff)','RMSD squared decomposition','mean_abs_diff>=abs_mean_diff',
                          'qualified counts match block receipts','LOYO fold support','all frozen groups retained including zero catalogue pairs'],
        estimand='Equal-weight eligible-pixel descriptive census within each platform/pair type/family/orbit pair/polarization',
        spatial_sd='Population spatial standard deviation of pixel metrics; not standard error or pairwise SD_delta',
        difference_direction='Read from pairs.csv: ASC_DESC uses ASC minus DESC; other comparisons use right minus left, whose labels specify track/platform or later minus earlier',
        old_new_comparison='abs_mean_diff and mean_abs_diff computed from the same new-input differences and same qualified pixels; not a historical-archive numerical comparison',
        zero_pair_grid_pixels='Includes pixels excluded by frozen static/track masks as well as missing dynamic support; not a count of bad observations',
        loyo='Saved frozen retrospective held-out-year offset diagnostic; no future forecast or ecological accuracy claim',
        limits=['No inferential p-values, confidence intervals, quantile approximation or figures',
                'Groups overlap spatially; their eligible areas cannot be summed as unique ground coverage',
                'Cross-track and 12-day within-track differences retain unequal lag and possible physical surface changes'],
        outputs_sha256={p.name:digest(p) for p in out.glob('*.csv')})
    (out/'summary_acceptance.json').write_text(json.dumps(scope, indent=2)+'\n', encoding='utf-8')
    return scope


def summarize_block(block, source, contract, contract_hash, comparison, directions, positive_groups):
    by, bx = block
    rows, support_rows, provenance = [], [], []
    folder = source/f'y{by}_x{bx}'
    receipt_path = folder/'complete.json'
    receipt = json.loads(receipt_path.read_text())
    assert receipt['passed'] and receipt['contract_sha256'] == contract_hash and receipt['block'] == [by, bx]
    assert receipt['shape'] == [min(512, contract['grid']['shape'][0]-by*512),
                                min(512, contract['grid']['shape'][1]-bx*512)]
    pixels = int(np.prod(receipt['shape']))
    summaries = {tuple(r[name] for name in IDENTITY): r for r in receipt['summaries']}
    assert len(summaries) == len(receipt['summaries'])
    assert set(summaries) == {(*key, role) for key in positive_groups for role in ['vv', 'vh']}
    names = set()
    for comparison_row in comparison.itertuples(index=False):
        key = tuple(getattr(comparison_row, name) for name in GROUP)
        for role in ['vv', 'vh']:
            identity = dict(zip(IDENTITY, (*key, role)))
            meta = dict(block_y=by, block_x=bx, **identity, catalogue_pairs=int(comparison_row.pairs),
                        difference_direction=directions.get(key, 'not_applicable_no_pairs'))
            if comparison_row.pairs:
                stem = '_'.join((*key, role))
                name = stem+'.npz'
                if name not in receipt['files']:
                    name = '_'.join((*key[:3], role))+'.npz'
                assert name in receipt['files'] and name not in names
                names.add(name)
                path = folder/name
                with np.load(path) as payload:
                    data = {metric: payload[metric] for metric in METRICS[:-1]}
                    data.update(n_pairs=payload['n_pairs'], loyo_n_folds=payload['loyo_n_folds'])
                assert all(value.shape == (pixels,) for value in data.values())
                good = data['n_pairs'] >= 2
                assert int(good.sum()) == summaries[(*key, role)]['qualified_pixels']
                np.testing.assert_allclose(data['abs_mean_diff'][good], np.abs(data['mean_diff'][good]), atol=1e-10, rtol=0)
                np.testing.assert_allclose(data['RMSD'][good]**2, data['mean_diff'][good]**2 +
                    (data['n_pairs'][good]-1)/data['n_pairs'][good]*data['SD_delta'][good]**2, atol=1e-8, rtol=1e-10)
                data['mean_abs_minus_abs_mean'] = data['mean_abs_diff']-data['abs_mean_diff']
                assert (data['mean_abs_minus_abs_mean'][good] >= -1e-9).all()
                n, folds = data['n_pairs'], data['loyo_n_folds']
                assert np.isfinite(n).all() and (n >= 0).all() and (n <= comparison_row.pairs).all()
                assert ((folds == 0) | ((folds >= 3) & (folds <= len(contract['years'])))).all()
                assert not ((folds > 0) & ~good).any()
                record = dict(grid_pixels=pixels, static_frame_pixels=receipt['static_frame_pixels'],
                    zero_pair_grid_pixels=int((n == 0).sum()), one_pair_pixels=int((n == 1).sum()),
                    qualified_pixels=int(good.sum()), valid_pixel_pairs=int(n.sum()),
                    qualified_pixel_pairs=int(n[good].sum()), loyo_pixels=int((folds > 0).sum()),
                    loyo_pixel_folds=int(folds.sum()))
                for metric in METRICS:
                    keep = good & (folds > 0) if metric == 'loyo_mean_gain' else good
                    assert np.isfinite(data[metric][keep]).all(), (folder.name, name, metric)
                    rows.append({**meta, 'metric': metric, **moments(data[metric][keep])})
                provenance.append(dict(block_y=by, block_x=bx, **identity, path=str(path),
                    bytes=path.stat().st_size, recorded_file_sha256=receipt['files'][name],
                    recorded_array_sha256=summaries[(*key, role)]['array_sha256'],
                    complete_receipt_sha256=digest(receipt_path)))
            else:
                record = dict.fromkeys(SUPPORT, 0)
                record.update(grid_pixels=pixels, static_frame_pixels=receipt['static_frame_pixels'], zero_pair_grid_pixels=pixels)
                rows.extend({**meta, 'metric': metric, **moments(np.array([]))} for metric in METRICS)
            support_rows.append({**meta, **record})
    assert names == set(receipt['files']), 'Unaccounted Q1 output file'
    print(json.dumps(dict(completed_block=[by, bx],comparisons=len(comparison)*2)), flush=True)
    return rows, support_rows, provenance


def moments(values):
    return dict(n_pixels=len(values), sum=float(values.sum()), sum_abs=float(np.abs(values).sum()),
                sum_square=float(np.square(values).sum()), positive_pixels=int((values > 0).sum()),
                negative_pixels=int((values < 0).sum()), zero_pixels=int((values == 0).sum()),
                min=float(values.min()) if len(values) else np.nan,
                max=float(values.max()) if len(values) else np.nan)


def add_descriptive_columns(table, area):
    denominator = table.n_pixels.replace(0, np.nan)
    table['mean'] = table['sum']/denominator
    table['mean_abs'] = table.sum_abs/denominator
    table['spatial_sd'] = np.sqrt(np.maximum(0, table.sum_square/denominator-table['mean']**2))
    table['area_km2'] = table.n_pixels*area
    for sign in ['positive', 'negative', 'zero']:
        table[sign+'_fraction'] = table[sign+'_pixels']/denominator
    return table


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == '__main__':
    main()
