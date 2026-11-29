"""New Figure 7: frozen Q1 maps and joint LIA/ANF summaries; no image downloads.

Run with --sources SOURCES_REMOTE.json --out a-new-output-directory.
The source list contains {"q1": "...", "geometry": "..."} for each study tile.
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from matplotlib.colors import Normalize
import numpy as np
import pandas as pd

from q1_geometry_association import COMPARISONS, sha, write_json


METRICS = {'mean_abs_diff': r'$A_\Delta$ (dB)',
           'abs_mean_diff': r'$|\mu_\Delta|$ (dB)'}
MAP_METRICS = {**METRICS, 'loyo_mean_gain': 'LOYO gain (dB)'}
GAIN_LIMIT = 2.
LIA_WIDTH = 1.
LIA_EDGES = np.arange(0., 90.+LIA_WIDTH, LIA_WIDTH)
ANF_WIDTH = 0.05
ANF_DETAIL_MAX = 6.
COLOR_MAX = 6.
PLATFORM = 'Sentinel-1A'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sources', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--roles', nargs='+', choices=['vv', 'vh'], default=['vv', 'vh'])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--spatial-only', action='store_true', help='Draw spatial comparisons without geometry bins')
    mode.add_argument('--geometry-only', action='store_true', help='Draw only the five cross-track spatial/LIA/ANF groups')
    args = parser.parse_args()
    sources = [open_source(Path(s['q1']), Path(s['geometry']))
               for s in json.loads(args.sources.read_text(encoding='utf-8'))]
    if sorted(s['tile'] for s in sources) != ['17MPU', '17MQV']:
        raise ValueError('Figure 7 requires one source for each of 17MPU and 17MQV')
    sources.sort(key=lambda s: s['tile'])
    # A new folder prevents an incomplete rerun from mixing with accepted figures.
    args.out.mkdir(parents=True, exist_ok=False)
    plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans'], 'font.size': 8,
                         'axes.labelsize': 8, 'axes.titlesize': 8,
                         'xtick.labelsize': 7, 'ytick.labelsize': 7,
                         'axes.linewidth': .6, 'pdf.fonttype': 42,
                         'svg.fonttype': 'none'})
    summaries = []
    for role in dict.fromkeys(args.roles):
        cross, within = [], []
        for source in sources:
            for kind, family, pair in COMPARISONS[source['tile']]:
                result = prepare_group(source, kind, family, pair, role, args.out,
                                       with_geometry=not args.spatial_only)
                cross.append(result)
            for track in ([] if args.geometry_only else source['tracks']):
                direction = 'ASC' if track.startswith('ASC') else 'DESC'
                result = prepare_group(source, f'{direction}_{direction}',
                                       'nonshared_phase0', track, role, args.out)
                within.append(result)
        if not args.spatial_only:
            for metric in METRICS:
                draw_cross(cross, metric, role, args.out)
                draw_cross(cross, metric, role, args.out, full_anf=True)
                if within:
                    draw_within(within, metric, role, args.out)
        if not args.geometry_only:
            draw_spatial_comparison(cross, role, 'cross_track', args.out)
            draw_spatial_comparison(within, role, 'within_track', args.out)
        summaries.extend(r['summary'] for r in cross + within)
        pd.DataFrame(summaries).to_csv(args.out/'pixel_summary.csv', index=False)
    pd.DataFrame(summaries).to_csv(args.out/'pixel_summary.csv', index=False)
    write_json(args.out/'figure_receipt.json', dict(
        status='rendered_pending_visual_review', source_script_sha256=sha(Path(__file__)),
        source_list_sha256=sha(args.sources), platform=PLATFORM, roles=args.roles,
        sources=[s['identity'] for s in sources], lia_bin_edges=LIA_EDGES.tolist(),
        anf_bin_width=ANF_WIDTH, anf_detail_range=[0, ANF_DETAIL_MAX],
        anf_full_view='symlog axes, linear threshold 1; all bins retained', color_range_dB=[0, COLOR_MAX],
        spatial_only=args.spatial_only, geometry_only=args.geometry_only,
        loyo_color_range_dB=[-GAIN_LIMIT, GAIN_LIMIT],
        map_storage='float32 display copies; summaries and bins use float64 inputs',
        map_support='n_pairs >= 2; no geometry filtering',
        loyo_support='finite frozen gain and >= 3 eligible years, each with >= 2 same-year pairs; separate pixel denominator',
        geometry_support='map support and both fixed track geometries valid with positive finite ANF',
        statistics='Equal-pixel means; no new pairing, LOYO, or correlation calculation',
        figures=[p.name for p in sorted(args.out.glob('*.pdf'))]))


def open_source(q1, geometry):
    qc = json.loads((q1/'contract.json').read_text())
    gc = json.loads((geometry/'contract.json').read_text())
    accepted = json.loads((q1/'full_acceptance.json').read_text())
    qhash = sha(q1/'contract.json')
    assert accepted['passed'] and accepted['contract_sha256'] == qhash
    assert gc['tile_id'] in COMPARISONS
    assert qc.get('tile_id', gc['tile_id']) == gc['tile_id']
    assert all(qc['grid'][key] == gc['grid'][key] for key in ['shape', 'transform', 'crs'])
    shape = tuple(qc['grid']['shape'])
    a, b, _, d, e, _ = qc['grid']['transform']
    assert a > 0 and e < 0 and b == d == 0 and qc['grid']['crs'] == 'EPSG:32717'
    expected = [(y, x) for y in range((shape[0]+511)//512)
                for x in range((shape[1]+511)//512)]
    assert sorted(map(tuple, qc['blocks'])) == expected
    blocks = {}
    for y, x in expected:
        receipt = json.loads((q1/f'y{y}_x{x}'/'complete.json').read_text())
        assert receipt['passed'] and receipt['contract_sha256'] == qhash
        assert receipt['shape'] == [min(512, shape[0]-y*512), min(512, shape[1]-x*512)]
        blocks[(y, x)] = receipt
    tracks, hashes = {}, {}
    for track, files in gc['tracks'].items():
        tracks[track] = {}
        for kind in ['lia', 'anf', 'valid']:
            filename = files[kind]
            hashes[filename] = sha(geometry/filename)
            assert hashes[filename] == gc['files'][filename]
            values = np.load(geometry/filename, mmap_mode='r')
            assert values.shape == shape
            tracks[track][kind] = values
        valid, lia = tracks[track]['valid'], tracks[track]['lia']
        assert valid.dtype == np.bool_
        assert not np.any(valid & (~np.isfinite(lia) | (lia < 0) | (lia > 90)))
    pairs = pd.read_csv(q1/'pairs.csv')
    split = pairs.groupby(['platform', 'pair_type', 'family']).orbit_pair_id.nunique().gt(1).any()
    return dict(q1=q1, tile=gc['tile_id'], grid=qc['grid'], blocks=blocks,
                tracks=tracks, split=split, pairs=pairs, identity=dict(
                    tile=gc['tile_id'], q1=str(q1), geometry=str(geometry),
                    q1_contract_sha256=qhash, geometry_contract_sha256=sha(geometry/'contract.json'),
                    geometry_sha256=hashes, pairs_sha256=sha(q1/'pairs.csv')))


def prepare_group(source, kind, family, pair, role, out, with_geometry=True):
    stem = '_'.join([PLATFORM, kind, family] + ([pair] if source['split'] else []) + [role])
    folder = out/f"{source['tile']}_{pair}_{role}"
    folder.mkdir()
    maps = {m: np.lib.format.open_memmap(folder/f'{m}.npy', mode='w+',
                                       dtype='float32', shape=tuple(source['grid']['shape']))
            for m in MAP_METRICS}
    group = dict(platform=PLATFORM, pair_type=kind, family=family, orbit_pair_id=pair, role=role)
    pairs = source['pairs']
    catalogued = pairs[(pairs.platform == PLATFORM) & (pairs.pair_type == kind)
                       & (pairs.family == family) & (pairs.orbit_pair_id == pair)]
    assert len(catalogued), group
    geometry = None
    if with_geometry and family != 'nonshared_phase0':
        geometry = [source['tracks'][('ASC' if t[0] == 'A' else 'DESC')+t[1:]]
                    for t in pair.split('_')]
    parts = {'lia': [], 'anf': []}
    totals = {m: 0. for m in METRICS}
    clipped = {m: 0 for m in METRICS}
    eligible = common = 0
    gain_count = gain_positive = gain_low = gain_high = 0
    gain_sum = 0.
    source_hashes = {}
    for (by, bx), block in source['blocks'].items():
        path = source['q1']/f'y{by}_x{bx}'/f'{stem}.npz'
        with np.load(path) as saved:
            n = saved['n_pairs']
            values = {m: saved[m] for m in METRICS}
            gain, folds = saved['loyo_mean_gain'], saved['loyo_n_folds']
        h, w = block['shape']
        assert n.shape == (h*w,)
        valid = n >= 2
        gain_valid = np.isfinite(gain)
        assert gain.shape == folds.shape == n.shape
        assert np.array_equal(gain_valid, folds >= 3) and np.all(~gain_valid | valid)
        for metric, data in values.items():
            assert data.shape == n.shape
            assert np.array_equal(np.isfinite(data), valid) and np.all(data[valid] >= 0)
        expected = [r['qualified_pixels'] for r in block['summaries']
                    if all(r[k] == group[k] for k in ['platform', 'pair_type', 'family', 'role'])
                    and r.get('orbit_pair_id', pair) == pair]
        assert expected == [int(valid.sum())]
        source_hashes[f'y{by}_x{bx}/{stem}.npz'] = block['files'][f'{stem}.npz']
        region = np.s_[by*512:by*512+h, bx*512:bx*512+w]
        eligible += int(valid.sum())
        maps['loyo_mean_gain'][region] = gain.reshape(h, w)
        gain_count += int(gain_valid.sum())
        gain_sum += float(gain[gain_valid].sum(dtype=np.float64))
        gain_positive += int((gain[gain_valid] > 0).sum())
        gain_low += int((gain[gain_valid] < -GAIN_LIMIT).sum())
        gain_high += int((gain[gain_valid] > GAIN_LIMIT).sum())
        for metric, data in values.items():
            maps[metric][region] = data.reshape(h, w)
            totals[metric] += float(data[valid].sum(dtype=np.float64))
            clipped[metric] += int((data[valid] > COLOR_MAX).sum())
        if geometry is not None:
            left, right = geometry
            anf1, anf2 = left['anf'][region].ravel(), right['anf'][region].ravel()
            valid &= left['valid'][region].ravel() & right['valid'][region].ravel()
            valid &= np.isfinite(anf1) & np.isfinite(anf2) & (anf1 > 0) & (anf2 > 0)
            common += int(valid.sum())
            for factor, width in [('lia', LIA_WIDTH), ('anf', ANF_WIDTH)]:
                x, y = [track[factor][region].ravel()[valid] for track in geometry]
                parts[factor].append(joint_bins(x, y, {m: v[valid] for m, v in values.items()},
                                                width, last_bin=len(LIA_EDGES)-2 if factor == 'lia' else None))
    for array in maps.values():
        array.flush()
    bins = {}
    if geometry is not None:
        for factor, chunks in parts.items():
            table = pd.concat(chunks).groupby(['x_bin', 'y_bin'], as_index=False).sum()
            assert int(table['count'].sum()) == common
            for metric in METRICS:
                table[metric] = table[f'{metric}_sum']/table['count']
            table.to_csv(folder/f'{factor}_bins.csv', index=False)
            bins[factor] = table
    summary = dict(tile=source['tile'], **group, catalogue_pairs=len(catalogued),
                   eligible_pixels=eligible, geometry_pixels=common if geometry else None,
                   loyo_pixels=gain_count, loyo_mean_gain_mean=gain_sum/gain_count if gain_count else None,
                   loyo_positive_pixel_fraction=gain_positive/gain_count if gain_count else None,
                   loyo_below_color_min=gain_low, loyo_above_color_max=gain_high,
                   loyo_saturated_fraction=(gain_low+gain_high)/gain_count if gain_count else None)
    if geometry is not None:
        summary['excluded_geometry_pixels'] = eligible-common
        summary['geometry_retained_fraction'] = common/eligible if eligible else None
        anf = bins['anf']
        detail = (anf.x_bin*ANF_WIDTH < ANF_DETAIL_MAX) & (anf.y_bin*ANF_WIDTH < ANF_DETAIL_MAX)
        summary['anf_detail_pixels'] = int(anf.loc[detail, 'count'].sum())
        summary['anf_detail_fraction'] = summary['anf_detail_pixels']/common if common else None
    for metric in METRICS:
        summary[f'{metric}_mean'] = totals[metric]/eligible if eligible else None
        summary[f'{metric}_above_color_max'] = clipped[metric]
        summary[f'{metric}_above_color_fraction'] = clipped[metric]/eligible if eligible else None
        for factor, table in bins.items():
            saturated = table[metric] > COLOR_MAX
            summary[f'{factor}_{metric}_saturated_bin_fraction'] = float(saturated.mean()) if len(table) else None
            summary[f'{factor}_{metric}_saturated_support_fraction'] = int(table.loc[saturated, 'count'].sum())/common if common else None
    write_json(folder/'source.json', dict(**summary, grid=source['grid'],
        npz_sha256_from_frozen_receipts=source_hashes,
        validation='Block receipts and loaded NPZ CRC checked; whole NPZ files not rehashed'))
    print(json.dumps(summary), flush=True)
    return dict(folder=folder, grid=source['grid'], summary=summary, bins=bins)


def joint_bins(x, y, values, width, last_bin=None):
    # Float64 indexing preserves narrow ANF bins at large native float32 values.
    indices = np.floor(np.column_stack([x, y]).astype(np.float64)*(1/width)).astype(np.int64)
    if last_bin is not None:
        # np.histogram2d includes exactly 90 degrees in the final LIA bin.
        indices = np.minimum(indices, last_bin)
    cells, inverse, counts = np.unique(indices, axis=0, return_inverse=True, return_counts=True)
    table = pd.DataFrame(dict(x_bin=cells[:, 0], y_bin=cells[:, 1], count=counts))
    for metric, data in values.items():
        table[f'{metric}_sum'] = np.bincount(inverse, weights=data, minlength=len(cells))
    return table


def draw_cross(results, metric, role, out, full_anf=False):
    nrows = 1 if full_anf else 3
    fig, axes = plt.subplots(nrows, len(results), figsize=(7.2047, 3.2 if full_anf else 6.1024),
                             squeeze=False, layout='constrained')
    fig.set_constrained_layout_pads(w_pad=.02, h_pad=.03, wspace=.02, hspace=.06)
    cmap, norm = plt.get_cmap('viridis').with_extremes(bad='#ededed'), Normalize(0, COLOR_MAX)
    anf_upper = max((float(r['bins']['anf'][['x_bin', 'y_bin']].max().max())+1)*ANF_WIDTH
                    if len(r['bins']['anf']) else ANF_WIDTH for r in results)
    for col, result in enumerate(results):
        row = result['summary']
        tracks = [('ASC' if t[0] == 'A' else 'DESC')+str(int(t[1:]))
                  for t in row['orbit_pair_id'].split('_')]
        if not full_anf:
            draw_map(axes[0, col], result, metric, cmap, norm)
        short = [t[0]+str(int(t[1:])) for t in row['orbit_pair_id'].split('_')]
        axes[0, col].set_title(f"{row['tile']}\n{' / '.join(short)}")
        if col:
            axes[0, col].set_ylabel('')
        panels = ([(0, 'anf', ANF_WIDTH, anf_upper, 'ANF')] if full_anf else
                  [(1, 'lia', LIA_WIDTH, 90., 'LIA (°)'), (2, 'anf', ANF_WIDTH, ANF_DETAIL_MAX, 'ANF')])
        for r, factor, width, upper, unit in panels:
            ax = axes[r, col]
            table = result['bins'][factor]
            x, y = table.x_bin.to_numpy()*width, table.y_bin.to_numpy()*width
            vertices = np.stack([np.column_stack([x, y]), np.column_stack([x+width, y]),
                                 np.column_stack([x+width, y+width]), np.column_stack([x, y+width])], axis=1)
            mesh = PolyCollection(vertices, array=table[metric].to_numpy(), cmap=cmap,
                                  norm=norm, edgecolors='none', rasterized=True)
            ax.add_collection(mesh)
            ax.set(xlim=(0, upper), ylim=(0, upper), aspect='equal', facecolor='#ededed',
                   xlabel=f'{tracks[0]}\n{unit}', ylabel=f'Second-track {unit}' if col == 0 else '')
            ax.tick_params(labelleft=(col == 0))
            ax.plot([0, upper], [0, upper], color='.5', ls='--', lw=.5)
            if full_anf:
                ax.set_xscale('symlog', linthresh=1.)
                ax.set_yscale('symlog', linthresh=1.)
                ticks = [v for v in [0, 1, 1e3, 1e6] if v <= upper]
                ax.set_xticks(ticks)
                ax.set_yticks(ticks)
                ax.tick_params(labelsize=8)
            else:
                ax.locator_params(axis='both', nbins=3)
                if factor == 'anf' and row['anf_detail_fraction'] is not None:
                    ax.set_title(f"{row['anf_detail_fraction']:.1%} of pixels", fontsize=7)
        for r in range(nrows):
            axes[r, col].text(0, 1.04, chr(97+r*len(results)+col),
                              transform=axes[r, col].transAxes, fontweight='bold')
    fig.colorbar(matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap), ax=axes,
                 orientation='horizontal', fraction=.04, pad=.04, extend='max', label=METRICS[metric])
    qualifier = ' · ANF full range (symlog axes)' if full_anf else ''
    fig.suptitle(f'{PLATFORM} · {role.upper()} · 2017–2025{qualifier}', fontsize=9)
    suffix = '_anf_full' if full_anf else ''
    save_figure(fig, out/f'figure7_{role}_{metric}{suffix}')


def draw_within(results, metric, role, out):
    fig, axes = plt.subplots(2, 3, figsize=(7.2047, 5.1181), layout='constrained')
    cmap, norm = plt.get_cmap('viridis').with_extremes(bad='#ededed'), Normalize(0, COLOR_MAX)
    for i, (ax, result) in enumerate(zip(axes.flat, results)):
        draw_map(ax, result, metric, cmap, norm)
        row = result['summary']
        ax.set_title(f"{row['tile']} · {row['orbit_pair_id']}")
        ax.text(0, 1.04, chr(97+i), transform=ax.transAxes, fontweight='bold')
    fig.colorbar(matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap), ax=axes,
                 orientation='horizontal', fraction=.04, pad=.04, extend='max', label=METRICS[metric])
    fig.suptitle(f'Within-track · {PLATFORM} · {role.upper()} · 2017–2025', fontsize=9)
    save_figure(fig, out/f'within_track_{role}_{metric}')


def draw_map(ax, result, metric, cmap, norm):
    values = np.load(result['folder']/f'{metric}.npy', mmap_mode='r')
    h, w = result['grid']['shape']
    a, _, x0, _, e, y0 = result['grid']['transform']
    extent = np.array([x0, x0+a*w, y0+e*h, y0])/1000.
    ax.imshow(values, origin='upper', extent=extent, cmap=cmap, norm=norm,
              interpolation='none', rasterized=True)
    ax.set(xlabel='Easting (km)', ylabel='Northing (km)')
    ax.locator_params(axis='both', nbins=2)
    ax.ticklabel_format(style='plain', useOffset=False)


def draw_spatial_comparison(results, role, name, out):
    fig, axes = plt.subplots(3, len(results), figsize=(1.65*len(results)+.6, 6.6),
                             squeeze=False, layout='constrained')
    for row_index, (metric, label) in enumerate(MAP_METRICS.items()):
        is_gain = metric == 'loyo_mean_gain'
        cmap = plt.get_cmap('RdBu' if is_gain else 'viridis').with_extremes(bad='#d9d9d9')
        norm = Normalize(-GAIN_LIMIT, GAIN_LIMIT) if is_gain else Normalize(0, COLOR_MAX)
        for col, result in enumerate(results):
            ax = axes[row_index, col]
            draw_map(ax, result, metric, cmap, norm)
            summary = result['summary']
            if row_index == 0:
                pair = summary['orbit_pair_id'].replace('_', ' / ')
                ax.set_title(f"{summary['tile']}\n{pair}")
            if col:
                ax.set_ylabel('')
            mean = summary[f'{metric}_mean']
            mean_text = 'NA' if mean is None else f'{mean:.3f}'
            ax.set_xlabel(f'Easting (km)\nMean = {mean_text} dB')
            ax.text(0, 1.03, chr(97+row_index*len(results)+col),
                    transform=ax.transAxes, fontweight='bold')
        fig.colorbar(matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap), ax=axes[row_index],
                     shrink=.8, pad=.01, fraction=.025, extend='both' if is_gain else 'max', label=label)
    fig.suptitle(f'{name.replace("_", " ").capitalize()} · {PLATFORM} · {role.upper()} · 2017–2025', fontsize=10)
    save_figure(fig, out/f'spatial_{name}_{role}')


def save_figure(fig, stem):
    fig.savefig(stem.with_suffix('.pdf'), dpi=600, facecolor='white')
    fig.savefig(stem.with_suffix('.svg'), dpi=600, facecolor='white')
    fig.savefig(stem.with_suffix('.png'), dpi=600, facecolor='white')
    plt.close(fig)


if __name__ == '__main__':
    main()
