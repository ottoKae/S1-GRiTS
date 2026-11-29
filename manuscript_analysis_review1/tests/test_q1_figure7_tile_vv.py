import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from q1_figure7_tile_vv import (
    MPU_COLUMNS, ROWS, draw_transposed, draw_wide, extract_sigma, geographic_midpoints, joint_image, map_panel, mark_location, static_geometry,
)


def test_geographic_tick_midpoints():
    grid = dict(shape=[2, 2], transform=[30., 0, 499970., 0, -30., 10000000.], crs='EPSG:32717')
    extent, x, y, lon, lat = geographic_midpoints(grid)
    assert extent == (499970., 500030., 9999940., 10000000.)
    assert (x, y) == (500000., 9999970.)
    assert abs(lon+81) < 1e-9 and -.001 < lat < 0
    mpu = dict(shape=[3661, 3661], transform=[30., 0, 600000., 0, -30., 9900060.], crs='EPSG:32717')
    top = geographic_midpoints(mpu)
    bottom = geographic_midpoints(mpu, longitude_bottom=True)
    assert top[:3] == bottom[:3] and top[4] == bottom[4]
    assert bottom[3] > top[3]


def test_joint_image_preserves_bin_mean_and_axis_order():
    table = pd.DataFrame(dict(x_bin=[0, 2, 120], y_bin=[1, 3, 0],
                              mean_abs_diff=[1.25, 2.75, 99.]))
    image = joint_image(table, .05, 6.)
    assert image.shape == (120, 120)
    assert image[1, 0] == 1.25 and image[3, 2] == 2.75
    assert np.isfinite(image).sum() == 2 and np.isnan(image[0, 1])


def test_map_grid_follows_longitude_and_latitude_without_changing_values():
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    from pyproj import Transformer
    grid = dict(shape=[3661, 3661], transform=[30., 0, 600000., 0, -30., 9900060.], crs='EPSG:32717')
    values = np.array([[1., 2.], [3., 4.]])
    fig, ax = plt.subplots()
    map_panel(ax, values, grid, 'viridis', Normalize(0, 6), True, True, True)
    np.testing.assert_array_equal(ax.images[0].get_array(), values)
    assert len(ax.collections) == 2
    transform = Transformer.from_crs(grid['crs'], 'EPSG:4326', always_xy=True)
    for dimension, contours in enumerate(ax.collections):
        for level, segments in zip(contours.levels, contours.allsegs):
            for vertices in segments:
                coordinates = transform.transform(vertices[:, 0], vertices[:, 1])[dimension]
                np.testing.assert_allclose(coordinates, level, atol=1e-5, rtol=0)
    plt.close(fig)


def test_sigma_reads_edge_blocks_and_preserves_support(tmp_path):
    from q1_statistics import metrics_from_moments
    source = dict(q1=tmp_path, split=False, grid=dict(shape=[2, 513]), blocks={})
    hashes, expected = {}, []
    stem = 'Sentinel-1A_ASC_ASC_nonshared_phase0_vv.npz'
    for bx, width in [(0, 512), (1, 1)]:
        folder = tmp_path/f'y0_x{bx}'
        folder.mkdir()
        n = np.full(2*width, 3)
        n[-1] = 1
        metrics = metrics_from_moments(dict(n=n, S=n*2., U=n*2., Q=n*6.))
        np.savez(folder/stem, **metrics)
        source['blocks'][(0, bx)] = dict(shape=[2, width], files={stem: 'frozen-hash'})
        hashes[f'y0_x{bx}/{stem}'] = 'frozen-hash'
        expected.append(metrics['SD_delta'].reshape(2, width))
    summary = dict(npz_sha256_from_frozen_receipts=hashes, eligible_pixels=1024)
    result = extract_sigma(source, 'ASC_ASC', 'nonshared_phase0', 'ASC018', summary, tmp_path)
    np.testing.assert_allclose(np.load(tmp_path/'SD_delta.npy'), np.column_stack(expected), rtol=1e-7)
    assert np.isclose(result['SD_delta_mean'], np.sqrt(3))


