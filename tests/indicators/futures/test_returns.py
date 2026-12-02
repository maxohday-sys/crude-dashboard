"""P2.3 trade returns (A67, A71) on SYNTHETIC tables (made-up prices and expiries).

Synthetic expiries (test_curve.EXP): COF12 10 Jan, COG12 20 Jan, COH12 3 Feb, COJ12 17 Feb,
COK12 2 Mar 2012. With N = 2 the roll days are 6 Jan (COF12), 18 Jan (COG12), 1 Feb (COH12).
"""
import math
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import curve, returns

from .test_curve import END, EXP, ICE, START, tables


def build(n=2, k=2, end=END, **kw):
    ct, daily = tables(**kw)
    ranks = curve.rank_series(ct, daily, ICE, START, end, k)
    return ct, daily, returns.rolled_series(ct, daily, ranks, ICE, n, k, START, end)


def row(df, d, k):
    r = df[(df["date"] == d) & (df["rank"] == k)]
    assert len(r) == 1, (d, k)
    return r.iloc[0]


def test_columns_and_shape():
    ct, daily, r = build()
    assert list(r.columns) == returns.ROLLED_COLUMNS
    days = ICE.open_days(START, END)
    assert len(r) == 2 * len(days) and set(r["n_roll"]) == {2}


def test_roll_days():
    ct, daily = tables()
    assert returns.roll_days(ct, ICE, 2, date(2012, 2, 1)) == {  # roll days up to the end only
        "COF12": date(2012, 1, 6), "COG12": date(2012, 1, 18), "COH12": date(2012, 2, 1)}


def test_roll_at_the_close():
    ct, daily, r = build()
    x = row(r, date(2012, 1, 6), 1)  # roll day of COF12
    assert (x["ticker"], x["held_after_close"]) == ("COF12", "COG12")
    y = row(r, date(2012, 1, 9), 1)
    assert (y["ticker"], y["prev_date"], y["held_after_close"]) == ("COG12", date(2012, 1, 6), "COG12")
    assert row(r, date(2012, 1, 9), 2)["ticker"] == "COH12"  # all ranks roll together
    assert row(r, date(2012, 1, 6), 2)["ticker"] == "COG12"


def test_never_spliced():
    """Every daily return uses two prices of the same contract."""
    ct, daily, r = build(k=2)
    px = {(t, d): p for t, d, p in zip(daily["ticker"], daily["date"], daily["px_last"])}
    body = r[r["prev_date"].notna()]
    assert len(body) > 0
    for t, d0, d1, p0, p1 in zip(body["ticker"], body["prev_date"], body["date"], body["px_prev"], body["px"]):
        assert px[(t, d0)] == p0 and px[(t, d1)] == p1


def test_log_return_in_percent_and_chaining():
    ct, daily, r = build()
    g = r[r["rank"] == 1].reset_index(drop=True)
    first = g.iloc[0]
    assert pd.isna(first["ret_log_pct"]) and pd.isna(first["prev_date"]) and first["chained_log_pct"] == 0.0
    for x in g.iloc[1:].itertuples():
        assert x.ret_log_pct == pytest.approx(100 * math.log(x.px / x.px_prev), abs=1e-12)
    assert g["chained_log_pct"].iloc[-1] == pytest.approx(g["ret_log_pct"].iloc[1:].sum(), abs=1e-9)
    # over a roll: chained change = the old contract to the roll close, then the new one
    a, b = date(2012, 1, 5), date(2012, 1, 10)
    ch = g.set_index("date")["chained_log_pct"]
    pf = {d: p for t, d, p in zip(daily["ticker"], daily["date"], daily["px_last"]) if t == "COF12"}
    pg = {d: p for t, d, p in zip(daily["ticker"], daily["date"], daily["px_last"]) if t == "COG12"}
    expect = 100 * math.log(pf[date(2012, 1, 6)] / pf[a]) + 100 * math.log(pg[b] / pg[date(2012, 1, 6)])
    assert ch[b] - ch[a] == pytest.approx(expect, abs=1e-9)


def test_roll_must_be_keyed_to_m1():
    """N = 9: COG12's roll day would be 9 Jan, when M1 is still COF12 -> stop."""
    with pytest.raises(DataError, match="M1"):
        build(n=9, k=1)


def test_n_below_one_stops():
    with pytest.raises(DataError, match="at least 1"):
        build(n=0)


def test_missing_price_stops():
    """After the 18 Jan roll, rank 2 holds COJ12, which is only M3 in the rank series."""
    with pytest.raises(DataError, match="data missing: COJ12"):
        build(drop={("COJ12", date(2012, 1, 19))})


def test_never_holds_contract_after_its_data_ends():
    """COF26-like (A70): data ends the day before the expiry; with N >= 1 no rolled series
    holds the contract on its expiry day."""
    for n in (1, 2):
        ct, daily, r = build(n=n, drop={("COF12", date(2012, 1, 10))})
        assert not ((r["ticker"] == "COF12") & (r["date"] >= date(2012, 1, 10))).any()


@pytest.mark.parametrize("cut", [date(2012, 1, 6), date(2012, 1, 9), date(2012, 1, 18)])
def test_truncate_and_recompute(cut):
    ct, daily = tables()
    full = returns.rolled_series(ct, daily, curve.rank_series(ct, daily, ICE, START, END, 2), ICE, 2, 2,
                                 START, END)
    d2 = daily[daily["date"] <= cut]
    short = returns.rolled_series(ct, d2, curve.rank_series(ct, d2, ICE, START, cut, 2), ICE, 2, 2, START, cut)
    pd.testing.assert_frame_equal(short, full[full["date"] <= cut].reset_index(drop=True))


def test_availability():
    ct, daily, r = build()
    assert (r["price_available_from"] == [ICE.next_open(d) for d in r["date"]]).all()


