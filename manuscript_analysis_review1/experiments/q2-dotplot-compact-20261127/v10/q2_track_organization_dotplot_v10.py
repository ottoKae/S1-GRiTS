"""Compact layout of the author-supplied Q2 dot / dumbbell plot.

Keep q2_track_organization.csv beside this script.
Dependencies: matplotlib, numpy, pandas.
Outputs are written to ./figures/ beside the script.
"""
from pathlib import Path
import argparse
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FormatStrFormatter
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'q2_track_organization.csv'
OUT = ROOT / 'figures'

CLASS_LABELS = {
    'Native forest': 'Native forest',
    'Paramo': 'Alpine plant',
    'Oil Palm': 'Oil palm',
    'Banana': 'Banana',
    'Paddy': 'Paddy rice',
    'Maize': 'Maize',
    'Soybean': 'Soybean',
    'Teak': 'Teak',
}

# Preserve the class order supplied by the author.
CLASS_ORDER = [
    'Paddy', 'Paramo', 'Native forest', 'Soybean',
    'Maize', 'Teak', 'Oil Palm', 'Banana'
]

# Grouped by track-organization regime in 17MQV
COMBO_ORDER = [
    'A18+A120', 'D40+D142',
    'A120+D40', 'A120+D142', 'A18+D40', 'A18+D142',
    'A18+A120+D40+D142',
]
COMBO_LABELS = {
    'A18+A120': 'A18 + A120',
    'D40+D142': 'D40 + D142',
    'A120+D40': 'A120 + D40',
    'A120+D142': 'A120 + D142',
    'A18+D40': 'A18 + D40',
    'A18+D142': 'A18 + D142',
    'A18+A120+D40+D142': 'All four',
}


def draw_dumbbell(ax, y, vv, vh, color, ms=5.5):
    """Draw a VV (filled circle) + VH (open diamond) pair linked by a thin line."""
    if np.isfinite(vv) and np.isfinite(vh):
        ax.plot([vv, vh], [y, y], color=color, lw=1.4, alpha=0.65, zorder=2)
    if np.isfinite(vv):
        ax.plot(vv, y, marker='o', markersize=ms, color=color,
                markeredgecolor='white', markeredgewidth=0.6, linestyle='none', zorder=4)
    if np.isfinite(vh):
        ax.plot(vh, y, marker='D', markersize=ms - 0.6, markerfacecolor='white',
                markeredgecolor=color, markeredgewidth=1.4, linestyle='none', zorder=3)