def test_wide_layout_moves_panels_without_transposing_values(tmp_path):
    import matplotlib.pyplot as plt
    values = np.array([[1., 2.], [3., np.nan]])
    path = tmp_path/'map.npy'
    np.save(path, values)
    table = pd.DataFrame(dict(x_bin=[1, 20], y_bin=[2, 40], mean_abs_diff=[3., 4.]))
    groups = [dict(pair=pair, family='nonshared_phase0' if i < 2 else 'cross',
                   maps={m: path for m, *_ in ROWS[:4]},
                   bins={} if i < 2 else {'lia': table, 'anf': table},
                   static={'lia': values, 'anf': values} if i < 2 else {})
              for i, pair in enumerate(['ASC018', 'DESC040', 'A018_D040'])]
    grid = dict(shape=[2, 2], transform=[30., 0, 600000., 0, -30., 9900060.], crs='EPSG:32717')
    fig = draw_wide('17MPU', grid, groups)
    axes = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
    assert len(axes) == 18 and len(fig.axes) == 24
    for col, (metric, *_rest) in enumerate(ROWS[:4]):
        for row, group in enumerate(groups):
            ax = axes[f"{group['pair']}:{metric}"]
            np.testing.assert_allclose(ax.images[0].get_array().filled(np.nan), values)
            assert len(ax.get_xticks()) == (1 if row == 0 else 0)
            if row == 0:
                assert ax.xaxis.majorTicks[0].label2.get_visible()
                assert not ax.xaxis.majorTicks[0].label1.get_visible()
            assert len(ax.get_yticks()) == (1 if col == 0 else 0)
            if col == 0:
                assert ax.get_yticklabels()[0].get_rotation() == 90
    assert axes['ASC018:abs_mean_diff'].get_position().y0 > axes['DESC040:abs_mean_diff'].get_position().y0
    assert axes['A018_D040:lia'].images[0].get_array()[2, 1] == 3.
    for metric, side in [('lia', 'right'), ('anf', 'right')]:
        assert axes[f'A018_D040:{metric}'].yaxis.get_label_position() == side
        assert axes[f'A018_D040:{metric}'].yaxis.get_ticks_position() == side
    for pair in ['ASC018', 'DESC040']:
        assert axes[pair+':anf'].get_yticklabels()[0].get_rotation() == 90
    texts = {text.get_text(): text for text in fig.texts}
    assert not any('Sentinel-1A' in value for value in texts)
    assert texts['ASC 18'].get_rotation() == texts['DESC 40'].get_rotation() == 90
    assert texts['ASC 18 / DESC 40'].get_rotation() == 90
    assert 'Within-track\nsame-direction' in texts
    assert 'Cross-track\nopposite-direction' in texts
    bars = [ax for ax in fig.axes if ':' not in ax.get_label()]
    top_bars = [ax for ax in bars if ax.get_position().y0 > axes['ASC018:abs_mean_diff'].get_position().y1]
    assert not top_bars
    middle_bars = [ax for ax in bars if ax.get_position().y0 > axes['A018_D040:lia'].get_position().y1]
    assert len(middle_bars) == 6
    for ax in middle_bars:
        assert axes['A018_D040:lia'].get_position().y1 < ax.get_position().y0 < ax.get_position().y1 < axes['DESC040:lia'].get_position().y0
        assert ax.xaxis.get_ticks_position() == 'bottom'
    assert all(ax.get_xlabel() == '' for ax in bars)
    ordered = sorted((ax for label, ax in axes.items() if label.startswith('ASC018:')),
                     key=lambda ax: ax.get_position().x0)
    assert [ax.get_label().split(':')[1] for ax in ordered] == [r[0] for r in MPU_COLUMNS]
    bottom_bars = [ax for ax in bars if ax not in middle_bars]
    assert not bottom_bars
    shared_bar = next(ax for ax in bars if ax._colorbar.cmap.name == axes['A018_D040:mean_abs_diff'].images[0].cmap.name)
    for metric in ['lia', 'anf']:
        joint = axes['A018_D040:'+metric]
        image = joint.images[0] if joint.images else joint.collections[0]
        assert image.cmap.name == shared_bar._colorbar.cmap.name
        assert (image.norm.vmin, image.norm.vmax) == (0, 6)
    gain_bar = next(ax for ax in middle_bars if ax._colorbar.cmap.name == axes['ASC018:loyo_mean_gain'].images[0].cmap.name)
    assert gain_bar._colorbar.extend == 'both'
    for title in [r'$|\mu_\Delta|$ (dB)', r'$A_\Delta$ (dB)', r'$\sigma_\Delta$ (dB)',
                  'LOYO gain (dB)', 'LIA (°)', 'ANF (log scale)']:
        assert middle_bars[0].get_position().y1 < texts[title].get_position()[1] < axes['DESC040:abs_mean_diff'].get_position().y0
    for row, group in enumerate(groups):
        for col, (metric, *_) in enumerate(MPU_COLUMNS):
            label = axes[group['pair']+':'+metric].texts[0]
            assert label.get_text() == '('+chr(ord('a')+row*6+col)+')'
            assert label.get_position() == (.035, .035)
            assert label.get_fontsize() == 8 and label.get_path_effects()
    expected_lon = geographic_midpoints(grid, longitude_bottom=False)[3]
    assert axes['ASC018:lia'].get_xticklabels()[0].get_text() == f'{abs(expected_lon):.2f}°W'
    gap = axes['ASC018:SD_delta'].get_position().x0-axes['ASC018:abs_mean_diff'].get_position().x1
    assert np.isclose(gap, axes['ASC018:lia'].get_position().x0-axes['ASC018:mean_abs_diff'].get_position().x1)
    assert np.isclose(axes['ASC018:anf'].get_position().x0-axes['ASC018:lia'].get_position().x1, gap)
    assert axes['ASC018:mean_abs_diff'].get_position().x0-axes['ASC018:loyo_mean_gain'].get_position().x1 > gap
    fig.canvas.draw()
    q, r = axes['A018_D040:lia'], axes['A018_D040:anf']
    for ax in [q, r]:
        assert ax.yaxis_inverted() == (ax is q)
        assert ax.xaxis_inverted() == (ax is q)
        np.testing.assert_allclose(ax.get_xlim(), ax.get_ylim())
        bounds = ax.get_window_extent()
        assert not any(line.get_visible() for line in ax.get_xgridlines()+ax.get_ygridlines())
        assert len(ax.lines) == len(ax.get_xticks())+len(ax.get_yticks())
        assert max(line.get_zorder() for line in ax.lines) < min(ax.xaxis.get_zorder(), ax.yaxis.get_zorder())
        labels = ax.get_xticklabels()+ax.get_yticklabels()
        assert all(tick.tick2line.get_visible() and not tick.tick1line.get_visible()
                   for tick in ax.xaxis.get_major_ticks())
        endpoint = '0' if ax is q else '100'
        assert sum(label.get_text() == endpoint for label in labels) == 1
        assert len(ax.get_xticklabels()) == len(ax.get_xticks())-1
        assert all(label.get_rotation() == (0 if label.get_text() == endpoint else 90)
                   for label in ax.get_yticklabels())
        np.testing.assert_allclose(ax.get_facecolor(), [238/255, 238/255, 238/255, 1])
        assert ax.xaxis.get_major_ticks()[0].tick2line.get_markersize() == 1
        shared = next(label for label in ax.get_yticklabels() if label.get_text() == endpoint).get_window_extent()
        np.testing.assert_allclose([(shared.x0+shared.x1)/2, (shared.y0+shared.y1)/2],
                                   ax.transData.transform((float(endpoint), float(endpoint))), atol=.01)
        if ax is r:
            # Account for the 1 pt tick, 0.5 pt white outline and a visible gap.
            clearance = 2.25*fig.dpi/72
            assert bounds.x1-shared.x1 >= clearance
            assert bounds.y1-shared.y1 >= clearance
            assert ax.yaxis.get_major_ticks()[-1].tick2line.get_visible()
        for label in labels:
            box = label.get_window_extent()
            assert bounds.x0 <= box.x0 < box.x1 <= bounds.x1
            assert bounds.y0 <= box.y0 < box.y1 <= bounds.y1
            assert not box.overlaps(ax.texts[0].get_window_extent())
        for x_label in ax.get_xticklabels():
            for y_label in ax.get_yticklabels():
                assert not x_label.get_window_extent().overlaps(y_label.get_window_extent())
    assert fig.get_size_inches()[1] < 4.3
    np.testing.assert_array_equal(shared_bar.get_xticks(), [0, 3, 6])
    plt.close(fig)

    dem = np.ma.array([[100., 200.], [300., 400.]], mask=[[False, False], [False, True]])
    for group in groups:
        group['dem'] = dem
    with plt.rc_context({'xtick.labelsize': 6, 'ytick.labelsize': 6}):
        fig = draw_wide('17MPU', grid, groups, dem_first=True)
    panels = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
    assert len(panels) == 21 and len(fig.axes) == 28
    expected = ['dem', 'abs_mean_diff', 'SD_delta', 'loyo_mean_gain', 'mean_abs_diff', 'lia', 'anf']
    for row, group in enumerate(groups):
        ordered = sorted((ax for key, ax in panels.items() if key.startswith(group['pair']+':')), key=lambda ax: ax.get_position().x0)
        assert [ax.get_label().split(':')[1] for ax in ordered] == expected
        np.testing.assert_array_equal(ordered[0].images[0].get_array().mask, dem.mask)
        np.testing.assert_array_equal(ordered[0].images[0].get_array().compressed(), dem.compressed())
        assert ordered[0].images[0].cmap.name == 'gist_earth_r_05_100'
        assert ordered[0].images[0].norm.vmax == 6000
        if row < 2:
            assert not ordered[-1].get_yticks().size
        assert ordered[-1].texts[0].get_text() == '('+chr(ord('a')+row*7+6)+')'
    assert all('\n' not in text.get_text() for text in fig.texts)
    assert fig.get_size_inches()[0] < 7.7
    fig.canvas.draw()
    for group, label in zip(groups, ['ASC 18', 'DESC 40', 'ASC 18 / DESC 40']):
        track_label = next(t for t in fig.texts if t.get_text() == label)
        latitude = panels[group['pair']+':dem'].get_yticklabels()[0]
        assert not track_label.get_window_extent().overlaps(latitude.get_window_extent())
    for text in fig.texts:
        if text.get_text().startswith(('Within-track', 'Cross-track')):
            box = text.get_window_extent()
            assert 0 <= box.y0 < box.y1 <= fig.bbox.height
    plt.close(fig)


