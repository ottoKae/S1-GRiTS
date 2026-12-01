import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from q1_figure7_spatial_geometry import METRICS, joint_bins, open_source, prepare_group
from q1_geometry_association import run, sha
from q1_loyo_display import summarize_gain
from test_q1_geometry_association import make_inputs as make_geometry_inputs


def make_inputs(tmp_path, tile='17MPU'):
    q1, geometry = make_geometry_inputs(tmp_path, tile)
    receipt_path = q1/'y0_x0/complete.json'
    receipt = json.loads(receipt_path.read_text())
    for name in receipt['files']:
        path = q1/'y0_x0'/name
        with np.load(path) as saved:
            data = dict(saved)
        gain = np.array([-.5, .25, .75, np.nan, -.1, 1.5, np.nan, 0.])
        np.savez_compressed(path, **data, loyo_mean_gain=gain,
                            loyo_n_folds=np.where(np.isfinite(gain), 3, 0))
        receipt['files'][name] = sha(path)
    receipt_path.write_text(json.dumps(receipt))
    return q1, geometry


def test_maps_and_lia_match_existing_geometry_analysis(tmp_path):
    q1, geometry = make_inputs(tmp_path)
    source = open_source(q1, geometry)
    out = tmp_path/'new'; out.mkdir()
    result = prepare_group(source, 'ASC_DESC', 'cross', 'A018_D040', 'vv', out)
    image = np.load(result['folder']/'abs_mean_diff.npy')
    np.testing.assert_allclose(image, [[1, 3, 3, 5], [7, 8, np.nan, 0]])
    assert result['summary']['eligible_pixels'] == 7
    assert result['summary']['geometry_pixels'] == 5
    assert result['summary']['abs_mean_diff_mean'] == 27/7
    assert result['summary']['loyo_pixels'] == 6
    np.testing.assert_allclose(result['summary']['loyo_mean_gain_mean'], 1.9/6)
    gain_map = np.load(result['folder']/'loyo_mean_gain.npy')
    assert gain_map[0, 0] == -.5 and np.isnan(gain_map[0, 3]) and gain_map[1, 3] == 0
    run(q1, geometry, tmp_path/'reference', pilot=True, response='mean_abs_diff')
    old = pd.read_csv(tmp_path/'reference/lia_binned_summary.csv')
    old = old[old['count'] > 0].sort_values(['lia1_lower', 'lia2_lower'])
    new = result['bins']['lia'].sort_values(['x_bin', 'y_bin'])
    new = new.assign(x_bin=new.x_bin//5, y_bin=new.y_bin//5).groupby(['x_bin', 'y_bin'], as_index=False).sum()
    np.testing.assert_array_equal(new['count'], old['count'])
    np.testing.assert_array_equal(new.x_bin*5, old.lia1_lower)
    np.testing.assert_array_equal(new.y_bin*5, old.lia2_lower)
    np.testing.assert_allclose(new.mean_abs_diff_sum/new['count'], old.mean_A_delta)
    np.testing.assert_allclose(new.abs_mean_diff_sum/new['count'], old.mean_abs_mu)
    assert result['bins']['anf']['count'].sum() == 5


def test_joint_edges_and_sparse_anf_tail():
    values = {m: np.array([1., 3., 5., 7.]) for m in METRICS}
    table = joint_bins(np.array([0., 4.9, 5., 90.]), np.array([89.9, 90., 0., 90.]),
                       values, 5., last_bin=17)
    assert list(zip(table.x_bin, table.y_bin, table['count'])) == [(0, 17, 2), (1, 0, 1), (17, 17, 1)]
    assert table.abs_mean_diff_sum.tolist() == [4., 5., 7.]
    tail = joint_bins(np.array([.1, .2, .25, 10000.]), np.array([1., 1., 2., 3.]), values, .25)
    assert len(tail) == 3 and tail['count'].sum() == 4
    assert tail.x_bin.max() == 40000


def test_fine_bins_match_histogram_and_preserve_coarse_boundaries():
    x = np.array([0, .25, .5, .75, 1., 5., 89., 90., 42534048.], dtype=np.float32)
    y = np.ones_like(x)
    values = {m: np.arange(len(x), dtype=float) for m in METRICS}
    fine = joint_bins(x, y, values, .05)
    coarse = joint_bins(x, y, values, .25)
    grouped = fine.assign(x_bin=fine.x_bin//5, y_bin=fine.y_bin//5).groupby(['x_bin', 'y_bin'], as_index=False).sum()
    pd.testing.assert_frame_equal(grouped, coarse)
    assert fine.x_bin.iloc[-1] == 850680960
    lia = joint_bins(x[:-1], y[:-1], {m:v[:-1] for m,v in values.items()}, 1., last_bin=89)
    expected = np.histogram2d(x[:-1], y[:-1], bins=(np.arange(91), np.arange(91)))[0]
    actual = np.zeros_like(expected)
    actual[lia.x_bin, lia.y_bin] = lia['count']
    np.testing.assert_array_equal(actual, expected)


def test_boundary_block_stitches_below_first_block(tmp_path):
    q1, geometry = make_inputs(tmp_path)
    qc = json.loads((q1/'contract.json').read_text())
    qc['grid']['shape'] = [514, 3]
    qc['blocks'] = [[0, 0], [1, 0]]
    (q1/'contract.json').write_text(json.dumps(qc))
    qhash = sha(q1/'contract.json')
    (q1/'full_acceptance.json').write_text(json.dumps(dict(passed=True, contract_sha256=qhash)))
    gc = json.loads((geometry/'contract.json').read_text())
    gc['grid'] = qc['grid']
    for files in gc['tracks'].values():
        for kind, filename in files.items():
            np.save(geometry/filename, np.full((514, 3), True if kind == 'valid' else 1.,
                                              dtype=bool if kind == 'valid' else float))
            gc['files'][filename] = sha(geometry/filename)
    (geometry/'contract.json').write_text(json.dumps(gc))
    name = 'Sentinel-1A_ASC_DESC_cross_vv.npz'
    for by, height, value in [(0, 512, 1.), (1, 2, 4.)]:
        folder = q1/f'y{by}_x0'; folder.mkdir(exist_ok=True)
        np.savez_compressed(folder/name, n_pairs=np.full(height*3, 2),
                            **{m: np.full(height*3, value) for m in METRICS},
                            loyo_mean_gain=np.full(height*3, -.01), loyo_n_folds=np.full(height*3, 3))
        summary = dict(platform='Sentinel-1A', pair_type='ASC_DESC', family='cross',
                       role='vv', qualified_pixels=height*3)
        (folder/'complete.json').write_text(json.dumps(dict(passed=True, contract_sha256=qhash,
            shape=[height, 3], summaries=[summary], files={name: sha(folder/name)})))
    out = tmp_path/'new'; out.mkdir()
    result = prepare_group(open_source(q1, geometry), 'ASC_DESC', 'cross', 'A018_D040', 'vv', out)
    image = np.load(result['folder']/'mean_abs_diff.npy')
    assert image.shape == (514, 3)
    np.testing.assert_array_equal(image[511:514], [[1, 1, 1], [4, 4, 4], [4, 4, 4]])
    assert result['bins']['lia']['count'].sum() == 1542


@pytest.mark.parametrize('mode,groups,within,figures', [('--spatial-only', 11, 6, 2), ('--geometry-only', 5, 0, 4)])
def test_new_cli_all_groups_without_modifying_inputs(tmp_path, mode, groups, within, figures):
    sources = []
    for tile in ['17MPU', '17MQV']:
        root = tmp_path/tile; root.mkdir()
        q1, geometry = make_inputs(root, tile)
        pairs = pd.read_csv(q1/'pairs.csv')
        block = q1/'y0_x0'
        receipt = json.loads((block/'complete.json').read_text())
        tracks = json.loads((geometry/'contract.json').read_text())['tracks']
        template_name = next(iter(receipt['files']))
        for track in tracks:
            direction = 'ASC' if track.startswith('ASC') else 'DESC'
            tag = dict(platform='Sentinel-1A', pair_type=f'{direction}_{direction}',
                       family='nonshared_phase0', orbit_pair_id=track)
            pairs = pd.concat([pairs, pd.DataFrame([tag])], ignore_index=True)
            for role in ['vv', 'vh']:
                stem = '_'.join([tag['platform'], tag['pair_type'], tag['family']] +
                                ([track] if tile == '17MQV' else []) + [role])
                name = stem+'.npz'
                (block/name).write_bytes((block/template_name).read_bytes())
                receipt['files'][name] = sha(block/name)
                receipt['summaries'].append(dict(tag, role=role, qualified_pixels=7))
        pairs.to_csv(q1/'pairs.csv', index=False)
        (block/'complete.json').write_text(json.dumps(receipt))
        sources.append(dict(q1=str(q1), geometry=str(geometry)))
    specification = tmp_path/'sources.json'
    specification.write_text(json.dumps(sources))
    originals = {p: sha(p) for item in sources for root in item.values()
                 for p in Path(root).rglob('*') if p.is_file()}
    output = tmp_path/'synthetic_layout_only'
    script = Path(__file__).resolve().parents[1]/'src/q1_figure7_spatial_geometry.py'
    subprocess.run([sys.executable, str(script), '--sources', str(specification), '--out', str(output),
                    '--roles', 'vv', mode], check=True, capture_output=True, text=True)
    rows = pd.read_csv(output/'pixel_summary.csv')
    assert len(rows) == groups and rows.family.eq('nonshared_phase0').sum() == within
    assert len(list(output.glob('*.pdf'))) == figures
    assert len(list(output.glob('*.svg'))) == figures
    receipt = json.loads((output/'figure_receipt.json').read_text())
    assert receipt['lia_bin_edges'] == list(range(91)) and receipt['anf_bin_width'] == .05
    assert rows.loyo_pixels.eq(6).all() and rows.eligible_pixels.eq(7).all()
    assert all(sha(p) == value for p, value in originals.items())
    again = subprocess.run([sys.executable, str(script), '--sources', str(specification),
                            '--out', str(output), '--roles', 'vv'], capture_output=True)
    assert again.returncode != 0


def test_loyo_display_distinguishes_zero_from_missing():
    result = summarize_gain(np.array([[-.1, -.03, 0.], [.01, np.nan, .2]]))
    assert result['finite_pixels'] == 5 and result['nan_pixels'] == 1
    assert result['negative_fraction'] == .4 and result['zero_fraction'] == .2
    assert result['within_005_fraction'] == .6 and result['within_010_fraction'] == .8
    assert result['p50'] == 0
