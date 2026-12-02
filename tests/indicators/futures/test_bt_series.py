"""P4.1 rolled spreads and butterflies Phase 4 needs (A88 item 6, A96) on SYNTHETIC tables.

SYNTHETIC prices: test_curve's made-up prices plus a wobble that differs by contract, so
spreads and butterflies move. N = 2; roll days 6 Jan (COF12) and 18 Jan (COG12).
"""
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import curve, forward, returns

from .test_curve import END, ICE, START, tables

WOBBLE = {"COF12": 0.07, "COG12": -0.05, "COH12": 0.11, "COJ12": -0.13, "COK12": 0.03}


def syn_daily(unchanged=()):
    ct, daily = tables()
    j = daily.groupby("ticker").cumcount()
    daily = daily.copy()
    daily["px_last"] = (daily["px_last"] + daily["ticker"].map(WOBBLE) * (j % 5)).round(2)
    daily["px_unchanged"] = [(t, d) in unchanged for t, d in zip(daily["ticker"], daily["date"])]
    return ct, daily


def build(end=END, unchanged=()):
    ct, daily = syn_daily(unchanged)
    d = daily[daily["date"] <= end]
    ranks = curve.rank_series(ct, d, ICE, START, end, 3)
    rolled = returns.rolled_series(ct, d, ranks, ICE, 2, 3, START, end)
    return d, rolled


def ser(end=END, unchanged=(), spreads=((2, 3),), flies=((1, 2, 3),)):
    d, rolled = build(end, unchanged)
    return forward.phase4_series(rolled, d, 2, spreads, flies)


def px(daily, t, d):
    return daily[(daily["ticker"] == t) & (daily["date"] == d)]["px_last"].iloc[0]


def test_columns_one_row_per_day_and_series():
    s = ser()
    assert list(s.columns) == forward.SERIES_COLUMNS
    days = ICE.open_days(START, END)
    assert list(dict.fromkeys(s["series"])) == ["M2-M3", "M1-2M2+M3"]
    for _, g in s.groupby("series"):
        assert g["date"].tolist() == days
        assert g["chained_usd_bbl"].notna().all()           # no blank inside a series
        assert g["chg_usd_bbl"].isna().tolist() == [True] + [False] * (len(days) - 1)
    assert set(s["kind"]) == {"spread", "butterfly"}


def test_spread_equals_phase2_spread_series():
    d, rolled = build()
    s = forward.phase4_series(rolled, d, 2, [(1, 2), (1, 3)], [])
    p2 = returns.spread_series(rolled, [(1, 2), (1, 3)])
    for (near, far), g in p2.groupby(["near_rank", "far_rank"]):
        mine = s[s["series"] == f"M{near}-M{far}"]
        assert mine["chained_usd_bbl"].tolist() == pytest.approx(g["chained_usd_bbl"].tolist(), abs=1e-12)


def test_butterfly_uses_each_legs_own_prices_across_a_roll():
    """9 Jan follows the 6 Jan roll: the legs held from the 6 Jan close are COG12, COH12,
    COJ12, each priced on 6 and 9 Jan (no splice with COF12)."""
    d, rolled = build()
    s = forward.phase4_series(rolled, d, 2, [], [(1, 2, 3)])
    x = s[(s["series"] == "M1-2M2+M3") & (s["date"] == date(2012, 1, 9))].iloc[0]
    a, b = date(2012, 1, 6), date(2012, 1, 9)
    want = sum(w * (px(d, t, b) - px(d, t, a)) for t, w in (("COG12", 1), ("COH12", -2), ("COJ12", 1)))
    assert x["chg_usd_bbl"] == pytest.approx(want, abs=1e-12)
    assert x["tickers"] == "COG12/COH12/COJ12"
    y = s[(s["series"] == "M1-2M2+M3") & (s["date"] == a)].iloc[0]
    assert y["tickers"] == "COF12/COG12/COH12"  # held into the 6 Jan close
    assert x["roll_after_close"] is False or not x["roll_after_close"]
    assert bool(y["roll_after_close"]) is True


def test_unchanged_flag_on_the_day_and_the_next():
    """COH12's 11 Jan settlement flagged unchanged: M2-M3 (COH12 - COJ12) uses it on 11 Jan
    (as today's price) and 12 Jan (as the previous price)."""
    s = ser(unchanged={("COH12", date(2012, 1, 11))}, flies=())
    f = s.set_index("date")["unchanged"]
    assert [bool(f[date(2012, 1, x)]) for x in (10, 11, 12, 13)] == [False, True, True, False]


def test_missing_rank_stops():
    d, rolled = build()
    with pytest.raises(DataError, match="M4"):
        forward.phase4_series(rolled, d, 2, [(3, 4)], [])


def test_wrong_roll_rule_stops():
    d, rolled = build()
    with pytest.raises(DataError, match="N = 5"):
        forward.phase4_series(rolled, d, 5, [(2, 3)], [])


def test_unchanged_flag_uses_the_newly_held_contract_after_a_roll():
    """COJ12's 6 Jan settlement flagged: on 6 Jan the butterfly's legs are COF12/COG12/COH12
    (COJ12 not used); on 9 Jan the legs held from the 6 Jan close are COG12/COH12/COJ12, and
    COJ12's 6 Jan price is the previous price of the third leg."""
    s = ser(unchanged={("COJ12", date(2012, 1, 6))}, spreads=())
    f = s.set_index("date")["unchanged"]
    assert [bool(f[date(2012, 1, x)]) for x in (5, 6, 9, 10)] == [False, False, True, False]


def test_residual_change_with_b_fixed_on_the_signal_day():
    """y - b x on the rolled M1-M2 (y) and M2-M3 (x), b fixed: the change from day i to
    day j is (y_j - y_i) - b (x_j - x_i) on the chained values."""
    s = ser(spreads=((1, 2), (2, 3)), flies=())
    y = s[s["series"] == "M1-M2"]["chained_usd_bbl"].to_numpy()
    x = s[s["series"] == "M2-M3"]["chained_usd_bbl"].to_numpy()
    got = forward.residual_change(y, x, 0.8, 2, 7)
    assert got == pytest.approx((y[7] - y[2]) - 0.8 * (x[7] - x[2]), abs=1e-12)
    assert forward.residual_weights(0.8) == pytest.approx(1 + 1.8 + 0.8)  # M1 - 1.8 x M2 + 0.8 x M3
    with pytest.raises(DataError, match="residual"):
        forward.residual_change(y, x[:-1], 0.8, 2, 7)


@pytest.mark.parametrize("cut", [date(2012, 1, 6), date(2012, 1, 9), date(2012, 1, 18), date(2012, 1, 20)])
def test_truncate_and_recompute(cut):
    full = ser()
    part = ser(end=cut)
    pd.testing.assert_frame_equal(full[full["date"] <= cut].reset_index(drop=True), part)