def test_mqv_dem_layout_keeps_masks_full_headings_and_bottom_shared_scale(tmp_path):
    import matplotlib.pyplot as plt
    values = np.array([[1., 2.], [3., np.nan]])
    path = tmp_path/'map.npy'
    np.save(path, values)
    dem = np.ma.array([[100., 200.], [300., 400.]], mask=~np.isfinite(values))
    grid = dict(shape=[2, 2], transform=[30., 0, 699960., 0, -30., 10000020.], crs='EPSG:32717')
    table = pd.DataFrame(dict(x_bin=[1], y_bin=[2], mean_abs_diff=[3.]))
    for within in [True, False]:
        pairs = ['ASC018', 'ASC120', 'DESC040', 'DESC142'] if within else ['A018_D040', 'A120_D142', 'A018_A120', 'D040_D142']
        groups = [dict(tile='17MQV', pair=pair, family='nonshared_phase0' if within else ('cross' if i < 2 else 'aux_4_6d'),
                       maps={m: path for m, *_ in ROWS[:4]}, dem=dem,
                       static=dict(lia=values, anf=values, dem=dem) if within else {},
                       bins={} if within else dict(lia=table, anf=table)) for i, pair in enumerate(pairs)]
        fig = draw_wide('17MQV', grid, groups, align_cross=not within, align_tile=within,
                        bottom_legends=True, dem_first=True,
                        highlights=[dict(x=699975., y=10000005., radius_m=10.),
                                    dict(x=700005., y=10000005., radius_m=10.)])
        panels = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
        bars = [ax for ax in fig.axes if hasattr(ax, '_colorbar')]
        assert len(panels) == 28 and len(bars) == (7 if within else 5)
        for label, ax in panels.items():
            assert len(ax.patches) == (0 if not within and label.endswith((':lia', ':anf')) else 2)
        assert len(fig.highlight_support) == (56 if within else 40)
        assert fig.get_size_inches()[0] < 7.7
        texts = [t.get_text() for t in fig.texts]
        assert all('\n' not in t for t in texts)
        assert ('Within-track, same-direction' if within else 'Cross-track, opposite-direction') in texts
        for i, pair in enumerate(pairs):
            ax = panels[pair+':dem']
            np.testing.assert_array_equal(ax.images[0].get_array().mask, dem.mask)
            np.testing.assert_array_equal(ax.images[0].get_array().compressed(), dem.compressed())
            assert len(ax.get_xticks()) == int(i == 3)
            if within:
                assert not panels[pair+':anf'].get_yticks().size
        assert panels[pairs[-1]+':anf'].texts[0].get_text() == '(ab)'
        assert all(ax.get_position().y1 < panels[pairs[-1]+':dem'].get_position().y0 for ax in bars)
        dem_bar = next(ax for ax in bars if ax._colorbar.norm.vmax == 6000)
        assert dem_bar.get_position().x1 < panels[pairs[0]+':abs_mean_diff'].get_position().x0
        if not within:
            shared = next(ax for ax in bars if ax._colorbar.cmap.name == 'RdYlBu_r')
            assert shared.get_position().x0 > panels[pairs[0]+':dem'].get_position().x1
            assert shared.get_position().x1 > panels[pairs[0]+':anf'].get_position().x0
        plt.close(fig)


