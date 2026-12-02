"""P3.5 price momentum (group 6, A79) on SYNTHETIC tables (made-up prices).

Small windows (min_prior 3, rolling 4) stand in for 756 / 1,260.
"""
import math
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.futures import curve, loader, returns, signals

from .test_curve import END, ICE, START, tables

KW = dict(min_prior=3, window=4, decimals=10)
H = [1, 3]


def syn_rolled(end=END, n=2):
    ct, daily = tables()
    d = daily[daily["date"] <= end]
    ranks = curve.rank_series(ct, d, ICE, START, end, 3)
    return returns.rolled_series(ct, d, ranks, ICE, n, 3, START, end), d


def pm(end=END, n=2, ranks=(1, 3), front_back=(1, 3), **kw):
    rolled, _ = syn_rolled(end, n)
    return signals.price_momentum(rolled, list(ranks), tuple(front_back), H, n, **{**KW, **kw})


def row(df, d, series, h):
    r = df[(df["date"] == d) & (df["series"] == series) & (df["horizon_days"] == h)]
    assert len(r) == 1, (d, series, h)
    return r.iloc[0]


def test_columns_order_and_shape():
    m = pm()
    assert list(m.columns) == signals.PRICE_MOMENTUM_COLUMNS
    days = syn_rolled()[0]["date"].nunique()
    assert len(m) == days * 3 * len(H)
    assert m.iloc[:6][["series", "horizon_days"]].values.tolist() == [
        ["M1", 1], ["M1", 3], ["M3", 1], ["M3", 3], ["M1-M3", 1], ["M1-M3", 3]]


def test_log_return_over_window_inside_the_rolled_contracts():
    """3-day rolled M1 return to 10 Jan crosses the 6 Jan roll (N = 2): COF12 from the
    5 Jan close to the 6 Jan close, then COG12 to 10 Jan."""
    rolled, daily = syn_rolled()
    m = signals.price_momentum(rolled, [1, 3], (1, 3), H, 2, **KW)
    px = {(t, d): p for t, d, p in zip(daily["ticker"], daily["date"], daily["px_last"])}
    x = row(m, date(2012, 1, 10), "M1", 3)
    assert x["base_date"] == date(2012, 1, 5)
    expect = (100 * math.log(px[("COF12", date(2012, 1, 6))] / px[("COF12", date(2012, 1, 5))])
              + 100 * math.log(px[("COG12", date(2012, 1, 10))] / px[("COG12", date(2012, 1, 6))]))
    assert x["ret_log_pct"] == pytest.approx(expect, abs=1e-9)


def test_front_vs_back_is_m1_minus_far():
    m = pm()
    for d in (date(2012, 1, 10), date(2012, 1, 20)):
        a, b, f = row(m, d, "M1", 3), row(m, d, "M3", 3), row(m, d, "M1-M3", 3)
        assert f["ret_log_pct"] == pytest.approx(a["ret_log_pct"] - b["ret_log_pct"], abs=1e-12)


def test_blank_for_first_h_days():
    m = pm()
    g = m[(m["series"] == "M1") & (m["horizon_days"] == 3)].reset_index(drop=True)
    assert g["ret_log_pct"].iloc[:3].isna().all() and g["base_date"].iloc[:3].isna().all()
    assert g["ret_log_pct"].iloc[3:].notna().all()


def test_stats_on_log_return():
    m = pm()
    g = m[(m["series"] == "M1-M3") & (m["horizon_days"] == 1)].reset_index(drop=True)
    e = prior_stats(g["ret_log_pct"], min_prior=3, decimals=10)
    r = prior_stats(g["ret_log_pct"], window=4, decimals=10)
    pd.testing.assert_series_equal(g["percentile_expanding"], e["percentile"], check_names=False)
    pd.testing.assert_series_equal(g["zscore_rolling"], r["zscore"], check_names=False)


def test_only_the_main_roll_rule():
    rolled, _ = syn_rolled()
    with pytest.raises(DataError, match="N = 5"):
        signals.price_momentum(rolled, [1, 3], (1, 3), H, 5, **KW)


def test_rank_not_rolled_stops():
    rolled, _ = syn_rolled()
    with pytest.raises(DataError, match="M4"):
        signals.price_momentum(rolled, [1, 4], (1, 3), H, 2, **KW)
    with pytest.raises(DataError, match="M4"):
        signals.price_momentum(rolled, [1, 3], (1, 4), H, 2, **KW)


def test_days_must_match():
    rolled, _ = syn_rolled()
    rolled = rolled[~((rolled["rank"] == 3) & (rolled["date"] == date(2012, 1, 5)))]
    with pytest.raises(DataError, match="days"):
        signals.price_momentum(rolled, [1, 3], (1, 3), H, 2, **KW)


def test_availability():
    rolled, _ = syn_rolled()
    m = signals.price_momentum(rolled, [1, 3], (1, 3), H, 2, **KW)
    s = rolled[rolled["rank"] == 1].set_index("date")["price_available_from"]
    assert (m["price_available_from"] == m["date"].map(s)).all()


@pytest.mark.parametrize("cut", [date(2012, 1, 6), date(2012, 1, 9), date(2012, 1, 18)])
def test_truncate_and_recompute(cut):
    full = pm()
    pd.testing.assert_frame_equal(pm(cut), full[full["date"] <= cut].reset_index(drop=True))


def test_config():
    s = loader.load_config()["signals"]
    assert (s["price_momentum_ranks"], s["front_back"]) == ([1, 3, 6, 12], [1, 12])
