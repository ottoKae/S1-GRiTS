"""Q1 paired differences and held-out-year estimates from streaming moments."""
import numpy as np


YEARS = np.arange(2017, 2026)


def accumulate_pairs(values, valid, pairs, years=YEARS, temporal=True):
    """Consume one event-by-pixel block in correct dB, without a pair matrix.

    Returns total, annual and monthly dictionaries with n/S/U/Q moments.
    Monthly uses UTC midpoint months, with cross-year endpoint pairs excluded.
    """
    pixels = values.shape[1]
    monthly = empty_moments((len(years), 12, pixels)) if temporal else None
    total = empty_moments((pixels,))
    total.update(n_gt1=np.zeros(pixels, np.int32), n_gt5=np.zeros(pixels, np.int32))
    year_index = {int(year): i for i, year in enumerate(years)}
    for pair in pairs.itertuples():
        delta = (values[pair.left_index].astype(np.float64) - values[pair.right_index]
                 if pair.pair_type == "ASC_DESC"
                 else values[pair.right_index].astype(np.float64) - values[pair.left_index])
        keep = valid[pair.left_index] & valid[pair.right_index] & np.isfinite(delta)
        clean = np.where(keep, delta, 0.)
        absolute = np.abs(clean)
        squared = clean * clean
        total["n"] += keep
        total["S"] += clean
        total["U"] += absolute
        total["Q"] += squared
        total["n_gt1"] += keep & (absolute > 1.)
        total["n_gt5"] += keep & (absolute > 5.)
        if temporal and pair.same_year:
            index = (year_index[int(pair.year)], int(pair.month) - 1)
            monthly["n"][index] += keep
            monthly["S"][index] += clean
            monthly["U"][index] += absolute
            monthly["Q"][index] += squared
    annual = {key: value.sum(axis=1, dtype=value.dtype) for key, value in monthly.items()} if temporal else None
    return {"total": total, "annual": annual, "monthly": monthly}


def empty_moments(shape):
    return {"n": np.zeros(shape, np.int32),
            **{key: np.zeros(shape, np.float64) for key in ("S", "U", "Q")}}


def metrics_from_moments(moments, min_pairs=2):
    n, S, U, Q = (moments[key] for key in ("n", "S", "U", "Q"))
    denominator = np.where(n >= min_pairs, n, np.nan)
    mean = S / denominator
    result = {"n_pairs": n, "mean_diff": mean, "abs_mean_diff": np.abs(mean),
              "mean_abs_diff": U / denominator, "RMSD": np.sqrt(Q / denominator),
              "SD_delta": np.sqrt(np.maximum(0., Q - S * mean) /
                                  np.where((n >= min_pairs) & (n >= 2), n - 1, np.nan))}
    for threshold in (1, 5):
        if f"n_gt{threshold}" in moments:
            result[f"pair_gt{threshold}"] = moments[f"n_gt{threshold}"] / denominator
    return result


def loyo_from_annual(annual, eligible, equal_years=False):
    """One constant trained outside each eligible year; all valid folds retained."""
    n, S, Q = (annual[key] for key in ("n", "S", "Q"))
    count = eligible.sum(axis=0)
    included_n, included_S = np.where(eligible, n, 0), np.where(eligible, S, 0.)
    train_n = included_n.sum(axis=0) - included_n
    train_S = included_S.sum(axis=0) - included_S
    annual_mean = S / np.where(n > 0, n, np.nan)
    if equal_years:
        means = np.where(eligible, annual_mean, 0.)
        train_bias = (means.sum(axis=0) - means) / np.where(count >= 2, count - 1, np.nan)
    else:
        train_bias = train_S / np.where(train_n > 0, train_n, np.nan)
    folds = eligible & (count >= 3)[None, :]
    train_bias = np.where(folds, train_bias, np.nan)
    mean_square = Q / np.where(n > 0, n, np.nan)
    raw = np.where(folds, np.sqrt(mean_square), np.nan)
    residual = np.where(folds, np.sqrt(np.maximum(
        0., mean_square - 2. * train_bias * annual_mean + train_bias ** 2)), np.nan)
    gain = raw - residual
    n_folds = folds.sum(axis=0)
    return {"eligible": folds, "train_bias": train_bias,
            "train_n_pairs": np.where(folds, train_n, 0),
            "train_n_years": np.where(folds, count[None, :] - 1, 0),
            "test_n_pairs": np.where(folds, n, 0), "R0": raw, "R1": residual,
            "G": gain, "n_folds": n_folds,
            "mean_gain": np.nansum(gain, axis=0) / np.where(n_folds > 0, n_folds, np.nan),
            "positive_fraction": (gain > 0).sum(axis=0) / np.where(n_folds > 0, n_folds, np.nan)}


