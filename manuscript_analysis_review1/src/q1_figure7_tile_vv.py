"""Compact per-tile VV plates, reusing accepted spatial and fine-bin results."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patheffects as path_effects
from matplotlib.colors import ListedColormap, LogNorm, Normalize, TwoSlopeNorm
from matplotlib.collections import PolyCollection
from matplotlib.patches import Circle
import numpy as np
import pandas as pd
from pyproj import Transformer

from q1_figure7_spatial_geometry import (
    ANF_WIDTH, LIA_WIDTH, PLATFORM, COMPARISONS, open_source, save_figure, sha, write_json,
)


# Preserve zero's neutral colour while positioning ticks on a linear dB axis.
LOYO_PALETTE = ListedColormap(plt.get_cmap('RdBu')(
    TwoSlopeNorm(vmin=-1., vcenter=0., vmax=2.)(np.linspace(-1., 2., 769))),
    name='loyo_zero_at_one_third')

ROWS = [
    ('abs_mean_diff', r'$|\mu_\Delta|$', 'magma', 0., 6.),
    ('mean_abs_diff', r'$A_\Delta$', 'RdYlBu_r', 0., 6.),
    ('SD_delta', r'$\sigma_\Delta$', 'cividis', 0., 6.),
    ('loyo_mean_gain', 'LOYO gain', LOYO_PALETTE, -1., 2.),
    ('lia', 'LIA', 'RdYlBu_r', 0., 6.),
    ('anf', 'ANF', 'RdYlBu_r', 0., 6.),
]
MPU_COLUMNS = [ROWS[i] for i in [0, 2, 3, 1, 4, 5]]
DEM_PALETTE = ListedColormap(plt.get_cmap('gist_earth_r')(np.linspace(.05, 1., 256)), name='gist_earth_r_05_100')
DEM_COLUMN = ('dem', 'DEM', DEM_PALETTE, 0., 6000.)
STATIC_STYLES = {
    'lia': ('YlGnBu', Normalize(0., 90.), [0, 45, 90], 'LIA (°)'),
    'anf': ('viridis', LogNorm(.1, 100.), [.1, 1, 10, 100], 'ANF (log scale)'),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tile', choices=['17MPU', '17MQV'], required=True)
    for name in ['sources', 'spatial', 'geometry', 'out']:
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    entries = json.loads(args.sources.read_text(encoding='utf-8'))
    entry = next(s for s in entries if json.loads(
        (Path(s['geometry'])/'contract.json').read_text())['tile_id'] == args.tile)
    source = open_source(Path(entry['q1']), Path(entry['geometry']))
    for directory in [args.spatial, args.geometry]:
        receipt = json.loads((directory/'figure_receipt.json').read_text())
        assert source['identity'] in receipt['sources']
    assert receipt['anf_bin_width'] == ANF_WIDTH
    assert np.allclose(np.diff(receipt['lia_bin_edges']), LIA_WIDTH)
    args.out.mkdir(parents=True, exist_ok=False)
    groups, geometry_summary = [], []
    comparisons = [('ASC_ASC' if t.startswith('ASC') else 'DESC_DESC',
                    'nonshared_phase0', t) for t in sorted(source['tracks'])]
    comparisons += sorted(COMPARISONS[args.tile], key=lambda c: c[1] == 'cross')
    for kind, family, pair in comparisons:
        name = f'{args.tile}_{pair}_vv'
        cached = args.spatial/name
        summary = json.loads((cached/'source.json').read_text())
        assert summary['grid'] == source['grid']
        folder = args.out/name
        folder.mkdir()
        sigma = extract_sigma(source, kind, family, pair, summary, folder)
        maps = {metric: cached/f'{metric}.npy' for metric, *_ in ROWS[:4]}
        maps['SD_delta'] = folder/'SD_delta.npy'
        for filename in maps.values():
            assert np.load(filename, mmap_mode='r').shape == tuple(source['grid']['shape'])
        bins, bin_hashes, static = {}, {}, {}
        if family == 'nonshared_phase0':
            static, display = static_geometry(source['tracks'][pair],
                                               np.isfinite(np.load(maps['mean_abs_diff'], mmap_mode='r')))
            geometry_summary.append(dict(tile=args.tile, track=pair, **display))
        if family != 'nonshared_phase0':
            geo_folder = args.geometry/name
            geo_summary = json.loads((geo_folder/'source.json').read_text())
            assert summary['npz_sha256_from_frozen_receipts'] == geo_summary['npz_sha256_from_frozen_receipts']
            for factor in ['lia', 'anf']:
                path = geo_folder/f'{factor}_bins.csv'
                bins[factor] = pd.read_csv(path)
                assert int(bins[factor]['count'].sum()) == geo_summary['geometry_pixels']
                bin_hashes[factor] = sha(path)
            summary['anf_detail_fraction'] = geo_summary['anf_detail_fraction']
        write_json(folder/'source.json', dict(**summary, **sigma,
                   spatial_cache=str(cached), spatial_summary_sha256=sha(cached/'source.json'),
                   geometry_bin_sha256=bin_hashes))
        groups.append(dict(pair=pair, family=family, maps=maps, bins=bins, static=static,
                           summary={**summary, **sigma}))
        print(f'{args.tile} {pair}: sigma and cached inputs verified', flush=True)
    plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans'],
                         'font.size': 8, 'axes.labelsize': 8, 'axes.titlesize': 7,
                         'xtick.labelsize': 6, 'ytick.labelsize': 6, 'axes.linewidth': .45,
                         'pdf.fonttype': 42, 'svg.fonttype': 'none'})
    jobs = [('', groups)] if args.tile == '17MPU' else [('_within', groups[:4]), ('_cross', groups[4:])]
    layouts = {}
    for suffix, subset in jobs:
        fig = draw_wide(args.tile, source['grid'], subset)
        name = f'{args.tile}_VV{suffix}'
        layouts[name] = dict(
            rows=[g['pair'] for g in subset], columns=[r[0] for r in (MPU_COLUMNS if args.tile == '17MPU' else ROWS)],
            size_inches=fig.get_size_inches().tolist())
        fig.savefig(args.out/f'{name}_preview.png', dpi=300, facecolor='white')
        save_figure(fig, args.out/name)
    pd.DataFrame(geometry_summary).to_csv(args.out/'geometry_display_summary.csv', index=False)
    pd.DataFrame([g['summary'] for g in groups]).drop(
        columns=['grid', 'npz_sha256_from_frozen_receipts']).to_csv(args.out/'pixel_summary.csv', index=False)
    write_json(args.out/'figure_receipt.json', dict(
        status='rendered_pending_visual_review', tile=args.tile, platform=PLATFORM, role='vv',
        years=[2017, 2025], source_script_sha256=sha(Path(__file__)), source=source['identity'],
        cached_receipts={str(p): sha(p/'figure_receipt.json') for p in [args.spatial, args.geometry]},
        layouts=layouts,
        ranges_dB={r[0]: list(r[3:]) for r in ROWS},
        geography=('Native UTM images; WGS84 longitude at top-edge midpoint in first row; latitude at left-edge midpoint; no reprojection'
                   if args.tile == '17MPU' else 'Native UTM images; WGS84 longitude at bottom-edge midpoint and latitude at left-edge midpoint; no reprojection'),
        geometry='Existing equal-pixel A_delta bin means; LIA 1 degree; ANF 0.05; ANF axes logarithmic over 0.1-100; no rebinning or smoothing',
        loyo_color_normalization='Linear -1 to 2 dB; equally spaced -1, 0, 1, 2 ticks; neutral colour at zero (one third)',
        within_track_geometry='Frozen per-track spatial maps; valid geometry with positive finite ANF intersected with Q1 eligible pixels',
        static_color_scales=dict(lia=dict(scale='linear', range=[0, 90], units='degrees'),
                                 anf=dict(scale='log', range=[.1, 100], units='dimensionless')),
        statistics='No new pairing, LOYO or association estimates; sample SD read from frozen SD_delta',
        files={p.name: sha(p) for p in args.out.iterdir() if p.suffix in ['.pdf', '.svg', '.png', '.csv']}))
    print(f'{args.tile}: exports complete', flush=True)


def extract_sigma(source, kind, family, pair, summary, folder):
    stem = '_'.join([PLATFORM, kind, family] + ([pair] if source['split'] else []) + ['vv'])
    output = np.lib.format.open_memmap(folder/'SD_delta.npy', mode='w+', dtype='float32',
                                      shape=tuple(source['grid']['shape']))
    count = clipped = 0
    total = 0.
    for (by, bx), block in source['blocks'].items():
        relative = f'y{by}_x{bx}/{stem}.npz'
        assert summary['npz_sha256_from_frozen_receipts'][relative] == block['files'][f'{stem}.npz']
        with np.load(source['q1']/relative) as values:
            n, sigma = values['n_pairs'], values['SD_delta']
        h, w = block['shape']
        assert sigma.shape == n.shape == (h*w,)
        valid = n >= 2
        assert np.array_equal(np.isfinite(sigma), valid) and np.all(sigma[valid] >= 0)
        output[by*512:by*512+h, bx*512:bx*512+w] = sigma.reshape(h, w)
        count += int(valid.sum())
        total += float(sigma[valid].sum(dtype=np.float64))
        clipped += int((sigma[valid] > 6).sum())
    output.flush()
    assert count == summary['eligible_pixels']
    return dict(SD_delta_mean=total/count, SD_delta_above_color_fraction=clipped/count)


def geographic_midpoints(grid, longitude_bottom=False):
    h, w = grid['shape']
    a, _, x0, _, e, y0 = grid['transform']
    extent = (x0, x0+a*w, y0+e*h, y0)
    xmid, ymid = (extent[0]+extent[1])/2, (extent[2]+extent[3])/2
    transform = Transformer.from_crs(grid['crs'], 'EPSG:4326', always_xy=True)
    longitude, _ = transform.transform(xmid, extent[2] if longitude_bottom else y0)
    _, latitude = transform.transform(x0, ymid)
    return extent, xmid, ymid, longitude, latitude


def joint_image(table, width, upper):
    size = round(upper/width)
    selected = table[(table.x_bin >= 0) & (table.x_bin < size)
                     & (table.y_bin >= 0) & (table.y_bin < size)]
    image = np.full((size, size), np.nan)
    image[selected.y_bin.to_numpy(int), selected.x_bin.to_numpy(int)] = selected.mean_abs_diff
    return image


def static_geometry(track, eligible=None):
    valid = track['valid'] & np.isfinite(track['anf']) & (track['anf'] > 0)
    if eligible is not None:
        valid &= eligible
    maps = {factor: np.ma.array(track[factor], mask=~valid, copy=False) for factor in STATIC_STYLES}
    anf = track['anf'][valid]
    summary = dict(geometry_pixels=int(valid.sum()),
                   anf_below_color_fraction=float((anf < .1).mean()),
                   anf_above_color_fraction=float((anf > 100).mean()))
    return maps, summary


def map_panel(ax, values, grid, cmap, norm, show_lon, show_lat, longitude_bottom=False):
    extent, xmid, ymid, lon, lat = geographic_midpoints(grid, longitude_bottom)
    ax.imshow(values, origin='upper', extent=extent, cmap=cmap, norm=norm,
              interpolation='none', rasterized=True)
    geographic_grid(ax, grid, extent)
    ax.set_xticks([xmid] if show_lon else [], [f'{abs(lon):.2f}°W'] if show_lon else [])
    ax.set_yticks([ymid] if show_lat else [], [f'{abs(lat):.2f}°S'] if show_lat else [])
    ax.tick_params(top=not longitude_bottom, bottom=longitude_bottom,
                   labeltop=not longitude_bottom, labelbottom=longitude_bottom, length=2, pad=2)
    for label in ax.get_yticklabels():
        label.set_rotation(270)
        label.set_va('center')
        label.set_ha('center')
    if show_lat:
        ax.tick_params(axis='y', pad=6)


def geographic_grid(ax, grid, extent):
    x, y = np.meshgrid(np.linspace(extent[0], extent[1], 32),
                       np.linspace(extent[2], extent[3], 32))
    longitude, latitude = Transformer.from_crs(grid['crs'], 'EPSG:4326', always_xy=True).transform(x, y)
    for coordinates in (longitude, latitude):
        levels = np.arange(np.ceil(coordinates.min()/.25)*.25, coordinates.max(), .25)
        if len(levels):
            lines = ax.contour(x, y, coordinates, levels=levels, colors='.45',
                               linewidths=.35, linestyles=':', alpha=.7, zorder=2)
            lines.set_path_effects([path_effects.Stroke(linewidth=.8, foreground='white'),
                                    path_effects.Normal()])


def mark_location(ax, values, grid, location):
    x, y, radius = location['x'], location['y'], location['radius_m']
    a, _, x0, _, e, y0 = grid['transform']
    h, w = values.shape
    c0, c1 = max(0, int(np.floor((x-radius-x0)/a))), min(w, int(np.ceil((x+radius-x0)/a)))
    r0, r1 = max(0, int(np.floor((y+radius-y0)/e))), min(h, int(np.ceil((y-radius-y0)/e)))
    xx = x0+(np.arange(c0, c1)+.5)*a
    yy = y0+(np.arange(r0, r1)+.5)*e
    region = np.ma.asarray(values[r0:r1, c0:c1])
    valid = np.isfinite(region.data) & ~np.ma.getmaskarray(region)
    valid &= (xx[None, :]-x)**2+(yy[:, None]-y)**2 <= radius**2
    count = int(valid.sum())
    if count:
        ax.add_patch(Circle((x, y), radius, fill=False, edgecolor='#ff4040',
                            linewidth=location.get('linewidth_pt', 1.4), zorder=6))
    return count


def draw_wide(tile, grid, groups, *, align_cross=False, align_tile=False, top_legends=False, bottom_legends=False, dem_first=False, highlights=(), compact_headings=False):
    combined = tile == 'combined'
    within = all(g['static'] for g in groups)
    has_static = any(g['static'] for g in groups)
    mixed = has_static and not within
    aligned = (tile == '17MPU' and mixed) or align_cross or align_tile
    legend_column = combined and not has_static and not align_cross
    width, left, right = 7.2047, .68, .28
    top, bottom = (.50 if has_static and not within else .24), (.50 if within else .66)
    gaps = [.045, .045, .045, .28, .045]
    row_gaps = [(.20 if combined and a['tile'] != b['tile'] else .06) if has_static
                else (.20 if a['family'] != b['family'] else .14)
                for a, b in zip(groups, groups[1:])]
    if mixed:
        top = .24
        row_gaps = [.43 if a['static'] and not b['static'] else
                    .20 if a['family'] != b['family'] else .06 if a['static'] else .14
                    for a, b in zip(groups, groups[1:])]
    if align_cross:
        top = .24
        row_gaps = [.43 if a['family'] != b['family'] else .20 if a['tile'] != b['tile'] else .06
                    for a, b in zip(groups, groups[1:])]
    if aligned:
        bottom = .30
        gaps[2], gaps[3] = gaps[3], gaps[2]
    if align_tile and within:
        row_gaps = [.43 if a['pair'][:3] != b['pair'][:3] else .06
                    for a, b in zip(groups, groups[1:])]
    cell = (width-left-right-sum(gaps))/6
    columns = MPU_COLUMNS if aligned else ROWS
    styles = STATIC_STYLES
    if within and not dem_first and all('dem' in g['static'] for g in groups):
        columns = ROWS[:4]+[DEM_COLUMN]+ROWS[4:]
        styles = dict(STATIC_STYLES, dem=(DEM_PALETTE, Normalize(0., 6000.), [0, 3000, 6000], 'DEM (m)'))
        gaps.insert(4, .045)
        width += cell+.045
    if dem_first:
        columns = [DEM_COLUMN]+MPU_COLUMNS
        styles = dict(STATIC_STYLES, dem=(DEM_PALETTE, Normalize(0., 6000.), [0, 3000, 6000], 'DEM (m)'))
        left, right, gaps = (.74 if compact_headings else .50), .10, [.045]*6
        width = left+right+7*cell+sum(gaps)
        if tile == '17MPU':
            top, bottom = .18, .03
        elif align_tile and mixed:
            top, bottom = .18, .03
            row_gaps = [.43 if a['static'] and not b['static'] else
                        .12 if a['family'] != b['family'] else .045 if a['static'] else .06
                        for a, b in zip(groups, groups[1:])]
    if legend_column:
        columns = ROWS[:4]+[('geometry_legends', '', 'RdYlBu_r', 0., 6.)]+ROWS[4:]
        gaps.insert(4, .045)
        width += cell+.045
        bottom = .50
    elif not has_static and not align_cross:
        gaps[3] -= .04
        width -= .10
        bottom = .57
    if top_legends or bottom_legends:
        top, bottom = (.19, .40) if bottom_legends else (.49, .25)
        row_gaps = [.08 if a['family'] != b['family'] else .045
                    for a, b in zip(groups, groups[1:])]
    height = top+len(groups)*cell+sum(row_gaps)+bottom
    if aligned:
        last_static = max(i for i, g in enumerate(groups) if (g['family'] == 'cross' if align_cross else g['static']))
        if align_tile and within:
            last_static = max(i for i, g in enumerate(groups) if g['pair'].startswith('ASC'))
        middle_bar_y = height-top-(last_static+1)*cell-sum(row_gaps[:last_static])-.25
        if top_legends:
            middle_bar_y = height-.25
        if bottom_legends:
            middle_bar_y = .15
    fig = plt.figure(figsize=(width, height))
    fig.highlight_support = []
    for col, (metric, title, palette, low, high) in enumerate(columns):
        x = left+col*cell+sum(gaps[:col])
        if metric == 'geometry_legends':
            y = height-top-cell
            for offset, label in [(.24, 'LIA'), (.65, 'ANF')]:
                cax = fig.add_axes([(x+offset*cell)/width, (y+.18*cell)/height,
                                   .05/width, .64*cell/height], label='legend_'+label)
                cb = fig.colorbar(plt.cm.ScalarMappable(norm=Normalize(0, 6), cmap='RdYlBu_r'),
                                  cax=cax, orientation='vertical', ticks=[0, 3, 6], extend='max')
                cb.ax.tick_params(direction='out', length=2, width=.45, pad=.7)
                cb.ax.set_title(label, fontsize=6, pad=5)
            fig.text((x+.5*cell)/width, (y+.04*cell)/height, r'$A_\Delta$ (dB)',
                     ha='center', va='bottom', fontsize=7.2)
            continue
        norm, ticks = Normalize(low, high), [low, (low+high)/2, high]
        if metric == 'loyo_mean_gain':
            ticks = [low, 0, 1, high]
        cmap = plt.get_cmap(palette).with_extremes(bad='#eeeeee')
        subtitle = styles[metric][3] if metric in styles else title+' (dB)'
        subtitle_y = middle_bar_y-.045 if top_legends else middle_bar_y+.095 if aligned else height-.08
        if bottom_legends:
            subtitle_y = height-top+.025
        fig.text((x+cell/2)/width, subtitle_y/height, subtitle,
                 ha='center', va='top' if top_legends or not aligned else 'bottom', fontsize=7.2)
        if metric in styles and (has_static or metric == 'dem'):
            static_palette, static_norm, static_ticks, _ = styles[metric]
            bar_y = .24
            if mixed:
                last_static = max(i for i, g in enumerate(groups) if g['static'])
                bar_y = height-top-(last_static+1)*cell-sum(row_gaps[:last_static])-.15
            if aligned:
                bar_y = middle_bar_y
            cax = fig.add_axes([(x+.07*cell)/width, bar_y/height,
                               .86*cell/width, .06/height])
            cb = fig.colorbar(plt.cm.ScalarMappable(norm=static_norm, cmap=static_palette),
                              cax=cax, orientation='horizontal', ticks=static_ticks,
                              extend='both' if metric == 'anf' else 'neither')
            cb.ax.minorticks_off()
            cb.ax.set_xticklabels([str(v).removesuffix('.0') for v in static_ticks])
            cb.ax.tick_params(direction='out', length=2, width=.45, pad=.7)
            cb.ax.xaxis.set_ticks_position('top' if top_legends else 'bottom')
            if mixed and not aligned:
                cb.set_label('LIA (°)' if metric == 'lia' else 'ANF', fontsize=6, labelpad=1)
        for row, group in enumerate(groups):
            row_grid = group['grid'] if combined else grid
            show_lon = row == len(groups)-1 or (combined and group['tile'] != groups[row+1]['tile'])
            if aligned:
                show_lon = row == 0 or (align_cross and group['tile'] != groups[row-1]['tile'])
            if top_legends or bottom_legends:
                show_lon = row == len(groups)-1
            y = height-top-(row+1)*cell-sum(row_gaps[:row])
            ax = fig.add_axes([x/width, y/height, cell/width, cell/height],
                              label=(group['tile']+':' if combined else '')+f"{group['pair']}:{metric}")
            if metric == 'dem' and dem_first:
                map_panel(ax, group['dem'], row_grid, cmap, norm, show_lon, col == 0, top_legends or bottom_legends)
            elif metric not in styles:
                values = np.load(group['maps'][metric], mmap_mode='r')
                map_panel(ax, values, row_grid, cmap, norm, show_lon, col == 0, top_legends or bottom_legends or not aligned)
            elif group['static']:
                static_palette, static_norm, _, _ = styles[metric]
                static_cmap = plt.get_cmap(static_palette).with_extremes(bad='#eeeeee')
                map_panel(ax, group['static'][metric], row_grid, static_cmap, static_norm,
                          show_lon, False, top_legends or bottom_legends or not aligned)
                if has_static and col == len(columns)-1 and not dem_first:
                    extent, _, ymid, _, _ = geographic_midpoints(row_grid)
                    _, latitude = Transformer.from_crs(row_grid['crs'], 'EPSG:4326', always_xy=True).transform(extent[1], ymid)
                    ax.set_yticks([ymid], [f'{abs(latitude):.2f}°S'])
                    ax.yaxis.tick_right()
                    ax.tick_params(axis='y', pad=6)
                    for label in ax.get_yticklabels():
                        label.set_rotation(90 if aligned else 270)
                        label.set_va('center')
                        label.set_ha('center')
            else:
                if metric == 'lia':
                    ax.imshow(joint_image(group['bins'][metric], LIA_WIDTH, 90.), origin='lower',
                              extent=(0, 90., 0, 90.), cmap=cmap, norm=norm,
                              interpolation='none', rasterized=True)
                    ax.set_xticks([0, 45, 90])
                    ax.set_yticks([0, 45, 90])
                else:
                    table = group['bins']['anf']
                    if 'x_left' in table:
                        selected = table
                        bx, by = table.x_left.to_numpy(), table.y_bottom.to_numpy()
                        ex, ey = table.x_right.to_numpy(), table.y_top.to_numpy()
                    else:
                        selected = table[(table.x_bin >= 2) & (table.x_bin < 2000)
                                         & (table.y_bin >= 2) & (table.y_bin < 2000)]
                        bx, by = selected.x_bin.to_numpy()*ANF_WIDTH, selected.y_bin.to_numpy()*ANF_WIDTH
                        ex, ey = bx+ANF_WIDTH, by+ANF_WIDTH
                    vertices = np.stack([np.column_stack([bx, by]), np.column_stack([ex, by]),
                                         np.column_stack([ex, ey]), np.column_stack([bx, ey])], axis=1)
                    ax.add_collection(PolyCollection(vertices, array=selected.mean_abs_diff.to_numpy(),
                                      cmap=cmap, norm=norm, edgecolors='none', rasterized=True))
                    ax.set(xscale='log', yscale='log', xlim=(.1, 100), ylim=(.1, 100),
                           aspect='equal', facecolor='#eeeeee')
                    ax.set_xticks([.1, 1, 10, 100], ['0.1', '1', '10', '100'])
                    ax.set_yticks([.1, 1, 10, 100], ['0.1', '1', '10', '100'])
                    ax.minorticks_off()
                ax.grid(color='.45', linewidth=.35, linestyle=':', alpha=.7)
                for line in ax.get_xgridlines()+ax.get_ygridlines():
                    line.set_path_effects([path_effects.Stroke(linewidth=.8, foreground='white'),
                                           path_effects.Normal()])
                ax.set_axisbelow(False)
                ax.tick_params(length=2, pad=1)
                if metric == 'anf' or aligned:
                    ax.yaxis.tick_right()
                    ax.yaxis.set_label_position('right')
                ax.get_xticklabels()[0].set_ha('left')
                ax.get_xticklabels()[-1].set_ha('right')
                if aligned:
                    # Leave room for the horizontal '100' outline beside the right-hand tick.
                    inset = 5.5 if metric == 'lia' else 8.
                    fraction = inset/(72*cell)
                    limits = (100., -100*fraction/(1-fraction)) if metric == 'lia' else (.05, .05*2000**(1/(1-fraction)))
                    ax.set(xlim=limits, ylim=limits, facecolor='#eeeeee')
                    ax.tick_params(direction='in', length=1, pad=-inset, labelsize=6)
                    ax.xaxis.tick_top()
                    ax.yaxis.tick_right()
                    ax.yaxis.set_label_position('right')
                    for label in ax.get_xticklabels():
                        label.set_va('center')
                        label.set_ha('center')
                    for label in ax.get_yticklabels():
                        label.set(rotation=90, ha='center', va='center', rotation_mode='anchor')
                    # The upper-right endpoint number serves both axes.
                    endpoint = 0 if metric == 'lia' else -1
                    ax.get_xticklabels()[endpoint].set_visible(False)
                    ax.get_yticklabels()[endpoint].set_rotation(0)
                    # Separate grid artists keep both axes' ticks and labels above every gridline.
                    ax.grid(False)
                    for value in ax.get_xticks():
                        ax.axvline(value, color='.45', linewidth=.35, linestyle=':', alpha=.7, zorder=2,
                                   path_effects=[path_effects.Stroke(linewidth=.8, foreground='white'), path_effects.Normal()])
                    for value in ax.get_yticks():
                        ax.axhline(value, color='.45', linewidth=.35, linestyle=':', alpha=.7, zorder=2,
                                   path_effects=[path_effects.Stroke(linewidth=.8, foreground='white'), path_effects.Normal()])
                    ax.xaxis.set_zorder(3)
                    ax.yaxis.set_zorder(3)
                    for label in ax.get_xticklabels()+ax.get_yticklabels():
                        label.set_path_effects([path_effects.withStroke(linewidth=1., foreground='white')])
            if highlights and (metric == 'dem' or metric not in styles or group['static']):
                values = (group['dem'] if metric == 'dem' else group['static'][metric] if metric in styles
                          else np.load(group['maps'][metric], mmap_mode='r'))
                for index, location in enumerate(highlights):
                    count = mark_location(ax, values, row_grid, location)
                    fig.highlight_support.append(dict(pair=group['pair'], metric=metric, location_index=index,
                                                       valid_pixels_in_circle=count))
            if bottom_legends and (metric == 'dem' or metric not in styles or group['static']):
                ax.tick_params(axis='x', pad=1)
            if aligned:
                if col == 0:
                    for label in ax.get_yticklabels():
                        label.set_rotation(90)
                panel_index = row*len(columns)+col
                panel_letter = chr(97+panel_index) if panel_index < 26 else chr(96+panel_index//26)+chr(97+panel_index%26)
                ax.text(.035, .035, '('+panel_letter+')', transform=ax.transAxes,
                        ha='left', va='bottom', fontsize=8, fontweight='bold', color='#202020',
                        zorder=5, path_effects=[path_effects.withStroke(linewidth=1.25, foreground='white')])
        if metric in styles and (within or legend_column or aligned):
            continue
        bar_y, bar_height = (.24 if within or legend_column else .36), .06
        if aligned:
            bar_y = middle_bar_y
        bar_width = 2.86*cell+sum(gaps[col:]) if bottom_legends and align_cross and metric == 'mean_abs_diff' else .86*cell
        cax = fig.add_axes([(x+.07*cell)/width, bar_y/height,
                           bar_width/width, bar_height/height])
        cb = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), cax=cax,
                          orientation='horizontal', ticks=ticks, extend='both' if metric == 'loyo_mean_gain' else 'max')
        cb.ax.minorticks_off()
        cb.ax.set_xticklabels([str(v).removesuffix('.0') for v in ticks])
        cb.ax.tick_params(direction='out', length=2, width=.45, pad=.7)
        cb.ax.xaxis.set_ticks_position('top' if top_legends else 'bottom')
        if metric in styles:
            cb.set_label(r'$A_\Delta$ (dB)', fontsize=7.2, labelpad=2)
    for row, group in enumerate(groups):
        track = group['pair'].replace('ASC', 'A').replace('DESC', 'D')
        label = ' / '.join(('ASC ' if t[0] == 'A' else 'DESC ')+str(int(t[1:])) for t in track.split('_'))
        if combined:
            label = group['tile']+' '+label
        y = height-top-(row+.5)*cell-sum(row_gaps[:row])
        fig.text((.49 if compact_headings else .27 if dem_first else .40)/width, y/height, label, ha='center', va='center',
                 fontsize=6 if compact_headings and '_' in track else 7, rotation=90, rotation_mode='anchor')
    headings = [('nonshared_phase0', 'Within-track, same-direction'),
                ('aux_4_6d', 'Cross-track, same-direction'),
                ('cross', 'Cross-track, opposite-direction')]
    if compact_headings:
        headings = [('nonshared_phase0', 'Same-direction'), ('aux_4_6d', 'Same-direction'), ('cross', 'Opposite-direction')]
    for family, title in headings:
        positions = [i for i, g in enumerate(groups) if g['family'] == family]
        if not positions:
            continue
        first, last = positions[0], positions[-1]
        y1 = height-top-first*cell-sum(row_gaps[:first])
        y2 = height-top-(last+1)*cell-sum(row_gaps[:last])
        if aligned and not dem_first:
            title = title.replace(', ', '\n')
        if dem_first and tile == '17MPU':
            title = title.split(',')[0]
        fig.text((.28 if compact_headings else .10 if dem_first else .13)/width, (y1+y2)/2/height, title, ha='center', va='center',
                 rotation=90, rotation_mode='anchor', fontsize=7)
        fig.add_artist(plt.Line2D([(.37 if compact_headings else .17 if dem_first else .28)/width]*2, [y1/height, y2/height],
                                  transform=fig.transFigure, color='.5', lw=.5))
    if compact_headings:
        for is_within, title in [(True, 'Within-track'), (False, 'Cross-track')]:
            positions = [i for i, g in enumerate(groups) if bool(g['static']) == is_within]
            first, last = positions[0], positions[-1]
            y1 = height-top-first*cell-sum(row_gaps[:first])
            y2 = height-top-(last+1)*cell-sum(row_gaps[:last])
            fig.text(.10/width, (y1+y2)/2/height, title, ha='center', va='center',
                     rotation=90, rotation_mode='anchor', fontsize=7)
            fig.add_artist(plt.Line2D([.17/width]*2, [y1/height, y2/height],
                                      transform=fig.transFigure, color='.5', lw=.5))
    return fig


def draw_transposed(groups):
    """Move existing panels; preserve raster orientation, values and colour scales."""
    fig = draw_wide('combined', None, groups)
    within = all(g['static'] for g in groups)
    mixed = any(g['static'] for g in groups) and not within
    metrics = ROWS[:4]+[DEM_COLUMN]+ROWS[4:] if within and 'dem' in groups[0]['static'] else ROWS
    panels = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
    for ax in list(fig.axes):
        if ':' not in ax.get_label():
            fig.delaxes(ax)
    for artist in list(fig.texts)+list(fig.artists):
        artist.remove()
    cell, left, right, top, bottom = (7.2047-.68-.28-.46)/6, .58, .48, .68, .30
    gaps = [(.22 if a['tile'] != b['tile'] else .08) if within else .32
            for a, b in zip(groups, groups[1:])]
    if mixed:
        right = .78
        gaps = [.62 if a['static'] and not b['static'] else .08 if a['static'] else .32
                for a, b in zip(groups, groups[1:])]
    row_gaps = [.06]*(len(metrics)-1)
    if not within:
        row_gaps[3:] = [.36, .32]
    width = left+len(groups)*cell+sum(gaps)+right
    height = top+len(metrics)*cell+sum(row_gaps)+bottom
    fig.set_size_inches(width, height)
    for row, (metric, title, *_rest) in enumerate(metrics):
        y = height-top-(row+1)*cell-sum(row_gaps[:row])
        for col, group in enumerate(groups):
            ax = panels[f"{group['tile']}:{group['pair']}:{metric}"]
            x = left+col*cell+sum(gaps[:col])
            ax.set_position([x/width, y/height, cell/width, cell/height])
            if group['static'] or row < 4:
                _, xmid, ymid, lon, lat = geographic_midpoints(group['grid'], True)
                show_lon = row == (len(metrics)-1 if group['static'] else 3)
                show_lat = col == 0 or group['tile'] != groups[col-1]['tile']
                ax.set_xticks([xmid] if show_lon else [], [f'{abs(lon):.2f}°W'] if show_lon else [])
                ax.set_yticks([ymid] if show_lat else [], [f'{abs(lat):.2f}°S'] if show_lat else [])
                ax.yaxis.tick_left()
                ax.tick_params(top=False, labeltop=False, bottom=True, labelbottom=True)
                for label in ax.get_yticklabels():
                    label.set_rotation(270)
                    label.set_va('center')
                    label.set_ha('center')
                ax.tick_params(axis='y', pad=6)
            else:
                ax.yaxis.tick_left()
                ax.yaxis.set_label_position('left')
        if row < 4:
            label = title+' (dB)'
        elif within:
            label = 'DEM (m)' if metric == 'dem' else STATIC_STYLES[metric][3]
        elif mixed:
            label = title
        else:
            label = title+r' ($A_\Delta$, dB)'
        fig.text(.12/width, (y+cell/2)/height, label, ha='center', va='center',
                 rotation=90, rotation_mode='anchor', fontsize=7.2)
        reference = next(g for g in groups if not g['static']) if mixed and row >= 4 else groups[0]
        panel = panels[f"{reference['tile']}:{reference['pair']}:{metric}"]
        image = panel.images[0] if panel.images else panel.collections[0]
        ticks = ([0, 3000, 6000] if metric == 'dem' else
                 STATIC_STYLES[metric][2] if within and row >= 4 else
                 [image.norm.vmin, (image.norm.vmin+image.norm.vmax)/2, image.norm.vmax])
        if metric == 'loyo_mean_gain':
            ticks = [image.norm.vmin, 0, 1, image.norm.vmax]
        extend = ('neither' if within and metric in ['dem', 'lia'] else
                  'both' if metric == 'loyo_mean_gain' or within and metric == 'anf' else 'max')
        cax = fig.add_axes([(width-right+.09)/width, (y+.07*cell)/height, .06/width, .86*cell/height])
        cb = fig.colorbar(image, cax=cax, orientation='vertical', ticks=ticks, extend=extend)
        cb.ax.minorticks_off()
        cb.ax.set_yticklabels([str(v).removesuffix('.0') for v in ticks])
        cb.ax.tick_params(direction='in', length=2, width=.45, pad=.7)
        if mixed and row >= 4:
            cb.set_label(r'$A_\Delta$ (dB)', fontsize=7.2, labelpad=2)
            last_static = max(i for i, g in enumerate(groups) if g['static'])
            static_panel = panels[f"{groups[0]['tile']}:{groups[0]['pair']}:{metric}"]
            x = left+(last_static+1)*cell+sum(gaps[:last_static])+.10
            cax = fig.add_axes([x/width, (y+.07*cell)/height, .06/width, .86*cell/height],
                              label='static_'+metric+'_colorbar')
            ticks = STATIC_STYLES[metric][2]
            cb = fig.colorbar(static_panel.images[0], cax=cax, orientation='vertical',
                              ticks=ticks, extend='both' if metric == 'anf' else 'neither')
            cb.ax.minorticks_off()
            cb.ax.set_yticklabels([str(v).removesuffix('.0') for v in ticks])
            cb.ax.tick_params(direction='in', length=2, width=.45, pad=.7)
            if metric == 'lia':
                cb.ax.set_title('°', fontsize=6, pad=2)
    for col, group in enumerate(groups):
        x = left+col*cell+sum(gaps[:col])
        track = group['pair'].replace('ASC', 'A').replace('DESC', 'D')
        label = ('' if mixed else group['tile']+' ')+' / '.join(t[0]+str(int(t[1:])) for t in track.split('_'))
        fig.text((x+cell/2)/width, (height-.49)/height, label, ha='center', va='center', fontsize=6.5)
    for family, title in [('nonshared_phase0', 'Within-track, same-direction'),
                          ('aux_4_6d', 'Cross-track, same-direction'),
                          ('cross', 'Cross-track, opposite-direction')]:
        positions = [i for i, g in enumerate(groups) if g['family'] == family]
        if positions:
            first, last = positions[0], positions[-1]
            x1 = left+first*cell+sum(gaps[:first])
            x2 = left+(last+1)*cell+sum(gaps[:last])
            fig.text((x1+x2)/2/width, (height-.19)/height, title, ha='center', va='center', fontsize=7)
            fig.add_artist(plt.Line2D([x1/width, x2/width], [(height-.32)/height]*2,
                                      transform=fig.transFigure, color='.5', lw=.5))
    return fig


if __name__ == '__main__':
    main()
