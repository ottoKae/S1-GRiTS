import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from q1_statistics import accumulate_pairs, metrics_from_moments, temporal_summary


def test_direct_residuals_and_cross_year_exclusion():
    differences = np.array([1., 3., 2., 4., -2., 0., 100.])
    values = np.stack([differences, np.zeros(7)], axis=1).reshape(-1, 1)
    pairs = pd.DataFrame({"left_index": np.arange(0, 14, 2), "right_index": np.arange(1, 14, 2),
                          "pair_type": "ASC_DESC", "same_year": [True] * 6 + [False],
                          "year": [2017, 2017, 2018, 2018, 2019, 2019, -1], "month": [1, 4, 1, 4, 1, 4, 12]})
    moments = accumulate_pairs(values, np.ones_like(values, bool), pairs)
    temporal = temporal_summary(moments["annual"], moments["monthly"])
    assert moments["total"]["n"][0] == 7
    assert moments["annual"]["n"].sum() == 6
    for i in range(3):
        test = differences[2 * i:2 * i + 2]
        train = np.delete(differences[:6], [2 * i, 2 * i + 1])
        np.testing.assert_allclose(temporal["loyo_R1"][i, 0], np.sqrt(np.mean((test - train.mean()) ** 2)))
        np.testing.assert_allclose(temporal["loyo_R0"][i, 0], np.sqrt(np.mean(test ** 2)))
    assert temporal["loyo_n_folds"][0] == 3
    assert temporal["loyo_G"][2, 0] < 0
    assert temporal["season_effective_months"][0] == 2
    assert not temporal["season_broad_support"][0]
    assert temporal["strong_n_folds"][0] == 0
    no_time = accumulate_pairs(values, np.ones_like(values, bool), pairs, temporal=False)
    np.testing.assert_equal(no_time["total"]["S"], moments["total"]["S"])
    assert no_time["monthly"] is None


def test_metrics_do_not_confuse_mean_and_absolute_change():
    values = np.array([[-10.], [-6.], [-10.], [-6.], [-10.]])
    pairs = pd.DataFrame({"left_index": [0, 1, 2, 3], "right_index": [1, 2, 3, 4],
                          "pair_type": "ASC_ASC", "same_year": True, "year": 2017, "month": 1})
    result = metrics_from_moments(accumulate_pairs(values, np.ones_like(values, bool), pairs)["total"])
    np.testing.assert_allclose(result["mean_diff"], 0.)
    np.testing.assert_allclose(result["mean_abs_diff"], 4.)
    np.testing.assert_allclose(result["RMSD"], 4.)
    np.testing.assert_allclose(result["RMSD"] ** 2, result["mean_diff"] ** 2 + .75 * result["SD_delta"] ** 2)


def test_common_month_equal_weights_and_strong_support():
    differences, years, months = [], [], []
    for year, offset in zip([2017, 2018, 2019], [0., 1., 2.]):
        for month, repeated in [(1, 1), (4, 2), (7, 3)]:
            differences.extend([month + offset] * repeated)
            years.extend([year] * repeated)
            months.extend([month] * repeated)
    differences = np.asarray(differences)
    values = np.stack([differences, np.zeros(len(differences))], axis=1).reshape(-1, 1)
    pairs = pd.DataFrame({"left_index": np.arange(0, len(values), 2), "right_index": np.arange(1, len(values), 2),
                          "pair_type": "ASC_DESC", "same_year": True, "year": years, "month": months})
    moments = accumulate_pairs(values, np.ones_like(values, bool), pairs)
    result = temporal_summary(moments["annual"], moments["monthly"])
    assert result["strong_n_folds"][0] == 3
    assert result["season_broad_support"][0]
    np.testing.assert_allclose(result["season_train_bias"][0, 0], 5.5)
    np.testing.assert_allclose(result["season_R0"][0, 0], np.sqrt((1. + 16. + 49.) / 3.))
    np.testing.assert_allclose(result["season_R1"][0, 0], np.sqrt(((1 - 5.5) ** 2 + (4 - 5.5) ** 2 + (7 - 5.5) ** 2) / 3.))
    assert result["season_test_n_pairs"][0, 0] == 6
    assert result["season_train_n_pairs"][0, 0] == 12
