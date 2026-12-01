from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from q2_annual_fast import annual_arrays
from q2_track_organization_metrics import annual_comparison


def test_constant_offsets_cancel_but_changed_seasonality_and_trend_do_not():
    year = np.repeat(np.arange(9), 12)
    month = np.tile(np.arange(12), 9)
    a = (year + month)[:, None].astype(float)
    b = a + 6
    same_shape = annual_comparison(a + 3, np.stack([a, b]))
    np.testing.assert_allclose(same_shape['delta_R'], 0, atol=1e-14)
    np.testing.assert_allclose(same_shape['delta_D'][:, 1:], 0)
    assert np.isnan(same_shape['delta_D'][:, 0]).all()
    changed = annual_comparison((2 * year + 2 * month)[:, None], np.stack([a, b]))
    np.testing.assert_allclose(changed['delta_R'], 8.8)
    np.testing.assert_allclose(changed['delta_D'][:, 1:], 1)


def test_common_support_includes_every_member_and_both_years():
    a = np.arange(108, dtype=float)[:, None]
    b = a.copy()
    c = a.copy()
    b[[0, 3, 6]] = np.nan
    c[[13, 16, 19]] = np.nan
    result = annual_comparison(a, np.stack([a, b, c]))
    np.testing.assert_array_equal(result['n_common'][:2, 0], [9, 9])
    assert result['eligible_R'][:2, 0].all()
    assert result['n_D_common'][1, 0] == 6
    assert not result['eligible_D'][1, 0]
    assert result['eligible_D'][2, 0]
    assert np.isnan(result['delta_D'][:, 1, 0]).all()
    np.testing.assert_array_equal(result['added_months'][:, :2, 0], [[0, 0], [3, 0], [0, 3]])


def test_nine_months_without_one_quarter_are_ineligible():
    full = np.arange(108, dtype=float)[:, None]
    member = full.copy()
    member[:3] = np.nan
    result = annual_comparison(full, member[None])
    assert result['n_common'][0, 0] == 9
    assert result['quarters_common'][0, 0] == 3
    assert not result['eligible_R'][0, 0]
    assert not result['eligible_D'][1, 0]
    assert result['native_eligible_R'][0, 0, 0]
    assert not result['native_eligible_R'][1, 0, 0]


def test_missing_support_is_nan_and_supported_identity_is_zero():
    mixed = np.ones((108, 2))
    members = np.ones((2, 108, 2))
    members[1, :, 1] = np.nan
    result = annual_comparison(mixed, members)
    assert result['eligible_R'][:, 0].all()
    assert not result['eligible_R'][:, 1].any()
    np.testing.assert_array_equal(result['delta_R'][:, :, 0], 0)
    assert np.isnan(result['delta_R'][:, :, 1]).all()
    np.testing.assert_array_equal(result['added_months'][1, :, 1], 12)


def test_matches_existing_two_series_kernel_on_family_common_months():
    rng = np.random.default_rng(20261127)
    mixed = rng.normal(-12, 3, (108, 17))
    members = rng.normal(-12, 3, (4, 108, 17))
    members[rng.random(members.shape) < .04] = np.nan
    mixed[rng.random(mixed.shape) < .02] = np.nan
    result = annual_comparison(mixed, members)
    common = np.isfinite(mixed) & np.isfinite(members).all(axis=0)
    for i, member in enumerate(members):
        reference = annual_arrays(np.where(common, mixed, np.nan),
                                  np.where(common, member, np.nan))
        for name in ['n_common', 'n_D_common', 'quarters_common', 'quarters_D_common', 'eligible_D']:
            np.testing.assert_array_equal(result[name], reference[name])
        np.testing.assert_array_equal(result['eligible_R'], reference['eligible_LR'])
        for name in ['R', 'D']:
            np.testing.assert_allclose(result[name][0], reference[name + '_G'], equal_nan=True)
            np.testing.assert_allclose(result[name][i + 1], reference[name + '_B'], equal_nan=True)
            np.testing.assert_allclose(result['delta_' + name][i], reference['delta_' + name], equal_nan=True)


def test_member_permutation_only_permutes_member_outputs():
    rng = np.random.default_rng(52)
    mixed = rng.normal(size=(108, 3))
    members = rng.normal(size=(3, 108, 3))
    members[2, :3, 0] = np.nan
    normal = annual_comparison(mixed, members)
    order = [2, 0, 1]
    permuted = annual_comparison(mixed, members[order])
    np.testing.assert_array_equal(normal['n_common'], permuted['n_common'])
    for name in ['delta_R', 'delta_D', 'added_months']:
        np.testing.assert_allclose(normal[name][order], permuted[name], equal_nan=True)
