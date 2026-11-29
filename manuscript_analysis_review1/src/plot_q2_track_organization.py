"""Preview track-organization effects from the accepted Q2 summary tables."""
from pathlib import Path
import hashlib
import json

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
from matplotlib.patches import Rectangle, Patch
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'experiments/q2-track-organization-20261127/final_results'
OUT = ROOT / 'experiments/q2-track-organization-20261127/figure_preview'
CLASSES = ['Native forest', 'Paramo', 'Oil Palm', 'Banana', 'Paddy', 'Maize', 'Soybean', 'Teak']
LABELS = ['Native forest', 'Alpine plant', 'Oil palm', 'Banana', 'Paddy rice', 'Maize', 'Soybean', 'Teak']
COLUMNS = [('17MPU', 'A18+D40'), ('17MQV', 'A18+A120'), ('17MQV', 'D40+D142'),
           ('17MQV', 'A18+D40'), ('17MQV', 'A18+D142'), ('17MQV', 'A120+D40'),
           ('17MQV', 'A120+D142'), ('17MQV', 'A18+A120+D40+D142')]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    parts, yearly, unique, hashes = [], [], [], {}
    for tile in ['17MPU', '17MQV']:
        receipt = json.loads((SOURCE / tile / 'scientific_acceptance.json').read_text())
        assert receipt['passed'] and receipt['blocks'] == receipt['expected_blocks']
        for name, expected in receipt['files'].items():
            path = SOURCE / tile / name
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            assert digest == expected, path
            hashes[f'{tile}/{name}'] = digest
        parts.append(pd.read_csv(SOURCE / tile / 'class_combination_summary.csv'))
        yearly.append(pd.read_csv(SOURCE / tile / 'class_annual_summary.csv'))
        unique.append(pd.read_csv(SOURCE / tile / 'class_unique_support_summary.csv'))
    data, annual, support = map(pd.concat, [parts, yearly, unique])
    keys = ['tile', 'role', 'combination', 'class_name', 'metric']
    assert not data.duplicated(keys).any()
    assert data.loc[data.eligible_pixel_years.eq(0), 'mean_abs'].isna().all()
    plt.rcParams.update({'font.family': 'Arial', 'font.size': 10,
                         'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'none',
                         'axes.linewidth': 0.65, 'mathtext.fontset': 'dejavusans'})
    fig, axes = plt.subplots(2, 2, figsize=(13.2, 8.6))
    fig.subplots_adjust(left=0.115, right=0.98, bottom=0.205, top=0.89,
                        wspace=0.12, hspace=0.60)
    cmaps = [plt.colormaps['YlGnBu'].copy(), plt.colormaps['YlOrRd'].copy()]
    norms = [Normalize(0, np.ceil(data.loc[data.metric.eq(metric), 'mean_abs'].max() / .2) * .2)
             for metric in ['D', 'R']]
    meshes, exports = {}, []
    for row, role in enumerate(['vv', 'vh']):
        for col, metric in enumerate(['D', 'R']):
            ax = axes[row, col]
            arr = np.full((8, 8), np.nan)
            year_labels = []
            for j, (tile, combo) in enumerate(COLUMNS):
                selected = data[data.tile.eq(tile) & data.role.eq(role) & data.metric.eq(metric)
                                & data.combination.eq(combo)].set_index('class_name')
                arr[:, j] = selected.reindex(CLASSES).mean_abs
                years = annual[annual.tile.eq(tile) & annual.role.eq(role) & annual.metric.eq(metric)
                               & annual.combination.eq(combo) & annual.eligible_pixels.gt(0)].year
                year_labels.append(compact_years(years))
                for klass in CLASSES:
                    s = support[support.tile.eq(tile) & support.role.eq(role)
                                & support.combination.eq(combo) & support.class_name.eq(klass)]
                    a = annual[annual.tile.eq(tile) & annual.role.eq(role) & annual.metric.eq(metric)
                               & annual.combination.eq(combo) & annual.class_name.eq(klass)
                               & annual.eligible_pixels.gt(0)]
                    exports.append(dict(tile=tile, role=role, combination=combo, class_name=klass,
                                        metric=metric, mean_abs=selected.loc[klass, 'mean_abs'],
                                        eligible_pixel_years=selected.loc[klass, 'eligible_pixel_years'],
                                        eligible_pixels_any_year=s[f'eligible_pixels_any_year_{metric}'].min(),
                                        eligible_years=','.join(str(y) for y in sorted(a.year.unique()))))
            cmap = cmaps[col]
            cmap.set_bad('#e7e9eb')
            mesh = ax.pcolormesh(np.arange(9), np.arange(9), np.ma.masked_invalid(arr),
                                 cmap=cmap, norm=norms[col], edgecolors='white', linewidth=.9,
                                 rasterized=False)
            meshes[col] = mesh
            ax.set(xlim=(0, 8), ylim=(8, 0), yticks=np.arange(8)+.5,
                   xticks=np.arange(8)+.5)
            ax.set_yticklabels(LABELS if col == 0 else [''] * 8)
            ax.set_xticklabels([combo.replace('+', '\n+ ') if combo.count('+') == 1 else 'All four'
                                for _, combo in COLUMNS], fontsize=8.3)
            ax.tick_params(axis='both', length=0, pad=5)
            ax.axvline(1, color='#555d66', linewidth=1.1)
            ax.axvline(3, color='#a5aab0', linewidth=.8)
            ax.axvline(7, color='#a5aab0', linewidth=.8)
            ax.add_patch(Rectangle((1, 0), 2, 8, fill=False, edgecolor='#237f7b', linewidth=1.6))
            for i in range(8):
                for j in range(8):
                    value = arr[i, j]
                    if np.isfinite(value):
                        rgb = np.array(cmap(norms[col](value))[:3])
                        color = 'white' if rgb @ np.array([.2126, .7152, .0722]) < .50 else '#222222'
                        label = f'{value:.2f}'
                    else:
                        color, label = '#8b9096', '–'
                    ax.text(j+.5, i+.5, label, ha='center', va='center', fontsize=9, color=color)
            ax.text(.0625, 1.035, '17MPU', transform=ax.transAxes, ha='center', fontsize=9)
            ax.text(.5625, 1.035, '17MQV', transform=ax.transAxes, ha='center', fontsize=9)
            ax.plot([0, .125], [1.015, 1.015], transform=ax.transAxes, color='#555d66', lw=.7, clip_on=False)
            ax.plot([.125, 1], [1.015, 1.015], transform=ax.transAxes, color='#555d66', lw=.7, clip_on=False)
            title = 'Interannual change' if metric == 'D' else 'Within-year variability'
            ax.text(0, 1.14, f'({chr(97+row*2+col)})  {role.upper()} · {title}',
                    transform=ax.transAxes, fontsize=12, fontweight='bold', va='bottom')
            for j, label in enumerate(year_labels):
                ax.text((j+.5)/8, -.19, label, transform=ax.transAxes, ha='center',
                        va='top', fontsize=7, color='#626970')
            if col == 0:
                ax.text(-.025, -.19, 'Years¹', transform=ax.transAxes, ha='right', va='top',
                        fontsize=7, color='#626970')
    for col, metric in enumerate(['D', 'R']):
        pos = axes[1, col].get_position()
        cax = fig.add_axes([pos.x0+.04, .095, pos.width-.08, .015])
        bar = fig.colorbar(meshes[col], cax=cax, orientation='horizontal')
        bar.solids.set_rasterized(False)
        bar.set_ticks(np.arange(0, norms[col].vmax+.01, .2))
        bar.ax.tick_params(labelsize=8, length=3, width=.6, pad=2)
        bar.outline.set_linewidth(.6)
        bar.set_label(r'Mean $|\delta '+metric+r'|$ (dB)', fontsize=10, labelpad=3)
    fig.legend(handles=[Patch(facecolor='none', edgecolor='#237f7b', linewidth=1.6,
                              label='Same-direction, cross-track'),
                        Patch(facecolor='#e7e9eb', edgecolor='white', label='No eligible support')],
               loc='upper center', bbox_to_anchor=(.55, .998), ncol=2, frameon=False, fontsize=9)
    fig.text(.115, .012, 'A = ascending; D = descending.  ¹Years with any eligible support (20xx); coverage varies by class and pixel.',
             fontsize=8, color='#626970')
    for ext in ['pdf', 'svg', 'png']:
        fig.savefig(OUT / f'q2_track_organization_preview.{ext}', dpi=220,
                    bbox_inches='tight', pad_inches=.10)
    plt.close(fig)
    exported = pd.DataFrame(exports)
    assert len(exported) == 256
    exported.to_csv(OUT / 'plotted_values_and_support.csv', index=False)
    (OUT / 'provenance.json').write_text(json.dumps({
        'source_sha256': hashes, 'panels': 4, 'columns': COLUMNS,
        'measure': 'Equal-member mean of pixel-year mean absolute mixed-minus-member feature differences',
        'missing_values': 'No eligible support; never converted to zero',
        'main_manuscript_modified': False,
    }, indent=2) + '\n')
    print(OUT)


def compact_years(values):
    years = sorted(set(int(y) for y in values))
    if not years:
        return '–'
    runs, start, end = [], years[0], years[0]
    for y in years[1:] + [None]:
        if y == end + 1:
            end = y
        else:
            runs.append(f'{start % 100:02d}' if start == end else f'{start % 100:02d}–{end % 100:02d}')
            start = end = y
    return ', '.join(runs)


if __name__ == '__main__':
    assert compact_years([2018, 2021, 2022, 2023, 2024, 2025]) == '18, 21–25'
    main()
