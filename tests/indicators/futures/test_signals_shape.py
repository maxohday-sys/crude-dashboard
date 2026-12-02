"""P3.1 curve shape (group 1, A75, A76) on SYNTHETIC rank tables (made-up prices)."""
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import curve, loader, signals

from .test_curve import END, ICE, START, tables

PAIRS = [(1, 2), (1, 3), (2, 3)]


def syn_ranks(k=3, end=END, **kw):
    ct, daily = tables(**kw)
    return curve.rank_series(ct, daily, ICE, START, end, k)


def row(df, d, pair):
    r = df[(df["date"] == d) & (df["pair"] == pair)]
    assert len(r) == 1, (d, pair)
    return r.iloc[0]


def test_columns_and_shape():
    r = syn_ranks()
    s = signals.curve_shape(r, PAIRS)
    assert list(s.columns) == signals.SHAPE_COLUMNS
    assert len(s) == r["date"].nunique() * len(PAIRS)
    assert s["pair"].tolist()[:3] == ["M1-M2", "M1-M3", "M2-M3"]


def test_near_minus_far_and_pct_of_m1():
    r = syn_ranks()
    s = signals.curve_shape(r, PAIRS)
    d = date(2012, 1, 9)
    px = r[r["date"] == d].set_index("rank")
    x = row(s, d, "M2-M3")
    assert (x["ticker_near"], x["ticker_far"]) == (px.loc[2, "ticker"], px.loc[3, "ticker"])
    assert x["spread_usd_bbl"] == px.loc[2, "px_last"] - px.loc[3, "px_last"]
    assert x["px_m1"] == px.loc[1, "px_last"]
    assert x["spread_pct_m1"] == pytest.approx(100 * x["spread_usd_bbl"] / px.loc[1, "px_last"], abs=1e-12)
    assert x["price_available_from"] == px.loc[1, "price_available_from"]


def test_follows_ranks_across_an_expiry():
    """Rank-based (A75): on COF12's last trading day (10 Jan) M1-M2 is COG12 - COH12."""
    s = signals.curve_shape(syn_ranks(), PAIRS)
    assert (row(s, date(2012, 1, 9), "M1-M2")["ticker_near"], row(s, date(2012, 1, 10), "M1-M2")["ticker_near"]) == (
        "COF12", "COG12")


def test_rank_missing_stops():
    with pytest.raises(DataError, match="M4"):
        signals.curve_shape(syn_ranks(k=3), [(1, 4)])


def test_bad_pair_stops():
    with pytest.raises(DataError, match="near rank"):
        signals.curve_shape(syn_ranks(), [(2, 1)])


def test_known_issue_of_either_leg_carried():
    r = syn_ranks(label=("COG12", date(2012, 1, 4), "SYN (2012-01-20): synthetic"))
    s = signals.curve_shape(r, PAIRS)
    assert row(s, date(2012, 1, 4), "M1-M2")["known_issue"] == "SYN (2012-01-20): synthetic"
    assert pd.isna(row(s, date(2012, 1, 4), "M1-M3")["known_issue"])


def test_inputs_not_modified():
    r = syn_ranks()
    r0 = r.copy()
    signals.curve_shape(r, PAIRS)
    pd.testing.assert_frame_equal(r, r0)


@pytest.mark.parametrize("cut", [date(2012, 1, 9), date(2012, 1, 10), date(2012, 1, 20)])
def test_truncate_and_recompute(cut):
    ct, daily = tables()
    full = signals.curve_shape(curve.rank_series(ct, daily, ICE, START, END, 3), PAIRS)
    short = signals.curve_shape(curve.rank_series(ct, daily[daily["date"] <= cut], ICE, START, cut, 3), PAIRS)
    pd.testing.assert_frame_equal(short, full[full["date"] <= cut].reset_index(drop=True))


def test_config_pairs_are_the_a74_pairs():
    cfg = loader.load_config()
    assert cfg["signals"]["shape_pairs"] == cfg["returns"]["spread_pairs"] == [
        [1, 2], [1, 3], [1, 6], [1, 12], [3, 6], [6, 12]]


def _set(r, d, k, px):
    r = r.copy()
    r.loc[(r["date"] == d) & (r["rank"] == k), "px_last"] = px
    return r


def test_non_positive_m1_stops():
    with pytest.raises(DataError, match="M1 price"):
        signals.curve_shape(_set(syn_ranks(), date(2012, 1, 5), 1, 0.0), PAIRS)


def test_blank_m1_stops():
    with pytest.raises(DataError, match="data missing"):
        signals.curve_shape(_set(syn_ranks(), date(2012, 1, 5), 1, float("nan")), PAIRS)


def test_blank_far_leg_stops():
    with pytest.raises(DataError, match="data missing: M3 has no price on 2012-01-05"):
        signals.curve_shape(_set(syn_ranks(), date(2012, 1, 5), 3, float("nan")), [(2, 3)])


def test_rank_missing_on_one_day_stops():
    r = syn_ranks()
    r = r[~((r["date"] == date(2012, 1, 5)) & (r["rank"] == 3))]
    with pytest.raises(DataError, match="data missing: M3 is not in the rank series on 2012-01-05"):
        signals.curve_shape(r, [(2, 3)])
