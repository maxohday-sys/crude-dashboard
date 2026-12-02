"""P3.3 spread momentum (group 3, A75, A79, A84) on SYNTHETIC tables (made-up prices).

Small windows (min_prior 3, rolling 4) stand in for 756 / 1,260.
"""
import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.futures import curve, returns, signals

from .test_curve import END, ICE, START, tables

KW = dict(min_prior=3, window=4, decimals=10)
H = [1, 3]


def syn(end=END, n=2):
    ct, daily = tables()
    d = daily[daily["date"] <= end]
    ranks = curve.rank_series(ct, d, ICE, START, end, 3)
    rolled = returns.rolled_series(ct, d, ranks, ICE, n, 3, START, end)
    return ranks, returns.spread_series(rolled, [(1, 2), (1, 3)])


def mom(end=END, n=2, **kw):
    ranks, sp = syn(end, n)
    return signals.spread_momentum(sp, ranks, H, n, **{**KW, **kw})


def row(df, d, pair, h):
    r = df[(df["date"] == d) & (df["pair"] == pair) & (df["horizon_days"] == h)]
    assert len(r) == 1, (d, pair, h)
    return r.iloc[0]


def test_columns_order_and_shape():
    ranks, sp = syn()
    m = signals.spread_momentum(sp, ranks, H, 2, **KW)
    assert list(m.columns) == signals.MOMENTUM_COLUMNS
    days = ranks["date"].nunique()
    assert len(m) == days * 2 * len(H)
    assert m.iloc[:4][["pair", "horizon_days"]].values.tolist() == [["M1-M2", 1], ["M1-M2", 3], ["M1-M3", 1], ["M1-M3", 3]]


def test_change_scaled_by_m1_at_window_start():
    ranks, sp = syn()
    m = signals.spread_momentum(sp, ranks, H, 2, **KW)
    days = sorted(ranks["date"].unique())
    t = date(2012, 1, 12)
    i = days.index(t)
    base = days[i - 3]
    c = sp[(sp["near_rank"] == 1) & (sp["far_rank"] == 3)].set_index("date")["chained_usd_bbl"]
    m1 = ranks[ranks["rank"] == 1].set_index("date")["px_last"]
    x = row(m, t, "M1-M3", 3)
    assert x["base_date"] == base
    assert x["chg_usd_bbl"] == pytest.approx(c[t] - c[base], abs=1e-12)
    assert x["px_m1_base"] == m1[base]
    assert x["chg_pct_m1"] == pytest.approx(100 * (c[t] - c[base]) / m1[base], abs=1e-12)


def test_change_across_a_roll_is_the_legs_own_changes():
    """No jump at a roll (N = 2: roll at the 6 Jan close): the 1-day change on 9 Jan is the
    new legs' own price changes from 6 Jan."""
    ranks, sp = syn()
    m = signals.spread_momentum(sp, ranks, H, 2, **KW)
    s = sp[(sp["near_rank"] == 1) & (sp["far_rank"] == 2)].set_index("date")
    assert row(m, date(2012, 1, 9), "M1-M2", 1)["chg_usd_bbl"] == pytest.approx(s.loc[date(2012, 1, 9), "chg_usd_bbl"],
                                                                               abs=1e-12)
    three = row(m, date(2012, 1, 10), "M1-M2", 3)["chg_usd_bbl"]
    assert three == pytest.approx(s.loc[date(2012, 1, 6):date(2012, 1, 10), "chg_usd_bbl"].iloc[1:].sum(), abs=1e-12)


def test_blank_for_first_h_days():
    m = mom()
    g = m[(m["pair"] == "M1-M2") & (m["horizon_days"] == 3)].reset_index(drop=True)
    assert g["chg_usd_bbl"].iloc[:3].isna().all() and g["base_date"].iloc[:3].isna().all()
    assert g["chg_usd_bbl"].iloc[3:].notna().all()


def test_stats_match_prior_stats_on_scaled_change():
    m = mom()
    g = m[(m["pair"] == "M1-M3") & (m["horizon_days"] == 1)].reset_index(drop=True)
    e = prior_stats(g["chg_pct_m1"], min_prior=3, decimals=10)
    r = prior_stats(g["chg_pct_m1"], window=4, decimals=10)
    pd.testing.assert_series_equal(g["percentile_expanding"], e["percentile"], check_names=False)
    pd.testing.assert_series_equal(g["zscore_rolling"], r["zscore"], check_names=False)
    assert (g["n_prior_expanding"].astype(int) == e["n_prior"].astype(int)).all()
    # the first value with an expanding percentile: h blanks, then 3 prior values
    assert g["percentile_expanding"].first_valid_index() == 1 + 3


def test_only_the_main_roll_rule():
    ranks, sp = syn()
    with pytest.raises(DataError, match="N = 5"):
        signals.spread_momentum(sp, ranks, H, 5, **KW)


def test_missing_m1_on_base_day_stops():
    ranks, sp = syn()
    ranks = ranks[~((ranks["date"] == date(2012, 1, 5)) & (ranks["rank"] == 1))]
    with pytest.raises(DataError, match="data missing: no M1 price on 2012-01-05"):
        signals.spread_momentum(sp, ranks, H, 2, **KW)


def test_days_must_match():
    ranks, sp = syn()
    sp = sp[~((sp["date"] == date(2012, 1, 5)) & (sp["near_rank"] == 1) & (sp["far_rank"] == 2))]
    with pytest.raises(DataError, match="days"):
        signals.spread_momentum(sp, ranks, H, 2, **KW)


def test_availability_is_the_spread_rows():
    ranks, sp = syn()
    m = signals.spread_momentum(sp, ranks, H, 2, **KW)
    s = sp.drop_duplicates("date").set_index("date")["price_available_from"]
    assert (m["price_available_from"] == m["date"].map(s)).all()


@pytest.mark.parametrize("cut", [date(2012, 1, 6), date(2012, 1, 9), date(2012, 1, 18)])
def test_truncate_and_recompute(cut):
    pd.testing.assert_frame_equal(mom(cut), mom()[mom()["date"] <= cut].reset_index(drop=True))
