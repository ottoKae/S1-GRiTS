import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from q1_figure7_combined_vv import log_anf_bins
from q1_figure7_tile_vv import ROWS, draw_transposed, draw_wide


def test_log_bins_use_individual_pixels_and_keep_endpoint_support():
    x = np.array([[1., 1.01, 1.02, .1, 100., .05, 2., 3., 0., np.nan]])
    y = np.array([[2., 2.01, 2.02, .1, 100., 1., 2., 3., 1., 1.]])
    a = np.array([[1., 2., 9., 4., 5., 6., np.nan, 8., 2., 3.]])
    valid = np.ones(x.shape, dtype=bool)
    valid[0, 7] = False
    table, support = log_anf_bins(dict(anf=x, valid=valid), dict(anf=y, valid=valid), a)
    assert support['valid_pixels'] == 6 and support['displayed_pixels'] == 5
    assert int(table['count'].sum()) == 5
    grouped = table[table['count'] == 3].iloc[0]
    assert grouped.mean_abs_diff == 4. and grouped.mean_abs_diff_sum == 12.
    assert table.loc[table.x_bin == 0, 'mean_abs_diff'].item() == 4.
    assert table.loc[table.x_bin == 59, 'mean_abs_diff'].item() == 5.
    np.testing.assert_allclose(np.log10(table.x_right/table.x_left), .05)
    np.testing.assert_allclose(np.log10(table.y_top/table.y_bottom), .05)


def test_cross_columns_align_with_within_and_legends_only_occupy_first_row(tmp_path):
    path = tmp_path/'map.npy'
    values = np.ones((2, 2))
    np.save(path, values)
    grid = dict(shape=[2, 2], transform=[30., 0, 600000., 0, -30., 9900060.], crs='EPSG:32717')
    common = dict(tile='17MPU', grid=grid, maps={m: path for m, *_ in ROWS[:4]})
    track = dict(anf=values, valid=np.ones((2, 2), dtype=bool))
    anf, _ = log_anf_bins(track, track, values)
    lia = pd.DataFrame(dict(x_bin=[1], y_bin=[2], mean_abs_diff=[1.]))
    within = [dict(common, pair='ASC018', family='nonshared_phase0',
                   static={k: values for k in ['dem', 'lia', 'anf']}, bins={})]
    cross = [dict(common, pair=p, family='cross', static={}, bins=dict(lia=lia, anf=anf))
             for p in ['A018_D040', 'A120_D142']]
    a, b = draw_wide('combined', None, within), draw_wide('combined', None, cross)
    assert a.get_size_inches()[0] == b.get_size_inches()[0]
    axes_a = {ax.get_label().split(':')[-1]: ax for ax in a.axes if ':' in ax.get_label()}
    axes_b = {ax.get_label(): ax for ax in b.axes if ':' in ax.get_label()}
    for metric, *_ in ROWS:
        pos_a = axes_a[metric].get_position()
        pos_b = axes_b['17MPU:A018_D040:'+metric].get_position()
        np.testing.assert_allclose([pos_a.x0, pos_a.width], [pos_b.x0, pos_b.width])
    legends = [ax for ax in b.axes if ax.get_label().startswith('legend_')]
    assert len(legends) == 2
    first = axes_b['17MPU:A018_D040:lia'].get_position()
    for ax in legends:
        pos = ax.get_position()
        assert first.y0 < pos.y0 < pos.y1 < first.y1
        assert axes_a['dem'].get_position().x0 < pos.x0 < pos.x1 < axes_a['dem'].get_position().x1
    assert len(axes_b) == 12
    np.testing.assert_allclose(axes_b['17MPU:A018_D040:anf'].collections[0].get_array(), [1.])
    plt.close(a)
    plt.close(b)

    identities = [('17MPU', 'A018_D040'), ('17MQV', 'A018_D040'), ('17MQV', 'A120_D142'),
                  ('17MQV', 'A018_A120'), ('17MQV', 'D040_D142')]
    cross = [dict(common, tile=tile, pair=pair, family='cross' if i < 3 else 'aux_4_6d',
                  static={}, bins=dict(lia=lia, anf=anf)) for i, (tile, pair) in enumerate(identities)]
    fig = draw_wide('combined', None, cross, align_cross=True)
    panels = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
    bars = [ax for ax in fig.axes if ':' not in ax.get_label()]
    assert len(panels) == 30 and len(bars) == 4
    assert fig.get_size_inches()[0] == 7.2047
    metrics = ['abs_mean_diff', 'SD_delta', 'loyo_mean_gain', 'mean_abs_diff', 'lia', 'anf']
    for row, (tile, pair) in enumerate(identities):
        ordered = [panels[f'{tile}:{pair}:{metric}'] for metric in metrics]
        assert [ax.get_position().x0 for ax in ordered] == sorted(ax.get_position().x0 for ax in ordered)
        for ax in ordered[:4]:
            np.testing.assert_array_equal(ax.images[0].get_array(), values)
        assert ordered[-2].xaxis_inverted() and ordered[-2].yaxis_inverted()
        assert not ordered[-1].xaxis_inverted() and not ordered[-1].yaxis_inverted()
    assert panels['17MPU:A018_D040:abs_mean_diff'].texts[0].get_text() == '(a)'
    assert panels['17MQV:D040_D142:anf'].texts[0].get_text() == '(ad)'
    upper = panels['17MQV:A120_D142:abs_mean_diff'].get_position().y0
    lower = panels['17MQV:A018_A120:abs_mean_diff'].get_position().y1
    assert all(lower < ax.get_position().y0 < ax.get_position().y1 < upper for ax in bars)
    assert not any(ax.get_xlabel() for ax in bars)
    plt.close(fig)


