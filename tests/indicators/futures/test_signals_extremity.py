"""P3.2 extremity (group 2, A76) on SYNTHETIC curve-shape tables (made-up prices).

Small windows (min_prior 3, rolling 4) stand in for 756 / 1,260 so the synthetic month
has values; the real windows are tested on the real pull.
"""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.futures import curve, loader, signals

from .test_curve import END, ICE, START, tables

PAIRS = [(1, 2), (1, 3)]
KW = dict(min_prior=3, window=4, decimals=10)


def syn_shape(end=END):
    ct, daily = tables()
    return signals.curve_shape(curve.rank_series(ct, daily[daily["date"] <= end], ICE, START, end, 3), PAIRS)


def test_columns_order_and_shape():
    sh = syn_shape()
    x = signals.extremity(sh, **KW)
    assert list(x.columns) == signals.EXTREMITY_COLUMNS
    assert len(x) == len(sh) * 2
    first = x.iloc[:4]
    assert first["pair"].tolist() == ["M1-M2", "M1-M2", "M1-M3", "M1-M3"]
    assert first["window"].tolist() == ["expanding", "rolling", "expanding", "rolling"]
    assert x["date"].is_monotonic_increasing


def test_uses_pct_of_m1_and_matches_prior_stats():
    sh = syn_shape()
    x = signals.extremity(sh, **KW)
    for pair in ("M1-M2", "M1-M3"):
        v = sh[sh["pair"] == pair].sort_values("date")["spread_pct_m1"].reset_index(drop=True)
        for win, kw in (("expanding", dict(min_prior=3, decimals=10)), ("rolling", dict(window=4, decimals=10))):
            got = x[(x["pair"] == pair) & (x["window"] == win)].reset_index(drop=True)
            exp = prior_stats(v, **kw)
            assert (got["value"] == v).all()
            pd.testing.assert_series_equal(got["percentile"], exp["percentile"], check_names=False)
            pd.testing.assert_series_equal(got["zscore"], exp["zscore"], check_names=False)
            assert (got["n_prior"].astype(int) == exp["n_prior"].astype(int)).all()


def test_mid_rank_independent():
    """Percentile of row 5 against rows 0-4 only (current row excluded), ties count half."""
    sh = syn_shape()
    x = signals.extremity(sh, **KW)
    g = x[(x["pair"] == "M1-M2") & (x["window"] == "expanding")].reset_index(drop=True)
    v = np.round(g["value"].to_numpy(), 10)
    i = 5
    expect = (np.sum(v[:i] < v[i]) + 0.5 * np.sum(v[:i] == v[i])) / i
    assert g.loc[i, "percentile"] == pytest.approx(expect, abs=1e-15)
    prior = g["value"].to_numpy()[:i]
    assert g.loc[i, "zscore"] == pytest.approx((g.loc[i, "value"] - prior.mean()) / prior.std(ddof=1), abs=1e-12)


def test_blank_below_minimum():
    x = signals.extremity(syn_shape(), **KW)
    g = x[x["pair"] == "M1-M2"]
    e, r = g[g["window"] == "expanding"].reset_index(drop=True), g[g["window"] == "rolling"].reset_index(drop=True)
    assert e["percentile"].iloc[:3].isna().all() and e["percentile"].iloc[3:].notna().all()
    assert r["percentile"].iloc[:4].isna().all() and r["percentile"].iloc[4:].notna().all()
    assert (r["n_prior"].iloc[4:] == 4).all()


def test_carries_availability():
    sh = syn_shape()
    x = signals.extremity(sh, **KW)
    m = x.merge(sh[["date", "pair", "price_available_from"]], on=["date", "pair"], suffixes=("", "_sh"))
    assert (m["price_available_from"] == m["price_available_from_sh"]).all()


def test_blank_value_stops():
    sh = syn_shape()
    sh.loc[3, "spread_pct_m1"] = float("nan")
    with pytest.raises(DataError, match="data missing"):
        signals.extremity(sh, **KW)


@pytest.mark.parametrize("cut", [date(2012, 1, 9), date(2012, 1, 10), date(2012, 1, 20)])
def test_truncate_and_recompute(cut):
    full = signals.extremity(syn_shape(), **KW)
    short = signals.extremity(syn_shape(cut), **KW)
    pd.testing.assert_frame_equal(short, full[full["date"] <= cut].reset_index(drop=True))


def test_config_windows():
    s = loader.load_config()["signals"]
    assert (s["min_prior"], s["rolling_window"], s["tie_decimals"]) == (756, 1260, 10)


def test_duplicate_dates_stop():
    sh = syn_shape()
    sh = pd.concat([sh, sh.iloc[[0]]], ignore_index=True)
    with pytest.raises(DataError, match="duplicate dates"):
        signals.extremity(sh, **KW)
