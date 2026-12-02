"""P3.4 curvature (group 4, A77, A88) on SYNTHETIC rank tables (made-up prices).

Small windows (min_prior 3, rolling 4) stand in for 756 / 1,260.
"""
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.futures import curve, loader, signals

from .test_curve import ICE, START, tables

END = date(2012, 1, 19)  # four synthetic ranks exist until COG12 expires on 20 Jan

KW = dict(min_prior=3, window=4, decimals=10, low=0.10, high=0.90, dashboard="rolling")
FLIES = [(1, 2, 3), (2, 3, 4)]


def syn_ranks(end=END, k=4):
    ct, daily = tables()
    return curve.rank_series(ct, daily[daily["date"] <= end], ICE, START, end, k)


def cv(end=END, flies=FLIES, **kw):
    return signals.curvature(syn_ranks(end), flies, **{**KW, **kw})


def row(df, d, fly):
    r = df[(df["date"] == d) & (df["butterfly"] == fly)]
    assert len(r) == 1, (d, fly)
    return r.iloc[0]


def test_columns_order_and_shape():
    c = cv()
    assert list(c.columns) == signals.CURVATURE_COLUMNS
    assert len(c) == syn_ranks()["date"].nunique() * 2
    assert c["butterfly"].iloc[:2].tolist() == ["M1-2M2+M3", "M2-2M3+M4"]


def test_value_and_pct_of_m1():
    r = syn_ranks()
    c = signals.curvature(r, FLIES, **KW)
    d = date(2012, 1, 9)
    px = r[r["date"] == d].set_index("rank")
    x = row(c, d, "M2-2M3+M4")
    v = px.loc[2, "px_last"] - 2 * px.loc[3, "px_last"] + px.loc[4, "px_last"]
    assert x["fly_usd_bbl"] == pytest.approx(v, abs=1e-12)
    assert (x["ticker_a"], x["ticker_b"], x["ticker_c"]) == tuple(px.loc[[2, 3, 4], "ticker"])
    assert x["fly_pct_m1"] == pytest.approx(100 * v / px.loc[1, "px_last"], abs=1e-12)
    assert x["price_available_from"] == px.loc[1, "price_available_from"]


def test_stats_on_pct_of_m1():
    c = cv()
    g = c[c["butterfly"] == "M1-2M2+M3"].reset_index(drop=True)
    e = prior_stats(g["fly_pct_m1"], min_prior=3, decimals=10)
    r = prior_stats(g["fly_pct_m1"], window=4, decimals=10)
    pd.testing.assert_series_equal(g["percentile_expanding"], e["percentile"], check_names=False)
    pd.testing.assert_series_equal(g["zscore_rolling"], r["zscore"], check_names=False)


@pytest.mark.parametrize("p, flag", [(0.10, "unusual: low"), (0.0999, "unusual: low"), (0.0, "unusual: low"),
                                     (0.90, "unusual: high"), (1.0, "unusual: high"), (0.1001, None),
                                     (0.8999, None), (0.5, None), (float("nan"), None)])
def test_unusual_flag_bounds_inclusive(p, flag):
    assert signals.unusual_flag(p, 0.10, 0.90) == flag


def test_flags_follow_their_own_percentile():
    """SYNTHETIC prices are linear, so butterflies are constant; raise M2 on the last day to
    make M1-2M2+M3 the lowest on record in both windows."""
    r = syn_ranks()
    r.loc[(r["date"] == END) & (r["rank"] == 2), "px_last"] += 5.0
    c = signals.curvature(r, FLIES, **KW)
    for x in c.itertuples():
        assert x.flag_expanding == signals.unusual_flag(x.percentile_expanding, 0.10, 0.90)
        assert x.flag_rolling == signals.unusual_flag(x.percentile_rolling, 0.10, 0.90)
        assert x.dashboard_flag == x.flag_rolling  # A88: the rolling flag is the dashboard flag
    x = row(c, END, "M1-2M2+M3")
    assert (x["flag_expanding"], x["flag_rolling"], x["dashboard_flag"]) == ("unusual: low",) * 3
    assert x["percentile_expanding"] == x["percentile_rolling"] == 0.0


def test_bad_butterfly_stops():
    with pytest.raises(DataError, match="adjacent"):
        cv(flies=[(1, 3, 4)])


def test_missing_rank_stops():
    with pytest.raises(DataError, match="M5"):
        cv(flies=[(3, 4, 5)])


def test_blank_leg_stops():
    r = syn_ranks()
    r.loc[(r["date"] == date(2012, 1, 5)) & (r["rank"] == 3), "px_last"] = float("nan")
    with pytest.raises(DataError, match="data missing: M3 has no price on 2012-01-05"):
        signals.curvature(r, FLIES, **KW)


@pytest.mark.parametrize("cut", [date(2012, 1, 9), date(2012, 1, 10), date(2012, 1, 18)])
def test_truncate_and_recompute(cut):
    full = cv()
    pd.testing.assert_frame_equal(cv(cut), full[full["date"] <= cut].reset_index(drop=True))


def test_config():
    s = loader.load_config()["signals"]
    assert s["butterflies"] == [[1, 2, 3], [5, 6, 7], [10, 11, 12]]
    assert (s["unusual_low"], s["unusual_high"]) == (0.10, 0.90)
    assert s["dashboard_flag_window"] == "rolling"


def test_rank_missing_on_one_day_stops():
    r = syn_ranks()
    r = r[~((r["date"] == date(2012, 1, 5)) & (r["rank"] == 3))]
    with pytest.raises(DataError, match="data missing: M3 is not in the rank series on 2012-01-05"):
        signals.curvature(r, FLIES, **KW)


def test_non_positive_m1_stops():
    r = syn_ranks()
    r.loc[(r["date"] == date(2012, 1, 5)) & (r["rank"] == 1), "px_last"] = 0.0
    with pytest.raises(DataError, match="M1 price"):
        signals.curvature(r, FLIES, **KW)


def test_windows_disagree():
    """SYNTHETIC: two early butterfly spikes (+10) stay in the expanding window but not in
    the rolling one, so a +5 on the last day is at 1.0 rolling but below 0.90 expanding."""
    r = syn_ranks()
    days = sorted(r["date"].unique())
    m2 = r["rank"] == 2
    r.loc[m2 & r["date"].isin(days[:2]), "px_last"] -= 5.0
    r.loc[m2 & (r["date"] == days[-1]), "px_last"] -= 2.5
    c = signals.curvature(r, FLIES, **KW)
    x = row(c, days[-1], "M1-2M2+M3")
    assert x["percentile_rolling"] == 1.0
    assert x["percentile_expanding"] < 0.90
    assert x["flag_expanding"] is None
    assert x["flag_rolling"] == x["dashboard_flag"] == "unusual: high"
    e = signals.curvature(r, FLIES, **{**KW, "dashboard": "expanding"})
    assert row(e, days[-1], "M1-2M2+M3")["dashboard_flag"] is None


def test_dashboard_window_must_be_known():
    with pytest.raises(DataError, match="dashboard flag window"):
        cv(dashboard="weekly")
