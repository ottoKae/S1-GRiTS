"""Plot full-period, power-correct ASC trajectories from the audited Q1 archive."""
import argparse
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator
import pandas as pd


BASE = Path(__file__).resolve().parents[1] / 'experiments/figure5-layout-20261123/native_series'
CROPS = [
    ('PALM', 'Oil Palm', '#D94B36', 'o'),
    ('ANNUAL_CROPS', 'Paddy', '#20639B', 's'),
    ('TECA', 'Teak', '#3CAEA3', '^'),
    ('Banana', 'Banana', '#F6D55C', 'd'),
    ('MAIZE', 'Maize', '#8055A2', 'v'),
    ('SOYBEAN', 'Soybean', '#A46936', 'P'),
    ('FOREST', 'Native forest', '#3F6B45', 'X'),
    ('PARAMO', 'Alpine plant', '#626B73', '*'),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--extra-series', type=Path)
    parser.add_argument('--natural-series', type=Path)
    parser.add_argument('--split-classes', action='store_true', help='Eight classes in two columns, VV above VH')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    acceptance = json.loads((BASE/'extraction_acceptance.json').read_text())
    source = BASE/'crop_date_statistics.csv'
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    assert acceptance['passed'] and digest == acceptance['files_sha256'][source.name]
    summary = pd.read_csv(source)
    sources = [dict(path=str(source), sha256=digest)]
    sample_positions = acceptance['samples']*acceptance['events']
    if args.extra_series:
        extra_source = args.extra_series/'crop_date_statistics.csv'
        extra_acceptance = json.loads((args.extra_series/'extraction_acceptance.json').read_text())
        verification = json.loads((args.extra_series/'independent_verification.json').read_text())
        extra_digest = hashlib.sha256(extra_source.read_bytes()).hexdigest()
        assert extra_acceptance['passed'] and verification['passed']
        assert extra_digest == extra_acceptance['files_sha256'][extra_source.name]
        pd.testing.assert_frame_equal(pd.read_csv(BASE/'events.csv'), pd.read_csv(args.extra_series/'events.csv'))
        extra = pd.read_csv(extra_source)
        assert set(extra.crop) == {'MAIZE', 'SOYBEAN'}
        summary = pd.concat([summary, extra], ignore_index=True)
        sources.append(dict(path=str(extra_source), sha256=extra_digest))
        sample_positions += extra_acceptance['samples']*extra_acceptance['events']
    if args.natural_series:
        for tile, crop in [('17MPU','FOREST'),('17MQV','PARAMO')]:
            folder = args.natural_series/tile/'results'
            natural_source = folder/'crop_date_statistics.csv'
            verified = json.loads((folder/'independent_verification.json').read_text())
            accepted = json.loads((folder/'extraction_acceptance.json').read_text())
            contract = json.loads((folder/'contract.json').read_text())
            natural_digest = hashlib.sha256(natural_source.read_bytes()).hexdigest()
            assert verified['passed'] and accepted['passed']
            assert natural_digest == accepted['files_sha256'][natural_source.name]
            assert contract['tile'] == tile and contract['direction'] == 'ASCENDING' and contract['track'] == 18
            assert contract['db_formula'] == '10*log10(gamma0 power)'
            natural = pd.read_csv(natural_source)
            assert set(natural.crop) == {crop}
            if tile == '17MPU':
                pd.testing.assert_frame_equal(pd.read_csv(BASE/'events.csv'),pd.read_csv(folder/'events.csv'))
            summary = pd.concat([summary,natural],ignore_index=True)
            sources.append(dict(path=str(natural_source),sha256=natural_digest,tile=tile))
            sample_positions += accepted['samples']*accepted['events']
    crops = [spec for spec in CROPS if spec[0] in set(summary.crop)]
    groups = [crops]
    if args.split_classes:
        lookup = {spec[0]: spec for spec in crops}
        groups = [[lookup[crop] for crop in ids] for ids in
                  [('Banana','FOREST','SOYBEAN','ANNUAL_CROPS'),('PALM','TECA','MAIZE','PARAMO')]]
        assert len(crops) == 8 and {spec[0] for group in groups for spec in group} == set(lookup)
    summary['date'] = pd.to_datetime(summary.date, utc=True).dt.tz_localize(None)
    assert not summary.duplicated(['event_id', 'crop', 'polarization']).any()
    summary = summary.sort_values(['crop', 'polarization', 'date'])
    summary.to_csv(args.out/'crop_date_statistics.csv', index=False)

    plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans'],
                         'font.size': 7, 'axes.linewidth': .65, 'axes.unicode_minus': False,
                         'xtick.direction': 'in', 'ytick.direction': 'in',
                         'pdf.fonttype': 42, 'svg.fonttype': 'none'})
    original_panel_mm = (43.86-.23-4.695)/2.07
    top_margin_mm = .23 if args.split_classes else (3.2 if args.natural_series else .23)
    height_mm = top_margin_mm+4.695+original_panel_mm*(2*1.1+.07)
    width_mm = 184.0 if args.split_classes else 180
    column_gap_mm = 1.5 if args.split_classes else 0
    panel_width_mm = (width_mm-5.5-3.6-column_gap_mm)/len(groups)
    fig, grid = plt.subplots(2, len(groups), figsize=(width_mm/25.4, height_mm/25.4),
                             sharex=True, sharey='row', squeeze=False)
    fig.subplots_adjust(left=5.5/width_mm, right=1-3.6/width_mm, top=1-top_margin_mm/height_mm,
                        bottom=4.695/height_mm, hspace=.07/1.1, wspace=column_gap_mm/panel_width_mm)
    axes = grid.ravel()
    panels = []
    for index, ax in enumerate(axes):
        row, col = divmod(index,len(groups))
        polarization, ylim = ('VV',(-19,0)) if row == 0 else ('VH',(-24,-7))
        panel = 'efgh'[index]
        panels.append(dict(label=panel,polarization=polarization,classes=[spec[0] for spec in groups[col]]))
        for crop, label, color, marker in groups[col]:
            stats = summary[(summary.crop == crop) & (summary.polarization == polarization)]
            ax.fill_between(stats.date, stats['mean']-stats['std'], stats['mean']+stats['std'],
                            color=color, alpha=.12, linewidth=0, zorder=1)
            ax.plot(stats.date, stats['mean'], color=color, linewidth=.65, marker=marker,
                    linestyle='--' if crop == 'PARAMO' else '-',
                    markersize=1.2 if args.split_classes else 1.7, markerfacecolor='white', markeredgecolor=color,
                    markeredgewidth=.5, label=label, zorder=10)
        ax.set_ylim(ylim)
        ax.set_xlim(pd.Timestamp('2016-04-01'), pd.Timestamp('2026-12-31'))
        ax.set_yticks([-15, -10, -5] if polarization == 'VV' else [-20, -15, -10])
        ax.yaxis.set_minor_locator(MultipleLocator(1))
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))
        ax.xaxis.set_minor_locator(mdates.MonthLocator(bymonth=7))
        ax.grid(axis='y', which='major', linewidth=.4, alpha=.25, color='gray', linestyle='--')
        ax.grid(axis='x', which='major', linewidth=.4, alpha=.25, color='gray', linestyle='-')
        ax.grid(axis='x', which='minor', linewidth=.4, alpha=.22, color='gray', linestyle=':')
        ax.tick_params(axis='both', which='major', length=2, pad=1)
        ax.tick_params(axis='y', which='minor', length=1)
        ax.tick_params(axis='x', which='minor', bottom=False)
        if col:
            ax.tick_params(axis='y',which='both',left=False,right=False,labelleft=False,labelright=False)
        ax.text(2/panel_width_mm if args.split_classes else .014, .02, f'({panel})', transform=ax.transAxes, fontsize=7, fontweight='bold', zorder=20,
                va='bottom', ha='left', bbox=dict(facecolor='white', alpha=.3 if args.split_classes else .8, edgecolor='none', pad=.5))
        ax.text(7.5/panel_width_mm if args.split_classes else .045, .02, polarization+' (dB)', transform=ax.transAxes, fontsize=7, zorder=20,
                va='bottom', ha='left', bbox=dict(facecolor='white', alpha=.3 if args.split_classes else .8, edgecolor='none', pad=.5))
    legends = []
    for index, ax in enumerate(axes):
        group = groups[index % len(groups)]
        placement = dict(loc='lower right',handlelength=1.6) if args.split_classes else dict(loc='lower right')
        legends.append(ax.legend(ncol=len(group), frameon=True, framealpha=.3 if args.split_classes else .9, edgecolor='none',
                       facecolor='white', fontsize=6.5, handletextpad=.3, columnspacing=.8,
                       borderaxespad=.1, borderpad=.2, **placement))
    if args.natural_series and not args.split_classes:
        fig.text(.98,1-.35/height_mm,'ASC 18 | 17MPU: six crops and native forest; 17MQV: Alpine plant (dashed)',
                 ha='right',va='top',fontsize=6.5)
    for ax in grid[0]:
        ax.tick_params(axis='x', which='both', labelbottom=False)
    for ax in grid[1]:
        ax.tick_params(axis='x', which='major', pad=2.5)
    fig.canvas.draw()
    if args.split_classes:
        assert all(left.get_shared_y_axes().joined(left,right) for left,right in grid)
        for ax,legend in zip(axes,legends):
            bounds = legend.get_window_extent(fig.canvas.get_renderer())
            assert bounds.x0 >= ax.bbox.x0 and bounds.x1 <= ax.bbox.x1
            assert bounds.y0 >= ax.bbox.y0 and bounds.y1 <= ax.bbox.y1
            assert all(not bounds.overlaps(label.get_window_extent(fig.canvas.get_renderer())) for label in ax.texts)
    for ext in ['pdf', 'svg', 'png']:
        fig.savefig(args.out/f'Figure5_crop_timeseries.{ext}', dpi=600, facecolor='white')
    fig.savefig(args.out/'Figure5_crop_timeseries_preview.png', dpi=180, facecolor='white')
    plt.close(fig)
    receipt = dict(sources=sources,
                   total_sample_event_positions=sample_positions,
                   grouping='Per-acquisition mean and sample standard deviation of 10*log10(power); missing/unsupported observations remain gaps',
                   statistics_rows=len(summary), figure_size_mm=[width_mm, height_mm], panel_labels=[p['label'] for p in panels],
                   panels=panels,column_gap_mm=column_gap_mm,
                   legend_location='Lower right inside each VV and VH panel',
                   legend_background_alpha=[legend.get_frame().get_alpha() for legend in legends],
                   panel_label_background_alpha=[[label.get_bbox_patch().get_alpha() for label in ax.texts] for ax in axes],
                   shared_y_by_row=True,
                   y_tick_labels_visible=[any(t.get_visible() for t in ax.get_yticklabels()) for ax in axes],
                   class_colors={label: color for _, label, color, _ in crops},
                   class_tiles={label: '17MQV' if crop=='PARAMO' else '17MPU' for crop,label,_,_ in crops},
                   axes_left_mm=axes[0].get_position().x0*width_mm,
                   axes_top_margin_mm=(1-axes[0].get_position().y1)*height_mm,
                   panel_gap_mm=(grid[0,0].get_position().y0-grid[1,0].get_position().y1)*height_mm,
                   panel_heights_mm=[ax.get_position().height*height_mm for ax in axes],
                   panel_widths_mm=[ax.get_position().width*width_mm for ax in axes],
                   panel_height_scale=1.1,
                   x_tick_label_pad_pt=2.5,
                   axis_titles='Inside every panel, to the right of its lower-left letter',
                   x_limits=[mdates.num2date(v).date().isoformat() for v in axes[0].get_xlim()],
                   y_limits={p: list(ax.get_ylim()) for p, ax in zip(['VV', 'VH'], grid[:,0])},
                   y_major_ticks={p: ax.get_yticks().tolist() for p, ax in zip(['VV', 'VH'], grid[:,0])},
                   curves='Full-period native burst observations, Q1 source selection, no monthly compositing',
                   extraction_acceptance=str(BASE/'extraction_acceptance.json'),
                   actual_time_range=summary[summary['count']>=2].groupby('polarization').date.agg(['min','max']).astype(str).to_dict('index'),
                   class_time_ranges={crop: frame[frame['count']>=2].groupby('polarization').date.agg(['min','max']).astype(str).to_dict('index')
                                      for crop,frame in summary.groupby('crop')},
                   source_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   outputs={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in args.out.glob('Figure5_crop_timeseries*')})
    (args.out/'crop_receipt.json').write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'sample_event_positions':receipt['total_sample_event_positions'], 'statistics_rows':len(summary), 'size_mm':[width_mm,height_mm]}))


if __name__ == '__main__':
    main()