def test_location_circle_requires_valid_values_inside_its_footprint():
    import matplotlib.pyplot as plt
    grid = dict(shape=[5, 5], transform=[30., 0, 0., 0, -30., 150.])
    location = dict(x=75., y=75., radius_m=35.)
    values = np.full((5, 5), np.nan)
    values[0, 0] = 1.
    fig, ax = plt.subplots()
    assert mark_location(ax, values, grid, location) == 0
    assert not ax.patches
    values[2, 3] = 2.
    assert mark_location(ax, values, grid, location) == 1
    assert ax.patches[0].center == (75., 75.) and ax.patches[0].radius == 35.
    masked = np.ma.array(values, mask=np.isfinite(values))
    assert mark_location(ax, masked, grid, location) == 0
    assert len(ax.patches) == 1
    plt.close(fig)


def test_selected_mqv_mixed_layout_preserves_columns_values_and_middle_scales(tmp_path):
    import matplotlib.pyplot as plt
    values = np.array([[1., 2.], [3., np.nan]])
    path = tmp_path/'map.npy'
    np.save(path, values)
    grid = dict(shape=[2, 2], transform=[30., 0, 699960., 0, -30., 10000020.], crs='EPSG:32717')
    table = pd.DataFrame(dict(x_bin=[1], y_bin=[2], mean_abs_diff=[3.]))
    layouts = [(['ASC018', 'ASC120', 'DESC142', 'A018_A120', 'A120_D142'], 3),
               (['DESC040', 'D040_D142', 'A018_D040'], 1)]
    cell_widths = []
    for pairs, n_within in layouts:
        groups = [dict(tile='17MQV', pair=pair, family='nonshared_phase0' if i < n_within else 'aux_4_6d' if i == n_within else 'cross',
                       maps={m: path for m, *_ in ROWS[:4]}, dem=values,
                       static=dict(lia=values, anf=values) if i < n_within else {},
                       bins={} if i < n_within else dict(lia=table, anf=table)) for i, pair in enumerate(pairs)]
        fig = draw_wide('17MQV', grid, groups, align_tile=True, dem_first=True, compact_headings=True)
        width, height = fig.get_size_inches()
        fig.set_size_inches(180/25.4, height*(180/25.4)/width)
        panels = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
        bars = [ax for ax in fig.axes if hasattr(ax, '_colorbar')]
        assert len(panels) == len(pairs)*7 and len(bars) == 7
        for pair in pairs:
            for metric in ['dem', 'abs_mean_diff', 'SD_delta', 'loyo_mean_gain', 'mean_abs_diff']:
                np.testing.assert_allclose(panels[pair+':'+metric].images[0].get_array().filled(np.nan), values)
        first_cross = panels[pairs[n_within]+':dem']
        last_within = panels[pairs[n_within-1]+':dem']
        assert all(first_cross.get_position().y1 < ax.get_position().y0 < ax.get_position().y1 < last_within.get_position().y0 for ax in bars)
        cell_widths.append(first_cross.get_position().width*fig.get_size_inches()[0])
        for pair in pairs[n_within:]:
            gain = panels[pair+':loyo_mean_gain'].images[0]
            assert (gain.norm.vmin, gain.norm.vmax) == (-1., 2.)
        fig.canvas.draw()
        left_text = [t for t in fig.texts if t.get_rotation() == 90]
        bounds = [t.get_window_extent() for t in left_text]
        assert all(0 <= b.x0 < b.x1 <= fig.bbox.width and 0 <= b.y0 < b.y1 <= fig.bbox.height for b in bounds)
        for i, box in enumerate(bounds):
            assert not any(box.overlaps(other) for other in bounds[i+1:])
        plt.close(fig)
    assert np.isclose(*cell_widths)


