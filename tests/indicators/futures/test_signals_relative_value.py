"""P3.7 relative value (group 5, A78, A91) on SYNTHETIC tables (made-up prices).

Synthetic spreads move in lock-step, so a deterministic wiggle is added to the prices to
give the regressions something to fit. Small minimum (3 prior days) stands in for 756.
"""
import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import curve, loader, signals

from .test_curve import ICE, START, tables

END = date(2012, 1, 19)  # four synthetic ranks exist until COG12 expires on 20 Jan
PAIRS = [(1, 2, 2, 3), (2, 3, 3, 4)]
KW = dict(min_prior=3, flag_z=2.0, dashboard_exclude=["M1-M2 on M2-M3"])


def syn(end=END, drop=()):
    ct, daily = tables(drop=drop)
    daily = daily.copy()
    k = daily.groupby("ticker").cumcount()
    daily["px_last"] = daily["px_last"] + 0.3 * np.sin(k * 1.7 + daily["ticker"].map(
        {"COF12": 0.0, "COG12": 1.0, "COH12": 2.0, "COJ12": 3.0, "COK12": 4.0}))
    daily["px_volume"] = pd.array(range(len(daily)), dtype="Int64")
    daily["open_int"] = pd.array(range(1000, 1000 + len(daily)), dtype="Int64")
    daily["oi_available_from"] = [ICE.next_open(ICE.next_open(d)) for d in daily["date"]]
    daily["px_unchanged"] = False
    d = daily[daily["date"] <= end]
    return curve.rank_series(ct, d, ICE, START, end, 4), d


def rv(end=END, pairs=PAIRS, **kw):
    ranks, daily = syn(end)
    base = KW if pairs == PAIRS else {**KW, "dashboard_exclude": []}  # the front label exists only in PAIRS
    return signals.relative_value(ranks, daily, pairs, **{**base, **kw})


def test_columns_order_and_shape():
    r = rv()
    assert list(r.columns) == signals.RV_COLUMNS
    ranks, _ = syn()
    assert len(r) == ranks["date"].nunique() * 2
    assert r["pair"].iloc[:2].tolist() == ["M1-M2 on M2-M3", "M2-M3 on M3-M4"]


def test_fit_uses_prior_days_only():
    ranks, daily = syn()
    r = signals.relative_value(ranks, daily, PAIRS, **KW)
    w = ranks.pivot(index="date", columns="rank", values="px_last")
    y = (100 * (w[1] - w[2]) / w[1]).to_numpy()
    x = (100 * (w[2] - w[3]) / w[1]).to_numpy()
    g = r[r["pair"] == "M1-M2 on M2-M3"].reset_index(drop=True)
    for i in range(3, len(g)):
        M = np.column_stack([np.ones(i), x[:i]])
        b, *_ = np.linalg.lstsq(M, y[:i], rcond=None)
        res = y[:i] - M @ b
        sd = math.sqrt(res @ res / (i - 2))
        e = y[i] - (b[0] + b[1] * x[i])
        assert (g.loc[i, "a"], g.loc[i, "b"]) == pytest.approx((b[0], b[1]), abs=1e-9)
        assert g.loc[i, "residual"] == pytest.approx(e, abs=1e-9)
        assert g.loc[i, "zscore"] == pytest.approx(e / sd, abs=1e-9)
        assert g.loc[i, "n_prior"] == i
    assert g.loc[:2, "zscore"].isna().all() and g.loc[:2, "a"].isna().all()
    assert (g["y_pct_m1"] == y).all() and (g["x_pct_m1"] == x).all()


@pytest.mark.parametrize("z, flag", [(2.0001, "residual high"), (2.0, None), (-2.0, None), (-2.5, "residual low"),
                                     (0.0, None), (None, None), (float("nan"), None)])
def test_flag_is_strict(z, flag):
    assert signals.rv_flag(z, 2.0) == flag


def test_flag_follows_z():
    r = rv()
    for x in r.itertuples():
        assert x.flag == signals.rv_flag(x.zscore, 2.0)


def test_legs_carry_liquidity_columns():
    ranks, daily = syn()
    r = signals.relative_value(ranks, daily, PAIRS, **KW)
    x = r[(r["date"] == date(2012, 1, 9)) & (r["pair"] == "M1-M2 on M2-M3")].iloc[0]
    by = daily.set_index(["ticker", "date"])
    for leg, k in (("near", 1), ("mid", 2), ("far", 3)):
        t = ranks[(ranks["date"] == date(2012, 1, 9)) & (ranks["rank"] == k)]["ticker"].iloc[0]
        src = by.loc[(t, date(2012, 1, 9))]
        assert x[f"ticker_{leg}"] == t
        assert (x[f"volume_{leg}"], x[f"oi_{leg}"], x[f"oi_available_from_{leg}"], x[f"unchanged_{leg}"]) == (
            src["px_volume"], src["open_int"], src["oi_available_from"], src["px_unchanged"])
    assert x["price_available_from"] == ICE.next_open(date(2012, 1, 9))


def test_pairs_must_share_a_leg():
    with pytest.raises(DataError, match="share"):
        rv(pairs=[(1, 2, 3, 4)])


def test_missing_rank_stops():
    with pytest.raises(DataError, match="M5"):
        rv(pairs=[(3, 4, 4, 5)])


def test_blank_price_stops():
    ranks, daily = syn()
    ranks = ranks.copy()
    ranks.loc[(ranks["date"] == date(2012, 1, 5)) & (ranks["rank"] == 3), "px_last"] = float("nan")
    with pytest.raises(DataError, match="data missing: M3 has no price on 2012-01-05"):
        signals.relative_value(ranks, daily, PAIRS, **KW)


