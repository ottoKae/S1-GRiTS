"""Combine the accepted per-tile VV results into within-track and cross-track plates."""
import argparse
import json
from pathlib import Path

from q1_figure7_tile_vv import DEM_COLUMN, MPU_COLUMNS, ROWS, draw_wide, static_geometry

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from q1_figure7_spatial_geometry import open_source, save_figure, sha, write_json


# Summit within the user's marked DEM feature; circles cover nearby valid pixels even when the centre is masked.
MQV_HIGHLIGHT = dict(x=785175., y=9924705., radius_m=6500., crs='EPSG:32717')
# Lower feature retained from the user's annotated Figure 6 LOYO panel.
MPU_HIGHLIGHTS = [dict(x=664515., y=9800595., radius_m=3800., linewidth_pt=.9, crs='EPSG:32717')]


def log_anf_bins(left, right, values):
    edges = np.geomspace(.1, 100., 61)
    counts = np.zeros((60, 60), dtype=np.int64)
    sums = np.zeros((60, 60), dtype=np.float64)
    common = displayed = 0
    total = 0.
    for start in range(0, values.shape[0], 512):
        region = np.s_[start:start+512, :]
        x, y, a = left['anf'][region], right['anf'][region], values[region]
        valid = np.isfinite(a) & left['valid'][region] & right['valid'][region]
        valid &= np.isfinite(x) & np.isfinite(y) & (x > 0) & (y > 0)
        common += int(valid.sum())
        valid &= (x >= edges[0]) & (x <= edges[-1]) & (y >= edges[0]) & (y <= edges[-1])
        x, y, a = x[valid], y[valid], a[valid].astype(np.float64)
        displayed += len(a)
        total += float(a.sum())
        counts += np.histogram2d(y, x, bins=(edges, edges))[0].astype(np.int64)
        sums += np.histogram2d(y, x, bins=(edges, edges), weights=a)[0]
    assert int(counts.sum()) == displayed
    assert np.isclose(sums.sum(), total, rtol=1e-12)
    iy, ix = np.nonzero(counts)
    n = counts[iy, ix]
    table = pd.DataFrame(dict(x_bin=ix, y_bin=iy, x_left=edges[ix], x_right=edges[ix+1],
                              y_bottom=edges[iy], y_top=edges[iy+1], count=n,
                              mean_abs_diff_sum=sums[iy, ix], mean_abs_diff=sums[iy, ix]/n))
    support = dict(valid_pixels=common, displayed_pixels=displayed, occupied_bins=len(n),
                   median_pixels_per_bin=float(np.median(n)),
                   bins_at_most_5_pixels=int((n <= 5).sum()),
                   pixels_in_bins_at_most_5=int(n[n <= 5].sum()),
                   minimum_display_count=1, log10_bin_width=.05)
    return table, support


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['mpu', 'mqv', 'geometry', 'out']:
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--dem', type=Path)
    parser.add_argument('--replay-root', type=Path, help='Extracted science archive root; resolve adopted inputs without changing frozen receipts')
    parser.add_argument('--by-tile', action='store_true', help='Six-column plates, one per tile')
    parser.add_argument('--mpu-only', action='store_true', help='Render Figure 6 for 17MPU only')
    parser.add_argument('--mqv-only', action='store_true', help='Render the full 17MQV plate using the Figure 6 layout')
    parser.add_argument('--split-mqv', action='store_true', help='Render separate four-row 17MQV cross-track and within-track plates')
    parser.add_argument('--selected-mqv', action='store_true', help='Render the selected five-row Figure 7 and remaining three-row supplement')
    parser.add_argument('--top-legends', action='store_true', help='Compact rows with top colourbars and bottom map longitude')
    parser.add_argument('--bottom-legends', action='store_true', help='Top titles and bottom colourbars; cross-track A_delta spans three columns')
    parser.add_argument('--cross-only', action='store_true', help='Render the five cross-track groups using the Figure 6 layout')
    args = parser.parse_args()
    if sum([args.cross_only, args.mpu_only, args.mqv_only, args.split_mqv, args.selected_mqv]) > 1 or (args.cross_only and args.by_tile):
        parser.error('Choose one of --cross-only, --mpu-only, --mqv-only, --split-mqv and --selected-mqv; --cross-only excludes --by-tile')
    if args.split_mqv or args.selected_mqv:
        args.mqv_only = True
    if args.mpu_only or args.mqv_only:
        args.by_tile = True
    args.out.mkdir(parents=True, exist_ok=False)
    groups, inputs, summaries, display_support = [], [], [], []
    gain_support, anf_support = [], []
    geometry_receipt = json.loads((args.geometry/'figure_receipt.json').read_text())
    terrain = json.loads((args.dem/'dem_receipt.json').read_text()) if args.dem else None
    for root in ([args.mpu] if args.mpu_only else [args.mqv] if args.mqv_only else [args.mpu, args.mqv]):
        receipt = json.loads((root/'figure_receipt.json').read_text())
        identity = receipt['source']
        if args.replay_root:
            experiments = args.replay_root / 'experiments'
            source = open_source(experiments / 'q1-final-pixel-evidence-20261128' / identity['tile'],
                                 experiments / 'q1-geometry-amplitude-20261120/remote' / identity['tile'] / 'geometry')
        else:
            source = open_source(Path(identity['q1']), Path(identity['geometry']))
        if terrain:
            record = terrain['tiles'][source['tile']]
            dem_path = args.dem/record['file']
            assert record['grid'] == source['grid'] and sha(dem_path) == record['sha256']
            dem = np.load(dem_path, mmap_mode='r')
            assert dem.shape == tuple(source['grid']['shape']) and np.isfinite(dem).all()
        # Relocation changes access paths, while every frozen content identity remains checked.
        resolved_identity = {**source['identity'], 'q1': identity['q1'], 'geometry': identity['geometry']} if args.replay_root else source['identity']
        assert resolved_identity == identity and identity in geometry_receipt['sources']
        if args.replay_root:
            assert sha(args.geometry/'figure_receipt.json') in receipt['cached_receipts'].values()
        else:
            assert sha(args.geometry/'figure_receipt.json') == receipt['cached_receipts'][str(args.geometry)]
        table = pd.read_csv(root/'pixel_summary.csv')
        assert sha(root/'pixel_summary.csv') == receipt['files']['pixel_summary.csv']
        summaries.append(table)
        inputs.append(dict(root=str(root), receipt_sha256=sha(root/'figure_receipt.json'), source=source['identity']))
        for row in table.itertuples():
            folder = root/f'{row.tile}_{row.orbit_pair_id}_vv'
            summary = json.loads((folder/'source.json').read_text())
            cached = (args.replay_root / 'experiments/q1-figure7-20261121/loyo_spatial_01/vv' / folder.name
                      if args.replay_root else Path(summary['spatial_cache']))
            assert sha(cached/'source.json') == summary['spatial_summary_sha256']
            assert summary['grid'] == source['grid']
            maps = {metric: cached/f'{metric}.npy' for metric, *_ in ROWS[:4]}
            maps['SD_delta'] = folder/'SD_delta.npy'
            for path in maps.values():
                assert np.load(path, mmap_mode='r').shape == tuple(source['grid']['shape'])
            gain = np.load(maps['loyo_mean_gain'], mmap_mode='r')
            gain_support.append(dict(tile=row.tile, pair=row.orbit_pair_id,
                                     valid_pixels=int(np.isfinite(gain).sum()),
                                     below_minus_1=int((gain < -1).sum()), above_2=int((gain > 2).sum())))
            static, bins = {}, {}
            if row.family == 'nonshared_phase0':
                static, support = static_geometry(source['tracks'][row.orbit_pair_id],
                                                    np.isfinite(np.load(maps['mean_abs_diff'], mmap_mode='r')))
                display_support.append(dict(tile=row.tile, track=row.orbit_pair_id, **support))
                if terrain:
                    static['dem'] = np.ma.array(dem, mask=np.ma.getmaskarray(static['lia']), copy=False)
            else:
                for factor in ['lia', 'anf']:
                    path = args.geometry/f'{row.tile}_{row.orbit_pair_id}_vv'/f'{factor}_bins.csv'
                    assert sha(path) == summary['geometry_bin_sha256'][factor]
                    bins[factor] = pd.read_csv(path)
                tracks = [source['tracks'][('ASC' if t[0] == 'A' else 'DESC')+t[1:]]
                          for t in row.orbit_pair_id.split('_')]
                old_common = int(bins['anf']['count'].sum())
                bins['anf'], support = log_anf_bins(*tracks, np.load(maps['mean_abs_diff'], mmap_mode='r'))
                assert support['valid_pixels'] == old_common
                bins['anf'].to_csv(args.out/f'{row.tile}_{row.orbit_pair_id}_anf_log_bins.csv', index=False)
                anf_support.append(dict(tile=row.tile, pair=row.orbit_pair_id, **support))
                print(f'{row.tile} {row.orbit_pair_id}: original-pixel ANF log bins verified', flush=True)
            groups.append(dict(tile=row.tile, grid=source['grid'], pair=row.orbit_pair_id,
                               family=row.family, maps=maps, static=static, bins=bins))
            if (args.mpu_only or args.mqv_only) and terrain:
                groups[-1]['dem'] = static['dem'] if static else np.ma.array(
                    dem, mask=~np.isfinite(np.load(maps['mean_abs_diff'], mmap_mode='r')), copy=False)
        print(f'{source["tile"]}: accepted maps and geometry verified', flush=True)
    plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans'],
                         'font.size': 8, 'axes.labelsize': 8, 'axes.titlesize': 7,
                         'xtick.labelsize': 6, 'ytick.labelsize': 6, 'axes.linewidth': .45,
                         'pdf.fonttype': 42, 'svg.fonttype': 'none'})
    within = [g for g in groups if g['static']]
    cross = sorted([g for g in groups if not g['static']],
                   key=lambda g: (g['family'] != 'cross', g['tile'], g['pair']))
    if args.mqv_only and not args.split_mqv:
        cross.sort(key=lambda g: (g['family'] == 'cross', g['pair']))
    assert (len(within), len(cross)) == ((2, 1) if args.mpu_only else (4, 4) if args.mqv_only else (6, 5))
    layouts = {}
    jobs = [('VV_within_track', within), ('VV_cross_track', cross)]
    if args.by_tile:
        jobs = [(tile+'_VV', [g for g in within+cross if g['tile'] == tile])
                for tile in (['17MPU'] if args.mpu_only else ['17MQV'] if args.mqv_only else ['17MPU', '17MQV'])]
    if args.mpu_only:
        jobs[0] = ('Figure6_17MPU_VV_DEM' if terrain else 'Figure6_17MPU_VV', jobs[0][1])
    if args.mqv_only:
        jobs[0] = ('Figure7_17MQV_VV_combined' if terrain else '17MQV_VV_aligned', jobs[0][1])
    if args.cross_only:
        jobs = [('VV_cross_track_aligned', cross)]
    if args.split_mqv:
        jobs = [('17MQV_VV_cross', cross), ('17MQV_VV_within', within)]
    if args.selected_mqv:
        by_pair = {g['pair']: g for g in groups}
        selections = [
            ('Figure7_17MQV_VV_selected', ['ASC018', 'ASC120', 'DESC142', 'A018_A120', 'A120_D142']),
            ('Supplementary_Figure1_17MQV_VV_remaining', ['DESC040', 'D040_D142', 'A018_D040']),
        ]
        assert sorted(pair for _, pairs in selections for pair in pairs) == sorted(by_pair)
        jobs = [(name, [by_pair[pair] for pair in pairs]) for name, pairs in selections]
    for name, subset in jobs:
        highlights = ([MQV_HIGHLIGHT] if args.mqv_only else MPU_HIGHLIGHTS if args.mpu_only else []) if terrain else []
        if args.split_mqv:
            fig = draw_wide('17MQV', subset[0]['grid'], subset,
                            align_cross=subset is cross, align_tile=subset is within, top_legends=args.top_legends, bottom_legends=args.bottom_legends, dem_first=terrain is not None,
                            highlights=highlights)
        else:
            fig = draw_wide(subset[0]['tile'], subset[0]['grid'], subset, align_tile=args.mqv_only, top_legends=args.top_legends, bottom_legends=args.bottom_legends, dem_first=(args.mpu_only or args.mqv_only) and terrain is not None, highlights=highlights, compact_headings=args.selected_mqv) if args.by_tile else draw_wide('combined', None, subset, align_cross=args.cross_only, top_legends=args.top_legends, bottom_legends=args.bottom_legends)
        if args.mqv_only and not args.split_mqv and terrain:
            width, height = fig.get_size_inches()
            fig.set_size_inches(180/25.4, height*(180/25.4)/width)
        layouts[name] = dict(rows=[g['tile']+':'+g['pair'] for g in subset],
                             columns=([r[0] for r in ROWS] if args.by_tile else
                                      [r[0] for r in ROWS[:4]]+['geometry_legends']+[r[0] for r in ROWS[4:]]
                                      if subset is cross else [r[0] for r in (ROWS[:4]+[DEM_COLUMN]+ROWS[4:] if terrain else ROWS)]),
                             size_inches=fig.get_size_inches().tolist())
        if args.cross_only:
            layouts[name]['columns'] = [r[0] for r in MPU_COLUMNS]
            layouts[name]['annotations'] = dict(panel_letters='(a)-(ad), row-major, lower left',
                                                colorbars='Four bars between opposite- and same-direction groups; A_delta shared with LIA/ANF',
                                                joint_axes='Figure 6: LIA axes reversed sharing 0; ANF axes ascending sharing 100',
                                                scope='Cross-track preview only; frozen Figure 6 unchanged')
        if args.split_mqv:
            layouts[name]['columns'] = [r[0] for r in MPU_COLUMNS]
            layouts[name]['annotations'] = dict(
                panel_letters='(a)-(x), row-major, lower left',
                colorbars='Between rows two and three; four bars for cross-track, six for within-track',
                joint_axes='Figure 6: LIA reversed sharing 0; ANF ascending sharing 100' if subset is cross else None,
                geometry_colors='Joint means share column-four A_delta scale' if subset is cross else 'Static LIA and ANF retain separate scales')
        if args.by_tile and not args.split_mqv and (subset[0]['tile'] == '17MPU' or args.mqv_only):
            joint_pair = next(g['pair'] for g in subset if not g['static'])
            layouts[name]['columns'] = [r[0] for r in MPU_COLUMNS]
            layouts[name]['annotations'] = dict(panel_letters=('(a)-(av)' if args.mqv_only else '(a)-(r)')+', row-major, lower left, 8 pt bold with white outline',
                                                left_latitude_rotation_degrees=90,
                                                right_latitude_rotation_degrees=90,
                                                lia_joint_yaxis='right, increasing downward',
                                                geometry_axis_gap='Before A_delta; columns four to six compact',
                                                joint_axes=dict(lia_display_limits=list(next(ax for ax in fig.axes if ax.get_label() == joint_pair+':lia').get_xlim()),
                                                                anf_display_limits=list(next(ax for ax in fig.axes if ax.get_label() == joint_pair+':anf').get_xlim()),
                                                                ticks='Inside, top and right, 1 pt long; LIA axes reversed, ANF axes ascending; shared upper-right LIA 0 / ANF 100',
                                                                drawing_order='Data, gridlines, ticks and labels',
                                                                label_inset_pt=dict(lia=5.5, anf=8),
                                                                background='#eeeeee', data_windows_unchanged=True),
                                                group_headings='Two lines: track comparison and direction',
                                                longitude_ticks='First map row, top-edge midpoint',
                                                subtitles='Immediately above middle colourbars')
        if args.top_legends:
            layouts[name]['annotations'].update(
                colorbars='Above first row: numbers, ticks, colourbar, subtitle; absent bars left blank',
                longitude_ticks='Bottom edge of last map row; joint geometry axes retain their internal top/right ticks',
                subtitles='Below top colourbars', row_gaps_inches='0.045 within groups; 0.08 between comparison families')
        if args.bottom_legends:
            layouts[name]['annotations'].update(
                colorbars='Below last row: colourbar, ticks, numbers; cross-track A_delta spans columns four to six',
                longitude_ticks='Bottom edge of last map row; joint axes unchanged',
                subtitles='Above first row, 0.025 inch clearance',
                row_gaps_inches='0.045 within groups; 0.08 between comparison families')
        if (args.mpu_only or args.mqv_only) and terrain:
            layouts[name]['columns'] = [r[0] for r in [DEM_COLUMN]+MPU_COLUMNS]
            layouts[name]['annotations'].update(
                panel_letters='(a)-(u), row-major, lower left',
                colorbars='Seven bars between rows two and three; joint panels share fifth-column A_delta',
                group_headings='Single line, rotated 90 degrees',
                right_latitude_rotation_degrees=None,
                geometry_axis_gap='Uniform 0.045 inch gaps; original panel size retained',
                dem='Existing Copernicus GLO-30 context; gist_earth_r 5%-100%, 0-6000 m; row-specific Q1 mask')
            if args.split_mqv:
                layouts[name]['annotations'].update(
                    panel_letters='(a)-(ab), row-major, lower left',
                    group_headings='Full comparison names, single line, rotated 90 degrees',
                    colorbars='Below last row; cross-track A_delta spans columns five to seven' if subset is cross else 'Seven separate bars below last row',
                    geometry_colors='Joint means share column-five A_delta scale' if subset is cross else 'Static LIA and ANF retain separate scales')
            elif args.mqv_only:
                last_static = sum(bool(g['static']) for g in subset)
                final_panel = len(subset)*7-1
                final_letter = chr(97+final_panel) if final_panel < 26 else chr(96+final_panel//26)+chr(97+final_panel%26)
                layouts[name]['annotations'].update(
                    panel_letters=f'(a)-({final_letter}), row-major, lower left',
                    group_headings='Two levels: Within-track / Cross-track; Same-direction / Opposite-direction' if args.selected_mqv else 'Within-track; cross-track same-direction; cross-track opposite-direction',
                    colorbars=f'Seven bars between rows {last_static} and {last_static+1}; joint panels share fifth-column A_delta',
                    final_width_mm=180,
                    row_gaps_inches='0.045 within-track; 0.43 at colourbars; 0.06 within cross-track groups; 0.12 between cross-track groups')
        fig.savefig(args.out/f'{name}_preview.png', dpi=300, facecolor='white')
        if fig.highlight_support:
            layouts[name]['highlight'] = dict(locations=highlights, support=fig.highlight_support,
                                             rule='Circle only when its area contains finite unmasked values; spatial panels only')
        save_figure(fig, args.out/name)
        print(f'{name}: exported', flush=True)
    pd.concat(summaries, ignore_index=True).to_csv(args.out/'pixel_summary.csv', index=False)
    write_json(args.out/'figure_receipt.json', dict(
        status='rendered_pending_visual_review', sources=inputs, layouts=layouts,
        terrain=terrain,
        within_track_display_support=display_support,
        loyo_display_support=gain_support, anf_window_support=anf_support,
        loyo_display=dict(range_dB=[-1, 2], normalization='Normalize', ticks=[-1, 0, 1, 2],
                          neutral_dB=0, neutral_position=1/3,
                          palette='RdBu resampled to preserve neutral zero on a linear dB axis'),
        anf_axes=dict(scale='log', range=[.1, 100], ticks=[.1, 1, 10, 100],
                      log10_bin_width=.05, bins_per_axis=60, rebinning='Original finite Q1 A_delta pixels and paired fixed track ANF',
                      minimum_display_count=1),
        summary_note='pixel_summary.csv is the unchanged frozen table; its clipping columns refer to the original display. Current clipping is recorded in loyo_display_support and anf_window_support.',
        display_mask='Static LIA, ANF and DEM intersected with finite Q1 mean_abs_diff (at least two valid pairs); LOYO retains its own support',
        source_script_sha256=sha(Path(__file__)), layout_script_sha256=sha(Path(__file__).with_name('q1_figure7_tile_vv.py')),
        scientific_changes='Frozen pixel statistics unchanged; ANF conditional means recomputed from original pixels in log-spaced bins; LIA bins unchanged',
        colorbars=('Seven middle bars; joint panels share fifth-column A_delta' if (args.mpu_only or (args.mqv_only and not args.split_mqv)) and terrain else
                   'Below last row; cross-track A_delta spans the last three columns; titles above first row' if args.bottom_legends else
                   'Above first row: numbers, ticks, colourbar, subtitle; joint geometry shares A_delta' if args.top_legends else
                   'Between rows two and three on both plates; subtitles above; cross-track geometry shares the A_delta scale' if args.split_mqv else
                   'Four bars between opposite- and same-direction groups; column-four A_delta bar also applies to LIA/ANF; subtitles above' if args.cross_only else
                   'All six bars between within-track and cross-track groups, subtitles above; column-four A_delta bar also applies to the joint panels'
                   if args.by_tile else 'Spatial bars at bottom; cross-track LIA and ANF bars vertical in first-row fifth slot; external titles; range extensions preserved'),
        files={p.name: sha(p) for p in args.out.iterdir() if p.suffix in ['.pdf', '.svg', '.png', '.csv']}))


if __name__ == '__main__':
    main()