def style_axis(ax, xlim, xticks, tick_format):
    ax.set_xlim(xlim)
    ax.set_xticks(xticks)
    ax.xaxis.grid(True, linestyle=':', linewidth=0.6, color='#c2c9cf')
    ax.set_yticks(ax.get_yticks()[:-1] + 0.5, minor=True)
    ax.yaxis.grid(True, which='minor', linestyle='-', linewidth=0.45, color='#d7dde2')
    ax.tick_params(axis='y', which='minor', length=0)
    ax.xaxis.set_major_formatter(FormatStrFormatter(tick_format))
    ax.set_axisbelow(True)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color('#888e96')
    ax.spines['bottom'].set_color('#888e96')
    ax.tick_params(axis='x', labelsize=9, colors='#333333', length=3.5, width=0.6)
    ax.tick_params(axis='y', labelsize=9.5, colors='#222222', length=0, pad=6)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=SOURCE)
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    output = args.out
    output.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(args.data, dtype={'eligible_years': str}).fillna({'eligible_years': ''})

    plt.rcParams.update({
        'font.family': ['Arial', 'DejaVu Sans'],
        'font.size': 10,
        'pdf.fonttype': 42,
        'ps.fonttype': 42,
        'svg.fonttype': 'none',
        'axes.linewidth': 0.7,
        'mathtext.fontset': 'dejavusans',
    })

    fig, axes = plt.subplots(
        2, 2, figsize=(10.8, 5.8), sharex='col',
        gridspec_kw={'height_ratios': [8, 7], 'hspace': 0.07, 'wspace': 0.025}
    )
    fig.subplots_adjust(left=0.13, right=0.985, top=0.985, bottom=0.105)

    tile_colors = {'17MPU': '#203864', '17MQV': '#df8a35'}
    class_colors = {'Native forest': '#56874b', 'Paramo': '#10147e'}

    metric_cfg = {
        'D': {'title': 'Interannual change', 'xlim': (0.38, 0.72),
              'xticks': np.arange(0.40, 0.71, 0.05), 'xlabel': r'Mean $|\delta D|$ (dB)'},
        'R': {'title': 'Within-year variability', 'xlim': (0.58, 1.28),
              'xticks': np.arange(0.60, 1.26, 0.10), 'xlabel': r'Mean $|\delta R|$ (dB)'},
    }

    # =========================================================================
    # Row 1: Across land-cover classes (A18 + D40)
    # =========================================================================
    part_a = df[df['combination'] == 'A18+D40']
    y_a = np.arange(len(CLASS_ORDER))
    offsets_a = {'17MPU': -0.15, '17MQV': +0.15}

    for col, metric in enumerate(['D', 'R']):
        ax = axes[0, col]
        cfg = metric_cfg[metric]
        sub = part_a[part_a['metric'] == metric]

        for i in range(0, len(CLASS_ORDER), 2):
            ax.axhspan(i - 0.5, i + 0.5, color='#f2f9fd', zorder=0)

        for i, cls in enumerate(CLASS_ORDER):
            for tile in ['17MPU', '17MQV']:
                s = sub[(sub['class_name'] == cls) & (sub['tile'] == tile)]
                vv = s.loc[s['role'] == 'vv', 'mean_abs'].values
                vh = s.loc[s['role'] == 'vh', 'mean_abs'].values
                draw_dumbbell(
                    ax, i + offsets_a[tile],
                    vv[0] if len(vv) else np.nan,
                    vh[0] if len(vh) else np.nan,
                    tile_colors[tile]
                )

        ax.set_ylim(len(CLASS_ORDER) - 0.5, -0.5)
        ax.set_yticks(y_a)
        ax.set_yticklabels([CLASS_LABELS[c] for c in CLASS_ORDER] if col == 0 else [])
        style_axis(ax, cfg['xlim'], cfg['xticks'], '%.1f' if metric == 'R' else '%.2f')
        ax.tick_params(axis='x', labelbottom=False)
        ax.set_xlabel(cfg['xlabel'] if ax is axes[1, col] else '', fontsize=9.8, labelpad=3)
        ax.text(.015, .97, f"({'ab'[col]})", transform=ax.transAxes,
                ha='left', va='top', fontsize=10, fontweight='bold', color='#203864')

    # =========================================================================
    # Row 2: Across track combinations (17MQV: Native forest & Alpine plant)
    # =========================================================================
    part_b = df[(df['tile'] == '17MQV') & (df['class_name'].isin(['Native forest', 'Paramo']))]
    y_b = np.arange(len(COMBO_ORDER))
    offsets_b = {'Native forest': -0.15, 'Paramo': +0.15}

    for col, metric in enumerate(['D', 'R']):
        ax = axes[1, col]
        cfg = metric_cfg[metric]
        sub = part_b[part_b['metric'] == metric]

        ax.axhspan(-0.5, 1.5, color='#f1f8ec', zorder=0)
        ax.axhspan(5.5, 6.5, color='#ffefdb', zorder=0)
        # Shared track combination links the upper and lower panels.
        reference_row = COMBO_ORDER.index('A18+D40')
        ax.axhspan(reference_row - 0.5, reference_row + 0.5,
                   facecolor='#e9edf1', edgecolor='none', zorder=0)
        ax.axhline(1.5, color='#a7b0b8', lw=0.8, ls='-', zorder=1)
        ax.axhline(5.5, color='#a7b0b8', lw=0.8, ls='-', zorder=1)

        for i, combo in enumerate(COMBO_ORDER):
            for cls in ['Native forest', 'Paramo']:
                s = sub[(sub['combination'] == combo) & (sub['class_name'] == cls)]
                vv = s.loc[s['role'] == 'vv', 'mean_abs'].values
                vh = s.loc[s['role'] == 'vh', 'mean_abs'].values
                draw_dumbbell(
                    ax, i + offsets_b[cls],
                    vv[0] if len(vv) else np.nan,
                    vh[0] if len(vh) else np.nan,
                    class_colors[cls]
                )

        ax.set_ylim(len(COMBO_ORDER) - 0.5, -0.5)
        ax.set_yticks(y_b)
        ax.set_yticklabels([COMBO_LABELS[c] for c in COMBO_ORDER] if col == 0 else [])
        style_axis(ax, cfg['xlim'], cfg['xticks'], '%.1f' if metric == 'R' else '%.2f')
        ax.set_xlabel(cfg['xlabel'] if ax is axes[1, col] else '', fontsize=9.8, labelpad=3)
        ax.text(.015, .97, f"({'cd'[col]})", transform=ax.transAxes,
                ha='left', va='top', fontsize=10, fontweight='bold', color='#203864')

    # Each row shares a legend combining category colors and polarization symbols.
    for row, categories, location in [(0, tile_colors, 'lower right'),
                                       (1, {CLASS_LABELS[k]: v for k, v in class_colors.items()}, 'lower left')]:
        handles = []
        for label, color in categories.items():
            for pol, marker in [('VV', 'o'), ('VH', 'D')]:
                handles.append(Line2D([0], [0], marker=marker, linestyle='none',
                                      markerfacecolor=color if pol == 'VV' else 'white',
                                      markeredgecolor=color, markeredgewidth=1.1, markersize=5,
                                      label=f'{label} ({pol})'))
        axes[row, 1].legend(handles=handles, loc=location, ncol=1, fontsize=7.8,
                            frameon=True, facecolor='white', edgecolor='none', framealpha=.95,
                            handlelength=.8, handletextpad=.4, borderpad=.3,
                            columnspacing=.85, labelspacing=.28, borderaxespad=.4)

    for ext in ['png', 'pdf', 'svg']:
        fig.savefig(output / f'q2_track_organization_dotplot_v10.{ext}', dpi=220,
                    bbox_inches='tight', pad_inches=0.07)
    plt.close(fig)
    print(f'Saved figures to {output}')


if __name__ == '__main__':
    main()
