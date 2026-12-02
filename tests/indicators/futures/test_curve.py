"""P2.1 rank-based M1-Mk series (A69) on SYNTHETIC tables (made-up prices and expiries)."""
from datetime import date, timedelta

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import curve
from crude_dashboard.indicators.futures.calendar import BusinessCalendar

ICE = BusinessCalendar([date(2012, 1, 2)], date(2011, 1, 3), date(2012, 12, 31), "synthetic ICE")
# SYNTHETIC expiries (weekdays); every contract is priced on every open day to its expiry.
EXP = {"COF12": date(2012, 1, 10), "COG12": date(2012, 1, 20), "COH12": date(2012, 2, 3),
       "COJ12": date(2012, 2, 17), "COK12": date(2012, 3, 2)}
START, END = date(2012, 1, 3), date(2012, 1, 31)


def tables(exp=EXP, drop=(), label=None):
    """SYNTHETIC contract and daily tables. drop: (ticker, date) rows left out.
    label: (ticker, date, text) put in that row's known_issue."""
    ct = pd.DataFrame({"ticker": list(exp), "expiry_bbg": list(exp.values())})
    rows = []
    for i, (t, e) in enumerate(exp.items()):
        for j, d in enumerate(ICE.open_days(date(2011, 12, 1), e)):
            if (t, d) in drop:
                continue
            ki = label[2] if label and (t, d) == label[:2] else None
            rows.append({"date": d, "ticker": t, "px_last": round(100 + 10 * i + 0.25 * j, 2),
                         "price_available_from": ICE.next_open(d), "known_issue": ki})
    return ct, pd.DataFrame(rows)


def ranks(k=2, start=START, end=END, **kw):
    ct, daily = tables(**kw)
    return curve.rank_series(ct, daily, ICE, start, end, k)


def at(df, d, k):
    r = df[(df["date"] == d) & (df["rank"] == k)]
    assert len(r) == 1, (d, k)
    return r.iloc[0]


def test_columns_and_shape():
    df = ranks()
    assert list(df.columns) == curve.RANK_COLUMNS
    days = ICE.open_days(START, END)
    assert len(df) == 2 * len(days)
    assert df["date"].tolist() == [d for d in days for _ in (1, 2)]
    assert df["rank"].tolist() == [1, 2] * len(days)
    assert str(df["rank"].dtype) == "int64"


def test_contract_has_no_rank_on_its_last_trading_day():
    df = ranks()
    assert at(df, date(2012, 1, 9), 1)["ticker"] == "COF12"
    assert at(df, date(2012, 1, 10), 1)["ticker"] == "COG12"  # COF12's last trading day
    assert at(df, date(2012, 1, 10), 2)["ticker"] == "COH12"
    assert at(df, date(2012, 1, 20), 1)["ticker"] == "COH12"  # COG12's last trading day


def test_values_days_to_expiry_and_availability():
    ct, daily = tables()
    df = curve.rank_series(ct, daily, ICE, START, END, 2)
    r = at(df, date(2012, 1, 9), 2)
    src = daily[(daily["ticker"] == "COG12") & (daily["date"] == date(2012, 1, 9))].iloc[0]
    assert r["px_last"] == src["px_last"]
    assert r["expiry_bbg"] == date(2012, 1, 20)
    assert r["days_to_expiry"] == 11  # calendar days
    # Friday 30 Dec 2011 -> next open day skips the weekend and the 2 Jan closure
    r = curve.rank_series(ct, daily, ICE, date(2011, 12, 30), date(2011, 12, 30), 1).iloc[0]
    assert r["price_available_from"] == date(2012, 1, 3)


def test_days_to_expiry_never_zero():
    df = ranks(k=3)
    assert (df["days_to_expiry"] >= 1).all()


def test_too_few_contracts_stops():
    with pytest.raises(DataError, match="fewer than 3 contracts"):
        ranks(k=3, end=date(2012, 2, 20))  # after COJ12 expires only COK12 is left


def test_unpriced_rank_stops():
    with pytest.raises(DataError, match="data missing: COH12 has no price on 2012-01-12"):
        ranks(drop={("COH12", date(2012, 1, 12))})