def temporal_summary(annual, monthly):
    """Flat arrays: annual_*, loyo_*, strong_*, equal_year_*, and season_*.

    Leading annual axis follows YEARS. season_test_n_pairs refers to actual
    pairs, while season_effective_months is the equal-month estimator support.
    """
    n = annual["n"]
    qualified = n >= 2
    n_years = qualified.sum(axis=0)
    mean = annual["S"] / np.where(qualified, n, np.nan)
    quarter_counts = monthly["n"].reshape(len(n), 4, 3, n.shape[1]).sum(axis=2)
    n_quarters = (quarter_counts > 0).sum(axis=1)
    strong = (n >= 6) & (n_quarters >= 3)
    result = {"annual_n_pairs": n, "annual_mean_diff": mean,
              "annual_n_months": (monthly["n"] > 0).sum(axis=1),
              "annual_n_quarters": n_quarters, "annual_quarter_n_pairs": quarter_counts,
              "annual_qualified": qualified, "annual_strong_qualified": strong,
              "n_years": n_years, "nine_year_common": qualified.all(axis=0),
              "annual_positive_years": ((mean > 0) & qualified).sum(axis=0),
              "annual_negative_years": ((mean < 0) & qualified).sum(axis=0),
              "annual_zero_years": ((mean == 0) & qualified).sum(axis=0),
              "annual_above_half_db_years": ((mean > .5) & qualified).sum(axis=0),
              "annual_below_minus_half_db_years": ((mean < -.5) & qualified).sum(axis=0),
              "annual_within_half_db_years": ((np.abs(mean) <= .5) & qualified).sum(axis=0)}
    selected_n = np.where(qualified, n, 0).sum(axis=0)
    selected_S = np.where(qualified, annual["S"], 0.).sum(axis=0)
    result["annual_pair_weighted_mean"] = np.where(n_years >= 3, selected_S / np.where(selected_n > 0, selected_n, np.nan), np.nan)
    result["annual_equal_year_mean"] = np.where(n_years >= 3, np.nansum(mean, axis=0) / np.where(n_years > 0, n_years, np.nan), np.nan)
    for prefix, selection, equal in (("loyo", qualified, False),
                                      ("equal_year", qualified, True), ("strong", strong, False)):
        result.update({f"{prefix}_{key}": value for key, value in
                       loyo_from_annual(annual, selection, equal).items()})
    # Month membership uses only timestamps and frozen input validity, not delta.
    common_months = ((monthly["n"] > 0) | ~qualified[:, None, :]).all(axis=0)
    common_months &= (n_years >= 3)[None, :]
    n_common = common_months.sum(axis=0)
    common_quarters = common_months.reshape(4, 3, n.shape[1]).any(axis=1).sum(axis=0)
    month_denominator = np.where(monthly["n"] > 0, monthly["n"], np.nan)
    month_mean = monthly["S"] / month_denominator
    month_square = monthly["Q"] / month_denominator
    seasonal = {"n": np.broadcast_to(n_common, n.shape),
                "S": np.where(common_months[None, :], month_mean, 0.).sum(axis=1),
                "Q": np.where(common_months[None, :], month_square, 0.).sum(axis=1)}
    seasonal_qualified = qualified & (n_common > 0)[None, :]
    season = loyo_from_annual(seasonal, seasonal_qualified, equal_years=True)
    actual_pairs = np.where(common_months[None, :], monthly["n"], 0).sum(axis=1)
    selected_pairs = np.where(seasonal_qualified, actual_pairs, 0)
    season["train_n_pairs"] = np.where(season["eligible"], selected_pairs.sum(axis=0) - selected_pairs, 0)
    season["test_n_pairs"] = np.where(season["eligible"], actual_pairs, 0)
    result.update({f"season_{key}": value for key, value in season.items()})
    result.update(season_common_months=common_months, season_effective_months=n_common,
                  season_n_quarters=common_quarters,
                  season_broad_support=(n_common >= 3) & (common_quarters >= 2),
                  season_annual_mean=seasonal["S"] / np.where(seasonal_qualified, seasonal["n"], np.nan))
    return result