def test_static_geometry_preserves_mask_and_extremes():
    track = dict(lia=np.array([[10., 20., 30., 40., 50.]]),
                 anf=np.array([[.05, 200., 0., np.nan, 2.]]),
                 valid=np.array([[True, True, True, True, False]]))
    maps, summary = static_geometry(track)
    assert summary == dict(geometry_pixels=2, anf_below_color_fraction=.5, anf_above_color_fraction=.5)
    np.testing.assert_array_equal(maps['anf'].compressed(), [.05, 200.])
    np.testing.assert_array_equal(maps['lia'].compressed(), [10., 20.])
    aligned, summary = static_geometry(track, np.array([[False, True, True, True, True]]))
    np.testing.assert_array_equal(aligned['lia'].compressed(), [20.])
    np.testing.assert_array_equal(aligned['anf'].compressed(), [200.])
    assert summary['geometry_pixels'] == 1


def test_mqv_split_keeps_all_panels_and_separates_geometry_units(tmp_path):
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    path = tmp_path/'map.npy'
    values = np.array([[1., 2.], [3., 4.]])
    np.save(path, values)
    grid = dict(shape=[2, 2], transform=[30., 0, 699960., 0, -30., 10000020.], crs='EPSG:32717')
    table = pd.DataFrame(dict(x_bin=[1, 20], y_bin=[2, 40], mean_abs_diff=[3., 4.]))
    for within in [True, False]:
        pairs = (['ASC018', 'ASC120', 'DESC040', 'DESC142'] if within else
                 ['A018_A120', 'D040_D142', 'A018_D040', 'A120_D142'])
        groups = [dict(pair=pair, family='nonshared_phase0' if within else ('aux_4_6d' if i < 2 else 'cross'),
                       maps={m: path for m, *_ in ROWS[:4]},
                       static={'lia': values, 'anf': values} if within else {},
                       bins={} if within else {'lia': table, 'anf': table})
                  for i, pair in enumerate(pairs)]
        fig = draw_wide('17MQV', grid, groups)
        axes = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
        assert len(axes) == 24 and len(fig.axes) == 30
        anf_ax = axes[f'{pairs[0]}:anf']
        image = anf_ax.images[0] if within else anf_ax.collections[0]
        assert isinstance(image.norm, LogNorm) == within
        assert image.norm.vmax == (100 if within else 6)
        if not within:
            assert anf_ax.get_xscale() == anf_ax.get_yscale() == 'log'
            np.testing.assert_allclose(anf_ax.get_xlim(), [.1, 100])
            np.testing.assert_allclose(anf_ax.get_ylim(), [.1, 100])
            np.testing.assert_array_equal(image.get_array(), [4.])
            np.testing.assert_allclose(image.get_paths()[0].vertices[:4],
                                       [[1, 2], [1.05, 2], [1.05, 2.05], [1, 2.05]])
        gain = axes[f'{pairs[0]}:loyo_mean_gain'].images[0]
        np.testing.assert_allclose(gain.norm([-1, 0, 1, 2]), [0, 1/3, 2/3, 1])
        np.testing.assert_allclose(gain.cmap(gain.norm(0)), plt.get_cmap('RdBu')(.5))
        fig.canvas.draw()
        gain_bar = next(ax for ax in fig.axes if getattr(ax, '_colorbar', None) is not None
                        and ax._colorbar.cmap.name == gain.cmap.name)
        tick_positions = gain_bar.transData.transform(np.column_stack([[-1, 0, 1, 2], np.zeros(4)]))[:, 0]
        np.testing.assert_allclose(np.diff(tick_positions), np.repeat(np.diff(tick_positions)[0], 3))
        assert len(axes[f'{pairs[0]}:anf'].get_yticks()) == (1 if within else 4)
        assert axes[f'{pairs[0]}:anf'].yaxis.get_ticks_position() == 'right'
        first = axes[f'{pairs[0]}:abs_mean_diff']
        second = axes[f'{pairs[1]}:abs_mean_diff']
        assert np.isclose(first.get_position().x0, second.get_position().x0)
        assert first.get_position().y0 > second.get_position().y0
        assert axes[f'{pairs[0]}:anf'].get_position().x0 > first.get_position().x0
        for row, pair in enumerate(pairs):
            ax = axes[f'{pair}:abs_mean_diff']
            np.testing.assert_array_equal(ax.images[0].get_array(), values)
            assert len(ax.get_xticks()) == (1 if row == 3 else 0)
            if row == 3:
                assert ax.xaxis.get_ticks_position() == 'bottom'
            assert ax.get_yticklabels()[0].get_rotation() == 270
        bars = [ax for ax in fig.axes if ':' not in ax.get_label()]
        top_bars = [ax for ax in bars if ax.get_position().y0 > first.get_position().y1]
        assert len(top_bars) == 0
        assert all(ax.xaxis.get_ticks_position() == 'bottom' for ax in bars)
        assert all(ax.xaxis.majorTicks[0]._tickdir == 'out' for ax in bars)
        last_bottom = axes[f'{pairs[-1]}:abs_mean_diff'].get_position().y0
        assert all(ax.get_position().y1 < last_bottom for ax in bars)
        assert not any('Sentinel-1A' in t.get_text() for t in fig.texts)
        if within:
            assert any(t.get_text() == 'Within-track, same-direction' for t in fig.texts)
            for pair in pairs:
                assert axes[f'{pair}:anf'].get_yticklabels()[0].get_text().endswith('°S')
        assert all('\n' not in t.get_text() for t in fig.texts if 'track,' in t.get_text())
        if not within:
            assert axes['A018_A120:anf'].yaxis.get_label_position() == 'right'
            for pair in pairs:
                for metric in ['lia', 'anf']:
                    assert axes[f'{pair}:{metric}'].get_xlabel() == ''
                    assert axes[f'{pair}:{metric}'].get_ylabel() == ''
            assert axes['A018_A120:lia'].images[0].get_array()[2, 1] == 3.
        plt.close(fig)
        mpu_grid = dict(grid, transform=[30., 0, 600000., 0, -30., 9900060.])
        combined = [dict(g, tile='17MPU', grid=mpu_grid) for g in groups[:2 if within else 1]]
        combined += [dict(g, tile='17MQV', grid=grid) for g in groups]
        fig = draw_wide('combined', None, combined)
        assert len([ax for ax in fig.axes if ':' in ax.get_label()]) == (36 if within else 30)
        panels = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
        mpu_last = panels[f"17MPU:{combined[(1 if within else 0)]['pair']}:abs_mean_diff"]
        mqv_last = panels[f'17MQV:{pairs[-1]}:abs_mean_diff']
        assert mpu_last.get_xticklabels()[0].get_text() != mqv_last.get_xticklabels()[0].get_text()
        for ax in fig.axes:
            if ':' not in ax.get_label():
                assert ax.xaxis.majorTicks[0].tick1line.get_markeredgewidth() == .45
        assert any(t.get_text() == '17MPU '+('ASC 18' if within else 'ASC 18 / ASC 120') for t in fig.texts)
        original_size = fig.get_size_inches().copy()
        original_cell = panels[f'17MQV:{pairs[0]}:lia'].get_position().width*original_size[0]
        plt.close(fig)
        if within:
            dem = np.ma.array([[100., 200.], [300., 400.]], mask=[[False, True], [False, False]])
            for g in combined:
                g['static'] = dict(g['static'], dem=dem)
            fig = draw_wide('combined', None, combined)
            panels = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
            assert len(panels) == 42
            for g in combined:
                prefix = g['tile']+':'+g['pair']+':'
                ax = panels[prefix+'dem']
                np.testing.assert_array_equal(ax.images[0].get_array().mask, dem.mask)
                np.testing.assert_array_equal(ax.images[0].get_array().compressed(), dem.compressed())
                assert panels[prefix+'loyo_mean_gain'].get_position().x1 < ax.get_position().x0
                assert ax.get_position().x1 < panels[prefix+'lia'].get_position().x0
                assert np.isclose(ax.get_position().width*fig.get_size_inches()[0], original_cell)
            assert np.isclose(fig.get_size_inches()[1], original_size[1])
            plt.close(fig)