def test_blank_price_stops():
    ct, daily = tables()
    daily.loc[(daily["ticker"] == "COG12") & (daily["date"] == date(2012, 1, 5)), "px_last"] = float("nan")
    with pytest.raises(DataError, match="data missing: COG12 has no price on 2012-01-05"):
        curve.rank_series(ct, daily, ICE, START, END, 2)


def test_tied_expiries_stop():
    exp = dict(EXP, COH12=EXP["COG12"])
    with pytest.raises(DataError, match="same expiry"):
        ranks(exp=exp)


def test_missing_last_day_row_outside_ranks_is_allowed():
    """COF26-like case (A70): data ends the day before the expiry; on the expiry day the
    contract has no rank, so nothing is blank and no row is created."""
    ct, daily = tables(drop={("COF12", date(2012, 1, 10))})
    df = curve.rank_series(ct, daily, ICE, START, END, 2)
    assert at(df, date(2012, 1, 9), 1)["ticker"] == "COF12"
    assert not ((df["ticker"] == "COF12") & (df["date"] == date(2012, 1, 10))).any()
    assert df["px_last"].notna().all()


def test_known_issue_label_carried():
    df = ranks(label=("COF12", date(2012, 1, 9), "SYN_issue (2012-01-10): synthetic"))
    assert at(df, date(2012, 1, 9), 1)["known_issue"] == "SYN_issue (2012-01-10): synthetic"
    assert df["known_issue"].notna().sum() == 1


def test_inputs_not_modified():
    ct, daily = tables()
    c0, d0 = ct.copy(), daily.copy()
    curve.rank_series(ct, daily, ICE, START, END, 2)
    pd.testing.assert_frame_equal(ct, c0)
    pd.testing.assert_frame_equal(daily, d0)


@pytest.mark.parametrize("cut", [date(2012, 1, 9), date(2012, 1, 10), date(2012, 1, 20)])
def test_truncate_and_recompute(cut):
    """No look-ahead: a series built from data to `cut` equals the full series to `cut`.
    10 and 20 Jan are last trading days."""
    ct, daily = tables()
    full = curve.rank_series(ct, daily, ICE, START, END, 2)
    short = curve.rank_series(ct, daily[daily["date"] <= cut], ICE, START, cut, 2)
    expect = full[full["date"] <= cut].reset_index(drop=True)
    pd.testing.assert_frame_equal(short, expect)


def test_last_trading_days_check():
    ct, daily = tables()
    df = curve.rank_series(ct, daily, ICE, START, END, 2)
    out = curve.last_trading_day_check(ct, df)
    # expiries inside START..END: COF12 10 Jan, COG12 20 Jan
    assert out == [(date(2012, 1, 10), "COF12", "COG12"), (date(2012, 1, 20), "COG12", "COH12")]


def test_last_trading_days_check_stops_on_wrong_m1():
    ct, daily = tables()
    df = curve.rank_series(ct, daily, ICE, START, END, 2)
    bad = df.copy()
    i = bad.index[(bad["date"] == date(2012, 1, 10)) & (bad["rank"] == 1)]
    bad.loc[i, "ticker"] = "COF12"  # the expiring contract as M1 (vendor convention)
    with pytest.raises(DataError, match="expected the next contract COG12"):
        curve.last_trading_day_check(ct, bad)


def test_ranks_follow_expiry_not_ticker_text():
    """SYNTHETIC year-crossing set: COZ12 expires before COF13, though 'COF13' < 'COZ12'."""
    exp = {"COF13": date(2012, 2, 1), "COZ12": date(2012, 1, 16), "COG13": date(2012, 2, 15)}
    df = ranks(exp=exp, start=date(2012, 1, 3), end=date(2012, 1, 31))
    assert at(df, date(2012, 1, 13), 1)["ticker"] == "COZ12"
    assert at(df, date(2012, 1, 13), 2)["ticker"] == "COF13"
    assert at(df, date(2012, 1, 16), 1)["ticker"] == "COF13"


def test_duplicate_daily_rows_stop():
    ct, daily = tables()
    daily = pd.concat([daily, daily.iloc[[5]]], ignore_index=True)
    with pytest.raises(DataError, match="duplicate"):
        curve.rank_series(ct, daily, ICE, START, END, 2)