def test_zero_residual_spread_gives_blank_z():
    """Exactly linear y and x (no wiggle): the residual sd is 0, so z and the flag are blank."""
    ct, daily = tables()
    for c, v in (("px_volume", 1), ("open_int", 1)):
        daily[c] = pd.array([v] * len(daily), dtype="Int64")
    daily["oi_available_from"] = daily["price_available_from"]
    daily["px_unchanged"] = False
    d = daily[daily["date"] <= END]
    ranks = curve.rank_series(ct, d, ICE, START, END, 4)
    r = signals.relative_value(ranks, d, PAIRS, **KW)
    assert r["zscore"].isna().all() and r["flag"].isna().all()


@pytest.mark.parametrize("cut", [date(2012, 1, 9), date(2012, 1, 10), date(2012, 1, 18)])
def test_truncate_and_recompute(cut):
    full = rv()
    pd.testing.assert_frame_equal(rv(cut), full[full["date"] <= cut].reset_index(drop=True))


def test_summary():
    ranks, daily = syn()
    r = signals.relative_value(ranks, daily, PAIRS, **KW)
    cv = signals.curvature(ranks, [(1, 2, 3), (2, 3, 4)], 3, 4, 10, 0.10, 0.90, "rolling")
    s = signals.rv_summary(r, ranks, cv, {"M1-M2 on M2-M3": "M1-2M2+M3"}, [(1, 7), (8, 40)])
    have = r[(r["pair"] == "M1-M2 on M2-M3") & r["zscore"].notna()]
    assert s["share_flagged"]["M1-M2 on M2-M3"] == pytest.approx(have["flag"].notna().mean())
    assert set(s["front_by_dte"]) == {(1, 7), (8, 40)}
    zz = have.set_index("date")["zscore"]
    ff = cv[cv["butterfly"] == "M1-2M2+M3"].set_index("date")["fly_pct_m1"].reindex(zz.index)
    assert s["corr_with_butterfly"]["M1-M2 on M2-M3"]["pearson"] == pytest.approx(zz.corr(ff), abs=1e-12)


def test_config():
    s = loader.load_config()["signals"]
    assert s["rv_pairs"] == [[1, 2, 2, 3], [3, 6, 6, 9], [6, 9, 9, 12]]
    assert s["rv_flag_z"] == 2.0
    assert s["rv_dashboard_exclude"] == ["M1-M2 on M2-M3"]
    assert s["rv_butterflies"] == {"M1-M2 on M2-M3": "M1-2M2+M3", "M3-M6 on M6-M9": "M5-2M6+M7",
                                   "M6-M9 on M9-M12": "M10-2M11+M12"}


def test_rank_missing_on_one_day_stops():
    ranks, daily = syn()
    ranks = ranks[~((ranks["date"] == date(2012, 1, 5)) & (ranks["rank"] == 3))]
    with pytest.raises(DataError, match="data missing: M3 is not in the rank series on 2012-01-05"):
        signals.relative_value(ranks, daily, PAIRS, **KW)


def test_non_positive_m1_stops():
    ranks, daily = syn()
    ranks = ranks.copy()
    ranks.loc[(ranks["date"] == date(2012, 1, 5)) & (ranks["rank"] == 1), "px_last"] = 0.0
    with pytest.raises(DataError, match="M1 price"):
        signals.relative_value(ranks, daily, PAIRS, **KW)


def test_leg_without_daily_row_stops():
    ranks, daily = syn()
    t = ranks[(ranks["date"] == date(2012, 1, 5)) & (ranks["rank"] == 2)]["ticker"].iloc[0]
    daily = daily[~((daily["ticker"] == t) & (daily["date"] == date(2012, 1, 5)))]
    with pytest.raises(DataError, match=f"data missing: {t} has no daily row on 2012-01-05"):
        signals.relative_value(ranks, daily, PAIRS, **KW)


def test_pairs_must_have_equal_widths():
    with pytest.raises(DataError, match="equal width"):
        rv(pairs=[(1, 2, 2, 4)])


def test_dashboard_flag_excludes_the_listed_pair():
    """A93: the front pair stays in the output as a diagnostic (z and flag) but never sets
    the dashboard flag; other pairs' dashboard flag is their flag."""
    r = rv()
    front, other = r[r["pair"] == "M1-M2 on M2-M3"], r[r["pair"] == "M2-M3 on M3-M4"]
    assert front["dashboard_flag"].isna().all()
    assert front["zscore"].notna().any()
    assert other["dashboard_flag"].equals(other["flag"])
    none = rv(dashboard_exclude=[])
    assert none["dashboard_flag"].equals(none["flag"])


def test_flagged_front_pair_still_diagnostic_only():
    ranks, daily = syn()
    ranks = ranks.copy()
    last = ranks["date"].max()
    ranks.loc[(ranks["date"] == last) & (ranks["rank"] == 1), "px_last"] += 3.0  # widens M1-M2 on the last day
    r = signals.relative_value(ranks, daily, PAIRS, **KW)
    x = r[(r["date"] == last) & (r["pair"] == "M1-M2 on M2-M3")].iloc[0]
    assert x["flag"] == "residual high" and x["dashboard_flag"] is None


def test_unknown_excluded_pair_stops():
    with pytest.raises(DataError, match="dashboard_exclude"):
        rv(dashboard_exclude=["M1-M3 on M3-M5"])