def test_transposed_panels_preserve_values_axes_and_all_metrics(tmp_path):
    import matplotlib.pyplot as plt
    values = np.array([[1., 2.], [3., 4.]])
    path = tmp_path/'map.npy'
    np.save(path, values)
    grid = dict(shape=[2, 2], transform=[30., 0, 600000., 0, -30., 9900060.], crs='EPSG:32717')
    table = pd.DataFrame(dict(x_bin=[1, 20], y_bin=[2, 40], mean_abs_diff=[3., 4.]))
    for within in [True, False]:
        pairs = ['ASC018', 'DESC040'] if within else ['A018_D040', 'A120_D142']
        groups = [dict(tile='17MPU', grid=grid, pair=p, family='nonshared_phase0' if within else 'cross',
                       maps={m: path for m, *_ in ROWS[:4]},
                       static={m: values for m in ['lia', 'anf', 'dem']} if within else {},
                       bins={} if within else dict(lia=table, anf=table)) for p in pairs]
        fig = draw_transposed(groups)
        panels = {ax.get_label(): ax for ax in fig.axes if ':' in ax.get_label()}
        metrics = [r[0] for r in ROWS]
        if within:
            metrics.insert(4, 'dem')
        assert len(panels) == len(metrics)*2
        assert len(fig.axes) == len(panels)+len(metrics)
        for col, pair in enumerate(pairs):
            previous = None
            for metric in metrics:
                ax = panels[f'17MPU:{pair}:{metric}']
                if within or metric in [r[0] for r in ROWS[:4]]:
                    np.testing.assert_array_equal(ax.images[0].get_array(), values)
                    assert len(ax.get_xticks()) == int(metric == ('anf' if within else 'loyo_mean_gain'))
                    assert len(ax.get_yticks()) == int(col == 0)
                else:
                    if metric == 'lia':
                        assert ax.images[0].get_array()[2, 1] == 3.
                    else:
                        np.testing.assert_array_equal(ax.collections[0].get_array(), [4.])
                    assert ax.yaxis.get_label_position() == 'left'
                if previous is not None:
                    assert ax.get_position().y1 < previous.get_position().y0
                previous = ax
        assert panels[f'17MPU:{pairs[0]}:lia'].get_position().x1 < panels[f'17MPU:{pairs[1]}:lia'].get_position().x0
        assert all(t.get_rotation() == 0 for t in fig.texts if t.get_text().startswith('17MPU'))
        plt.close(fig)