# --- spreads ---------------------------------------------------------------------

def test_spread_uses_each_legs_own_prices():
    ct, daily, r = build(k=2)
    s = returns.spread_series(r, [(1, 2)])
    assert list(s.columns) == returns.SPREAD_COLUMNS
    x = s[s["date"] == date(2012, 1, 9)].iloc[0]  # first day after the roll
    a, b = row(r, date(2012, 1, 9), 1), row(r, date(2012, 1, 9), 2)
    assert (x["ticker_near"], x["ticker_far"]) == ("COG12", "COH12")
    assert x["chg_usd_bbl"] == pytest.approx((a["px"] - a["px_prev"]) - (b["px"] - b["px_prev"]), abs=1e-12)
    y = s[s["date"] == date(2012, 1, 6)].iloc[0]  # roll day: still the old pair
    assert (y["ticker_near"], y["ticker_far"]) == ("COF12", "COG12")
    assert s["chained_usd_bbl"].iloc[-1] == pytest.approx(s["chg_usd_bbl"].iloc[1:].sum(), abs=1e-9)
    assert pd.isna(s["chg_usd_bbl"].iloc[0]) and s["chained_usd_bbl"].iloc[0] == 0.0


def test_spread_rank_not_in_series_stops():
    ct, daily, r = build(k=2)
    with pytest.raises(DataError, match="M3"):
        returns.spread_series(r, [(1, 3)])


# --- fixed-contract cross-check ---------------------------------------------------

def test_fixed_returns():
    ct, daily = tables()
    f = returns.fixed_returns(ct, daily, ICE, [1, 5], START, END)
    assert list(f.columns) == returns.FIXED_COLUMNS
    x = f[(f["date"] == date(2012, 1, 3)) & (f["horizon_days"] == 5)].iloc[0]
    # exit = 5th open day after 3 Jan = 10 Jan; COF12 expires on 10 Jan, so not strictly after: COG12
    assert (x["exit_date"], x["ticker"]) == (date(2012, 1, 10), "COG12")
    px = {(t, d): p for t, d, p in zip(daily["ticker"], daily["date"], daily["px_last"])}
    assert (x["px_entry"], x["px_exit"]) == (px[("COG12", date(2012, 1, 3))], px[("COG12", date(2012, 1, 10))])
    assert x["ret_log_pct"] == pytest.approx(100 * math.log(x["px_exit"] / x["px_entry"]), abs=1e-12)
    assert x["outcome_available_from"] == date(2012, 1, 11)
    y = f[(f["date"] == date(2012, 1, 3)) & (f["horizon_days"] == 1)].iloc[0]
    assert y["ticker"] == "COF12"


def test_fixed_exit_after_end_is_blank_and_flagged():
    ct, daily = tables()
    f = returns.fixed_returns(ct, daily, ICE, [5], START, END)
    last = f[f["date"] == date(2012, 1, 31)].iloc[0]
    assert pd.isna(last["ret_log_pct"]) and pd.isna(last["ticker"])
    assert last["flag"] == "exit after the series end"


def test_fixed_no_contract_in_table_is_blank_and_flagged():
    exp = {t: e for t, e in EXP.items() if t in ("COF12", "COG12")}
    ct, daily = tables(exp=exp)
    f = returns.fixed_returns(ct, daily, ICE, [5], START, date(2012, 1, 31))
    x = f[f["date"] == date(2012, 1, 17)].iloc[0]  # exit 24 Jan: no contract expires after it
    assert pd.isna(x["ret_log_pct"]) and x["flag"] == "no contract with a last trading day after the exit"


@pytest.mark.parametrize("cut", [date(2012, 1, 10), date(2012, 1, 20)])
def test_fixed_truncate_and_recompute(cut):
    """Rows whose exit is on or before the cut are identical; later exits are blank."""
    ct, daily = tables()
    full = returns.fixed_returns(ct, daily, ICE, [1, 5], START, END)
    short = returns.fixed_returns(ct, daily[daily["date"] <= cut], ICE, [1, 5], START, cut)
    full_cut = full[full["date"] <= cut].reset_index(drop=True)
    known = short["flag"].isna()
    pd.testing.assert_frame_equal(short[known].reset_index(drop=True), full_cut[known].reset_index(drop=True))
    assert (short.loc[~known, "flag"] == "exit after the series end").all()
    assert (full_cut.loc[~known, "exit_date"] > cut).all()


def test_n_above_limit_stops():
    with pytest.raises(DataError, match="at most 20"):
        build(n=21)


def test_fixed_missing_price_inside_window_stops():
    ct, daily = tables(drop={("COG12", date(2012, 1, 10))})  # 3 Jan + 5 days exits 10 Jan in COG12
    with pytest.raises(DataError, match="data missing: COG12 has no price on 2012-01-10"):
        returns.fixed_returns(ct, daily, ICE, [5], START, END)


def test_fixed_entry_before_history_window_is_blank_and_flagged():
    """COH12's SYNTHETIC history starts 5 Jan; a 14-day return from 3 Jan exits 23 Jan,
    after COG12 expires, so it needs COH12 on 3 Jan."""
    ct, daily = tables(drop={("COH12", d) for d in ICE.open_days(date(2011, 12, 1), date(2012, 1, 4))})
    f = returns.fixed_returns(ct, daily, ICE, [14], START, END)
    x = f[f["date"] == date(2012, 1, 3)].iloc[0]
    assert x["exit_date"] == date(2012, 1, 23)
    assert pd.isna(x["ret_log_pct"]) and pd.isna(x["ticker"])
    assert x["flag"] == "no price for COH12 on 2012-01-03: before its history window"
    assert f[f["date"] == date(2012, 1, 5)]["ret_log_pct"].notna().all()
