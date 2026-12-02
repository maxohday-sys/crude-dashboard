"""Phase 3 long table: every measure x (level + 8 horizons) x 2 windows, per as-of date."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core import stats
from crude_dashboard.indicators.positioning import levels, percentiles

from .test_levels import make_futonly, tuesdays

N_SERIES = len(levels.CONTRACT_MEASURES + levels.PCT_MEASURES) * (1 + len(levels.HORIZONS)) * 2
COLUMNS = ["as_of_date", "available_from", "measure", "horizon", "window",
           "value", "n_prior", "percentile", "zscore", "known_issue"]


@pytest.fixture
def small_cfg(cfg):
    cfg["percentiles"]["min_prior"] = 5
    cfg["percentiles"]["rolling_window"] = 8
    return cfg


def random_futonly(start, n, seed=0):
    rng = np.random.default_rng(seed)
    rows = [{"m_money_long": int(rng.integers(100, 300)), "m_money_short": int(rng.integers(10, 90)),
             "swap_spread": int(rng.integers(100, 200)), "open_interest": int(rng.integers(900, 1100))}
            for _ in range(n)]
    return make_futonly(tuesdays(start, n), rows)


@pytest.fixture
def table(small_cfg):
    return levels.build_table(random_futonly(date(2011, 1, 4), 70), small_cfg)


def test_config_defaults(cfg):
    assert cfg["percentiles"]["min_prior"] == 156
    assert cfg["percentiles"]["rolling_window"] == 260
    assert cfg["percentiles"]["tie_decimals"] == 10


def test_shape_columns_and_types(table, small_cfg):
    long = percentiles.compute_percentiles(table, small_cfg)
    assert list(long.columns) == COLUMNS
    assert len(long) == len(table) * N_SERIES
    assert long["horizon"].dtype == "int64"
    assert long["n_prior"].dtype == "Int64"
    for c in ("value", "percentile", "zscore"):
        assert long[c].dtype == "float64", c
    assert set(long["window"]) == {"expanding", "rolling8"}
    assert set(long["horizon"]) == {0, *levels.HORIZONS}


def test_date_major_order(table, small_cfg):
    long = percentiles.compute_percentiles(table, small_cfg)
    first = long.iloc[:N_SERIES]
    assert (first["as_of_date"] == table["as_of_date"].iloc[0]).all()
    assert list(first["measure"].iloc[:2 * 9]) == ["open_interest"] * 18
    assert list(first["horizon"].iloc[:4]) == [0, 0, 1, 1]
    assert list(first["window"].iloc[:2]) == ["expanding", "rolling8"]


def series(long, measure, horizon, window):
    s = long[(long["measure"] == measure) & (long["horizon"] == horizon) & (long["window"] == window)]
    return s.reset_index(drop=True)


@pytest.mark.parametrize("measure,horizon", [("m_money_net", 0), ("m_money_net", 4),
                                             ("pct_oi_swap_spread", 52), ("open_interest", 1)])
def test_values_and_stats_match_table(table, small_cfg, measure, horizon):
    long = percentiles.compute_percentiles(table, small_cfg)
    col = measure if horizon == 0 else f"chg_{horizon}w_{measure}"
    src = table[col].astype("float64")
    for window, kw in (("expanding", {"min_prior": 5}), ("rolling8", {"window": 8})):
        s = series(long, measure, horizon, window)
        pd.testing.assert_series_equal(s["value"], src.reset_index(drop=True), check_names=False)
        ref = stats.prior_stats(table[col], **kw)
        pd.testing.assert_series_equal(s["percentile"], ref["percentile"], check_names=False)
        pd.testing.assert_series_equal(s["zscore"], ref["zscore"], check_names=False)
        pd.testing.assert_series_equal(s["n_prior"], ref["n_prior"], check_names=False)


def test_first_available_rows(table, small_cfg):
    long = percentiles.compute_percentiles(table, small_cfg)
    d = list(table["as_of_date"])
    for horizon, window, row in ((0, "expanding", 5), (0, "rolling8", 8),
                                 (52, "expanding", 57), (52, "rolling8", 60)):
        s = series(long, "m_money_net", horizon, window)
        assert s["percentile"].first_valid_index() == row, (horizon, window)
        assert s["as_of_date"].iloc[row] == d[row]


def test_dates_carried(table, small_cfg):
    long = percentiles.compute_percentiles(table, small_cfg)
    s = series(long, "m_money_net", 0, "expanding")
    assert list(s["as_of_date"]) == list(table["as_of_date"])
    assert list(s["available_from"]) == list(table["available_from"])


def test_no_look_ahead_prefix(table, small_cfg):
    full = percentiles.compute_percentiles(table, small_cfg, measures=["m_money_net", "swap_spread"])
    for cut in (6, 40, 70):
        part = percentiles.compute_percentiles(table.iloc[:cut], small_cfg, measures=["m_money_net", "swap_spread"])
        pd.testing.assert_frame_equal(part, full.iloc[:len(part)].reset_index(drop=True))


def test_measure_subset(table, small_cfg):
    long = percentiles.compute_percentiles(table, small_cfg, measures=["m_money_net"])
    assert set(long["measure"]) == {"m_money_net"}
    assert len(long) == len(table) * 9 * 2
    with pytest.raises(KeyError):
        percentiles.compute_percentiles(table, small_cfg, measures=["m_money_gross"])


def test_a15_label_scope_carried(small_cfg):
    t = levels.build_table(random_futonly(date(2020, 10, 6), 70), small_cfg)
    long = percentiles.compute_percentiles(t, small_cfg)
    on = long[long["as_of_date"] == date(2021, 1, 12)].set_index(["measure", "horizon", "window"])["known_issue"]
    assert "A15" in on[("swap_spread", 0, "expanding")]
    assert "A15" in on[("pct_oi_m_money_net", 13, "rolling8")]
    assert "A15" in on[("open_interest", 52, "expanding")]
    assert pd.isna(on[("m_money_net", 0, "expanding")])
    assert pd.isna(on[("swap_net", 1, "expanding")])
    before = long[long["as_of_date"] == date(2021, 1, 5)]["known_issue"]
    assert before.isna().all()
    # label scope ends 2022-01-04 even though the value stays in expanding histories (A27)
    labelled = long.loc[long["known_issue"].notna() & (long["measure"] == "swap_spread"), "as_of_date"]
    assert labelled.max() <= date(2022, 1, 4)