def test_eight_row_tile_keeps_static_and_joint_geometry_separate(tmp_path):
    from matplotlib.colors import LogNorm
    path = tmp_path/'map.npy'
    values = np.ones((2, 2))
    np.save(path, values)
    grid = dict(shape=[2, 2], transform=[30., 0, 699960., 0, -30., 10000020.], crs='EPSG:32717')
    track = dict(anf=values, valid=np.ones((2, 2), dtype=bool))
    anf, _ = log_anf_bins(track, track, values)
    lia = pd.DataFrame(dict(x_bin=[1], y_bin=[2], mean_abs_diff=[1.]))
    maps = {m: path for m, *_ in ROWS[:4]}
    groups = [dict(pair=p, family='nonshared_phase0', maps=maps,
                   static=dict(lia=values, anf=values), bins={})
              for p in ['ASC018', 'ASC120', 'DESC040', 'DESC142']]
    groups += [dict(pair=p, family='cross' if i < 2 else 'aux_4_6d', maps=maps,
                    static={}, bins=dict(lia=lia, anf=anf))
               for i, p in enumerate(['A018_D040', 'A120_D142', 'A018_A120', 'D040_D142'])]
    fig = draw_wide('17MQV', grid, groups)
    axes = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
    assert len(axes) == 48 and len(fig.axes) == 56
    assert not any('dem' in label or 'legend_' in label for label in axes)
    assert isinstance(axes['ASC018:anf'].images[0].norm, LogNorm)
    assert not isinstance(axes['A018_D040:anf'].collections[0].norm, LogNorm)
    assert axes['A018_D040:anf'].get_xscale() == 'log'
    for metric, *_ in ROWS:
        assert len({round(axes[g['pair']+':'+metric].get_position().x0, 6) for g in groups}) == 1
    plt.close(fig)
    fig = draw_transposed([dict(g, tile='17MQV', grid=grid) for g in groups])
    axes = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
    assert len(axes) == 48 and len(fig.axes) == 56
    for metric, *_ in ROWS:
        assert len({round(axes['17MQV:'+g['pair']+':'+metric].get_position().y0, 6) for g in groups}) == 1
    np.testing.assert_array_equal(axes['17MQV:ASC018:anf'].images[0].get_array(), values)
    np.testing.assert_array_equal(axes['17MQV:A018_D040:anf'].collections[0].get_array(), [1.])
    static_bar = next(ax for ax in fig.axes if ax.get_label() == 'static_anf_colorbar')
    assert isinstance(static_bar._colorbar.norm, LogNorm)
    assert axes['17MQV:DESC142:anf'].get_position().x1 < static_bar.get_position().x0
    assert static_bar.get_position().x1 < axes['17MQV:A018_D040:anf'].get_position().x0
    joint_bars = [ax for ax in fig.axes if ax.get_ylabel() == r'$A_\Delta$ (dB)']
    assert len(joint_bars) == 2 and all(ax._colorbar.norm.vmax == 6 for ax in joint_bars)
    assert axes['17MQV:ASC018:anf'].get_xticklabels()[0].get_text().endswith('°W')
    plt.close(fig)

    fig = draw_wide('17MQV', grid, groups, align_tile=True)
    axes = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
    bars = [ax for ax in fig.axes if ':' not in ax.get_label()]
    assert len(axes) == 48 and len(bars) == 6
    assert fig.get_size_inches()[0] == 7.2047
    ordered = sorted((ax for key, ax in axes.items() if key.startswith('ASC018:')), key=lambda ax: ax.get_position().x0)
    assert [ax.get_label().split(':')[1] for ax in ordered] == ['abs_mean_diff', 'SD_delta', 'loyo_mean_gain', 'mean_abs_diff', 'lia', 'anf']
    assert axes['ASC018:abs_mean_diff'].texts[0].get_text() == '(a)'
    assert axes['D040_D142:anf'].texts[0].get_text() == '(av)'
    upper = axes['DESC142:abs_mean_diff'].get_position().y0
    lower = axes['A018_D040:abs_mean_diff'].get_position().y1
    assert all(lower < ax.get_position().y0 < ax.get_position().y1 < upper for ax in bars)
    assert isinstance(axes['ASC018:anf'].images[0].norm, LogNorm)
    for pair in ['A018_D040', 'A120_D142', 'A018_A120', 'D040_D142']:
        assert axes[pair+':lia'].xaxis_inverted() and axes[pair+':lia'].yaxis_inverted()
        assert not axes[pair+':anf'].xaxis_inverted() and not axes[pair+':anf'].yaxis_inverted()
        np.testing.assert_array_equal(axes[pair+':anf'].collections[0].get_array(), [1.])
    plt.close(fig)

    for subset, is_cross in [(groups[:4], False), (groups[4:], True)]:
        subset = [dict(g, tile='17MQV') for g in subset]
        fig = draw_wide('17MQV', grid, subset, align_tile=not is_cross, align_cross=is_cross)
        axes = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
        bars = [ax for ax in fig.axes if ':' not in ax.get_label()]
        assert len(axes) == 24 and len(bars) == (4 if is_cross else 6)
        assert fig.get_size_inches()[0] == 7.2047
        assert fig.get_size_inches()[1] < 5
        upper = axes[subset[1]['pair']+':abs_mean_diff'].get_position().y0
        lower = axes[subset[2]['pair']+':abs_mean_diff'].get_position().y1
        assert all(lower < ax.get_position().y0 < ax.get_position().y1 < upper for ax in bars)
        assert axes[subset[0]['pair']+':abs_mean_diff'].texts[0].get_text() == '(a)'
        assert axes[subset[-1]['pair']+':anf'].texts[0].get_text() == '(x)'
        for group in subset:
            np.testing.assert_array_equal(axes[group['pair']+':mean_abs_diff'].images[0].get_array(), values)
        plt.close(fig)

    for tile, subset, options in [
        ('17MQV', groups[:4], dict(align_tile=True)),
        ('17MQV', groups[4:], dict(align_cross=True)),
        ('17MPU', [groups[0], groups[2], groups[4]], {}),
    ]:
        subset = [dict(g, tile=tile) for g in subset]
        fig = draw_wide(tile, grid, subset, top_legends=True, **options)
        axes = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
        bars = [ax for ax in fig.axes if ':' not in ax.get_label()]
        top = axes[subset[0]['pair']+':abs_mean_diff'].get_position().y1
        assert len(axes) == len(subset)*6
        assert all(ax.get_position().y0 > top for ax in bars)
        assert all(ax.xaxis.get_ticks_position() == 'top' for ax in bars)
        for i, group in enumerate(subset):
            ax = axes[group['pair']+':abs_mean_diff']
            assert len(ax.get_xticks()) == int(i == len(subset)-1)
            if i == len(subset)-1:
                assert ax.xaxis.majorTicks[0].label1.get_visible()
                assert not ax.xaxis.majorTicks[0].label2.get_visible()
            np.testing.assert_array_equal(ax.images[0].get_array(), values)
        title = next(t for t in fig.texts if t.get_text() == 'LOYO gain (dB)')
        assert top < title.get_position()[1] < min(ax.get_position().y0 for ax in bars)
        plt.close(fig)

    for subset, cross in [(groups[:4], False), (groups[4:], True)]:
        subset = [dict(g, tile='17MQV') for g in subset]
        fig = draw_wide('17MQV', grid, subset, align_tile=not cross, align_cross=cross, bottom_legends=True)
        axes = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
        bars = [ax for ax in fig.axes if ':' not in ax.get_label()]
        first = axes[subset[0]['pair']+':abs_mean_diff'].get_position()
        last = axes[subset[-1]['pair']+':abs_mean_diff'].get_position()
        assert len(axes) == 24 and len(bars) == (4 if cross else 6)
        assert all(ax.get_position().y1 < last.y0 for ax in bars)
        assert all(ax.xaxis.get_ticks_position() == 'bottom' for ax in bars)
        title = next(t for t in fig.texts if t.get_text() == 'LOYO gain (dB)')
        assert 0 < (title.get_position()[1]-first.y1)*fig.get_size_inches()[1] < .03
        if cross:
            shared = max(bars, key=lambda ax: ax.get_position().width)
            assert shared.get_position().width > 2.7*first.width
            assert shared._colorbar.norm.vmin == 0 and shared._colorbar.norm.vmax == 6
        for g in subset:
            np.testing.assert_array_equal(axes[g['pair']+':mean_abs_diff'].images[0].get_array(), values)
        plt.close(fig)
