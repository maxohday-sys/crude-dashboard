"""Phase 2, component 1: levels and % of OI (FutOnly)."""
from datetime import date, timedelta

import pandas as pd
import pytest

from crude_dashboard.indicators.positioning import levels
from crude_dashboard.indicators.positioning.loader import DataError, available_from

# Internally consistent synthetic row: longs + spreads = shorts + spreads = OI = 1000.
BASE = {
    "open_interest": 1000,
    "prod_merc_long": 300, "prod_merc_short": 400,
    "swap_long": 100, "swap_short": 50, "swap_spread": 150,
    "m_money_long": 120, "m_money_short": 40, "m_money_spread": 80,
    "other_rept_long": 30, "other_rept_short": 20, "other_rept_spread": 40,
    "nonrept_long": 180, "nonrept_short": 220,
}

CONTRACT_MEASURES = [
    "open_interest",
    "prod_merc_long", "prod_merc_short", "prod_merc_net",
    "swap_long", "swap_short", "swap_spread", "swap_net",
    "m_money_long", "m_money_short", "m_money_spread", "m_money_net",
    "other_rept_long", "other_rept_short", "other_rept_spread", "other_rept_net",
    "nonrept_long", "nonrept_short", "nonrept_net",
]
PCT_MEASURES = ["pct_oi_" + m for m in CONTRACT_MEASURES[1:]]


def tuesdays(start, n):
    return [start + timedelta(weeks=i) for i in range(n)]


def make_futonly(dates, rows=None):
    """Loader-shaped FutOnly frame; rows = optional per-row field overrides."""
    recs = []
    for i, d in enumerate(dates):
        rec = {"as_of_date": d, "available_from": available_from(d),
               "market": "ICE Brent Crude Futures - ICE Futures Europe",
               "kind": "FutOnly", "source_file": f"COTHist{d.year}.csv", **BASE}
        if rows is not None:
            rec.update(rows[i])
        recs.append(rec)
    return pd.DataFrame(recs)


def test_measure_lists():
    assert levels.CONTRACT_MEASURES == CONTRACT_MEASURES
    assert levels.PCT_MEASURES == PCT_MEASURES
    assert levels.HORIZONS == (1, 2, 3, 4, 8, 13, 26, 52)


def test_columns_in_order():
    lv = levels.compute_levels(make_futonly([date(2011, 1, 4)]))
    assert list(lv.columns) == ["as_of_date", "available_from", *CONTRACT_MEASURES, *PCT_MEASURES]


def test_nonrept_has_no_spread():
    lv = levels.compute_levels(make_futonly([date(2011, 1, 4)]))
    assert "nonrept_spread" not in lv.columns
    assert "pct_oi_nonrept_spread" not in lv.columns


def test_net_values():
    row = levels.compute_levels(make_futonly([date(2011, 1, 4)])).iloc[0]
    assert row["m_money_net"] == 80
    assert row["prod_merc_net"] == -100
    assert row["swap_net"] == 50
    assert row["other_rept_net"] == 10
    assert row["nonrept_net"] == -40


def test_net_excludes_spread():
    rows = [{"m_money_spread": 999}]
    row = levels.compute_levels(make_futonly([date(2011, 1, 4)], rows)).iloc[0]
    assert row["m_money_net"] == 80


def test_pct_of_oi_in_percent():
    row = levels.compute_levels(make_futonly([date(2011, 1, 4)])).iloc[0]
    assert row["pct_oi_m_money_long"] == pytest.approx(12.0)
    assert row["pct_oi_m_money_net"] == pytest.approx(8.0)
    assert row["pct_oi_prod_merc_net"] == pytest.approx(-10.0)
    assert row["pct_oi_swap_spread"] == pytest.approx(15.0)


def test_dtypes():
    lv = levels.compute_levels(make_futonly([date(2011, 1, 4)]))
    for m in CONTRACT_MEASURES:
        assert lv[m].dtype == "Int64", m
    for m in PCT_MEASURES:
        assert lv[m].dtype == "float64", m


def test_large_values_stay_exact():
    rows = [{"open_interest": 9_007_199_254_740_993, "m_money_long": 9_007_199_254_740_993,
             "m_money_short": 1}]  # 2**53 + 1: not representable as float
    row = levels.compute_levels(make_futonly([date(2011, 1, 4)], rows)).iloc[0]
    assert int(row["m_money_net"]) == 9_007_199_254_740_992


def test_dates_carried_through():
    fut = make_futonly(tuesdays(date(2011, 1, 4), 3))
    lv = levels.compute_levels(fut)
    assert list(lv["as_of_date"]) == list(fut["as_of_date"])
    assert list(lv["available_from"]) == list(fut["available_from"])


def test_zero_open_interest_fails():
    with pytest.raises(DataError, match="open_interest"):
        levels.compute_levels(make_futonly([date(2011, 1, 4)], [{"open_interest": 0}]))


def test_unsorted_input_fails():
    ds = tuesdays(date(2011, 1, 4), 3)
    with pytest.raises(ValueError):
        levels.compute_levels(make_futonly([ds[1], ds[0], ds[2]]))


def test_duplicate_dates_fail():
    d = date(2011, 1, 4)
    with pytest.raises(ValueError):
        levels.compute_levels(make_futonly([d, d]))


def test_input_not_mutated():
    fut = make_futonly(tuesdays(date(2011, 1, 4), 3))
    before = fut.copy()
    levels.compute_levels(fut)
    pd.testing.assert_frame_equal(fut, before)
