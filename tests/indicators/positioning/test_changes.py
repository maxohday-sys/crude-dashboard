"""Phase 2, component 2: k-week changes, found by week-Monday, never by row offset."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.indicators.positioning import levels

from .test_levels import CONTRACT_MEASURES, PCT_MEASURES, make_futonly, tuesdays

HOLIDAY_DATES = [date(2012, 12, 11), date(2012, 12, 18), date(2012, 12, 24),
                 date(2012, 12, 31), date(2013, 1, 8), date(2013, 1, 15)]


def changes_for(dates, rows=None):
    return levels.compute_changes(levels.compute_levels(make_futonly(dates, rows)))


def random_rows(n, seed=0):
    rng = np.random.default_rng(seed)
    return [{"m_money_long": int(rng.integers(50_000, 400_000)),
             "m_money_short": int(rng.integers(10_000, 100_000)),
             "open_interest": int(rng.integers(2_000_000, 3_000_000))} for _ in range(n)]


def assert_telescopes(ch, measures, horizons):
    """k-week change == sum of the k one-week changes ending at t (no gaps assumed)."""
    for m in measures:
        for k in horizons:
            s = ch[f"chg_1w_{m}"].astype("float64").rolling(k).sum()  # exact below 2**53
            col = ch[f"chg_{k}w_{m}"]
            ok = col.notna() & s.notna()
            assert ok.any(), (m, k)
            assert (col[ok].astype("int64") == s[ok].astype("int64")).all(), (m, k)


# week_monday / find_base_dates -------------------------------------------

def test_week_monday():
    assert levels.week_monday(date(2011, 1, 4)) == date(2011, 1, 3)
    assert levels.week_monday(date(2012, 12, 24)) == date(2012, 12, 24)
    assert levels.week_monday(date(2011, 1, 9)) == date(2011, 1, 3)  # Sunday


def test_base_dates_holiday_mondays():
    assert levels.find_base_dates(HOLIDAY_DATES, 1) == [
        None, date(2012, 12, 11), date(2012, 12, 18), date(2012, 12, 24),
        date(2012, 12, 31), date(2013, 1, 8)]
    assert levels.find_base_dates(HOLIDAY_DATES, 2) == [
        None, None, date(2012, 12, 11), date(2012, 12, 18), date(2012, 12, 24), date(2012, 12, 31)]


def test_base_dates_iso_week_53_year_end():
    # 2020-12-29 is ISO week 53 and 2021-01-05 is week 1: raw week numbers break here.
    ds = tuesdays(date(2020, 12, 15), 5)
    assert levels.find_base_dates(ds, 1)[3] == date(2020, 12, 29)
    assert levels.find_base_dates(ds, 3)[4] == date(2020, 12, 22)


def test_base_dates_52_weeks_across_year():
    ds = tuesdays(date(2019, 12, 31), 60)
    base = levels.find_base_dates(ds, 52)
    assert base[52] == date(2019, 12, 31)
    assert ds[53] == date(2021, 1, 5) and base[53] == date(2020, 1, 7)
    assert base[:52] == [None] * 52


def test_base_dates_missing_week_not_shifted():
    ds = tuesdays(date(2011, 1, 4), 6)
    del ds[2]  # 2011-01-18 missing
    assert levels.find_base_dates(ds, 1) == [
        None, date(2011, 1, 4), None, date(2011, 1, 25), date(2011, 2, 1)]
    assert levels.find_base_dates(ds, 2) == [
        None, None, date(2011, 1, 11), None, date(2011, 1, 25)]


def test_base_dates_duplicate_week_fails():
    with pytest.raises(ValueError):
        levels.find_base_dates([date(2012, 12, 18), date(2012, 12, 24), date(2012, 12, 25)], 1)


def test_base_dates_rejects_bad_k():
    for k in (0, -1):
        with pytest.raises(ValueError):
            levels.find_base_dates(HOLIDAY_DATES, k)


# compute_changes ------------------------------------------------------------

def test_change_columns():
    ch = changes_for(tuesdays(date(2011, 1, 4), 2))
    expected = ["as_of_date", "available_from"]
    for k in levels.HORIZONS:
        expected += [f"base_date_{k}w", f"span_days_{k}w"]
        expected += [f"chg_{k}w_{m}" for m in CONTRACT_MEASURES + PCT_MEASURES]
    assert list(ch.columns) == expected


def test_change_dtypes():
    ch = changes_for(tuesdays(date(2011, 1, 4), 3))
    for k in levels.HORIZONS:
        assert ch[f"span_days_{k}w"].dtype == "Int64"
        for m in CONTRACT_MEASURES:
            assert ch[f"chg_{k}w_{m}"].dtype == "Int64", (k, m)
        for m in PCT_MEASURES:
            assert ch[f"chg_{k}w_{m}"].dtype == "float64", (k, m)


def test_linear_trend_and_warm_up():
    n = 60
    rows = [{"m_money_long": 120 + i, "open_interest": 1000 + i} for i in range(n)]
    ch = changes_for(tuesdays(date(2011, 1, 4), n), rows)
    for k in levels.HORIZONS:
        col = ch[f"chg_{k}w_m_money_long"]
        assert col.iloc[:k].isna().all(), k
        assert (col.iloc[k:] == k).all(), k
    assert ch["chg_52w_m_money_long"].first_valid_index() == 52


def test_missing_week_gives_blank_not_longer_change():
    ds = tuesdays(date(2011, 1, 4), 6)
    rows = [{"m_money_long": 100 * (i + 1)} for i in range(6)]
    del ds[2], rows[2]  # drop 2011-01-18
    ch = changes_for(ds, rows).set_index("as_of_date")
    r = ch.loc[date(2011, 1, 25)]
    assert pd.isna(r["chg_1w_m_money_long"])  # shift(1) would give 200
    assert pd.isna(r["base_date_1w"]) and pd.isna(r["span_days_1w"])
    assert r["chg_2w_m_money_long"] == 200  # 400 - 200; shift(2) would give 300
    assert r["base_date_2w"] == date(2011, 1, 11)


def test_span_days_from_actual_dates():
    ch = changes_for(HOLIDAY_DATES)
    spans = ch["span_days_1w"].tolist()
    assert pd.isna(spans[0]) and spans[1:] == [7, 6, 7, 8, 7]
    assert ch["span_days_2w"].tolist()[2:] == [13, 13, 15, 15]


def test_pct_change_is_percentage_points():
    rows = [{"m_money_long": 120}, {"m_money_long": 130}]  # 12% -> 13% of OI 1000
    ch = changes_for(tuesdays(date(2011, 1, 4), 2), rows)
    assert ch["chg_1w_pct_oi_m_money_long"].iloc[1] == pytest.approx(1.0)


def test_blank_level_propagates_never_filled():
    lv = levels.compute_levels(make_futonly(tuesdays(date(2011, 1, 4), 6)))
    lv.loc[3, "m_money_long"] = pd.NA
    ch = levels.compute_changes(lv)
    assert pd.isna(ch.loc[3, "chg_1w_m_money_long"])
    assert pd.isna(ch.loc[4, "chg_1w_m_money_long"])
    assert ch.loc[5, "chg_1w_m_money_long"] == 0
    assert ch.loc[3, "chg_1w_m_money_short"] == 0


def test_telescoping_synthetic():
    n = 70
    ch = changes_for(tuesdays(date(2011, 1, 4), n), random_rows(n))
    assert_telescopes(ch, ["m_money_long", "m_money_net", "open_interest"], levels.HORIZONS)


def test_no_look_ahead_prefix_invariance():
    n = 70
    ds = tuesdays(date(2011, 1, 4), n)
    rows = random_rows(n, seed=1)
    del ds[30], rows[30]  # include a gap
    lv = levels.compute_levels(make_futonly(ds, rows))
    full = levels.compute_changes(lv)
    for cut in (1, 5, 30, 31, 53, len(lv)):
        part = levels.compute_changes(lv.iloc[:cut].reset_index(drop=True))
        pd.testing.assert_frame_equal(part, full.iloc[:cut].reset_index(drop=True))


def test_available_from_carried_and_bases_earlier():
    ch = changes_for(HOLIDAY_DATES)
    av = dict(zip(ch["as_of_date"], ch["available_from"]))
    for k in (1, 2):
        for d, b in zip(ch["as_of_date"], ch[f"base_date_{k}w"]):
            if not pd.isna(b):
                assert b < d and av[b] < av[d]


def test_unsorted_levels_fail():
    lv = levels.compute_levels(make_futonly(tuesdays(date(2011, 1, 4), 3)))
    with pytest.raises(ValueError):
        levels.compute_changes(lv.iloc[::-1].reset_index(drop=True))
