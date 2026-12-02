"""P4.2 forward-return table (A95 D11, A96) on SYNTHETIC tables (made-up prices).

N = 2; roll days 6 Jan and 18 Jan 2012 (test_returns). Horizons 1 and 3 stand in for the
spec's 1-60 days.
"""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import curve, forward, returns

from .test_bt_series import syn_daily
from .test_curve import END, ICE, START

H = [1, 3]


def parts(end=END, unchanged=()):
    ct, daily = syn_daily(unchanged)
    d = daily[daily["date"] <= end]
    ranks = curve.rank_series(ct, d, ICE, START, end, 3)
    rolled = returns.rolled_series(ct, d, ranks, ICE, 2, 3, START, end)
    return d, ranks, rolled


def table(end=END, unchanged=()):
    d, ranks, rolled = parts(end, unchanged)
    tg = forward.target_series(rolled, d, 2, [(1, 3)], [(1, 2, 3)])
    return forward.forward_table(tg, ranks, H), ranks, rolled, d


def row(f, t, s, h):
    r = f[(f["date"] == t) & (f["series"] == s) & (f["horizon_days"] == h)]
    assert len(r) == 1, (t, s, h)
    return r.iloc[0]


def test_columns_and_shape():
    f, ranks, _, _ = table()
    assert list(f.columns) == forward.FORWARD_COLUMNS
    days = sorted(ranks["date"].unique())
    assert len(f) == len(days) * 3 * len(H)
    w = f.groupby("series")[["abs_weight", "unit"]].first()
    assert w.loc["M1"].tolist() == [1, "log_pct"]
    assert w.loc["M1-M3"].tolist() == [2, "usd_bbl"] and w.loc["M1-2M2+M3"].tolist() == [4, "usd_bbl"]
    assert f.iloc[:6][["series", "horizon_days"]].values.tolist() == [
        ["M1", 1], ["M1", 3], ["M1-M3", 1], ["M1-M3", 3], ["M1-2M2+M3", 1], ["M1-2M2+M3", 3]]


def test_entry_is_t_plus_1_never_t():
    f, ranks, rolled, _ = table()
    days = sorted(ranks["date"].unique())
    t = date(2012, 1, 5)
    i = days.index(t)
    x = row(f, t, "M1", 3)
    assert (x["entry_date"], x["exit_date"]) == (days[i + 1], days[i + 4])
    m1 = rolled[(rolled["rank"] == 1)].set_index("date")["chained_log_pct"]
    assert x["fwd"] == pytest.approx(m1[days[i + 4]] - m1[days[i + 1]], abs=1e-12)
    assert x["fwd"] != pytest.approx(m1[days[i + 3]] - m1[days[i]], abs=1e-9)  # not from t
    assert x["outcome_available_from"] == ICE.next_open(days[i + 4])


def test_forward_equals_direct_sum_of_daily_changes():
    f, ranks, rolled, d = table()
    days = sorted(ranks["date"].unique())
    tg = forward.target_series(rolled, d, 2, [(1, 3)], [(1, 2, 3)])
    s = tg["M1-2M2+M3"][2].set_index("date")
    fl = forward.phase4_series(rolled, d, 2, [], [(1, 2, 3)]).set_index("date")["chg_usd_bbl"]
    for t in (date(2012, 1, 4), date(2012, 1, 16)):
        i = days.index(t)
        x = row(f, t, "M1-2M2+M3", 3)
        assert x["fwd"] == pytest.approx(fl[days[i + 2]:days[i + 4]].sum(), abs=1e-12)
        m1 = ranks[(ranks["rank"] == 1) & (ranks["date"] == days[i + 1])]["px_last"].iloc[0]
        assert x["px_m1_entry"] == m1 and x["fwd_pct_m1"] == pytest.approx(100 * x["fwd"] / m1)
    assert np.isnan(row(f, date(2012, 1, 4), "M1", 3)["fwd_pct_m1"])  # outright: log % only
    assert np.isnan(x["px_held_entry"])                               # spreads: rank M1 base only


def test_held_contract_price_at_entry():
    """Signal 5 Jan, entry 6 Jan, the COF12 roll day: the M1 position entered at the 6 Jan
    settlement is COG12 (held after the close), not the rank M1 COF12."""
    f, ranks, _, d = table()
    x = row(f, date(2012, 1, 5), "M1", 3)
    px = d.set_index(["ticker", "date"])["px_last"]
    assert x["px_held_entry"] == px[("COG12", date(2012, 1, 6))]
    assert x["px_m1_entry"] == px[("COF12", date(2012, 1, 6))]


def test_blank_exactly_for_the_last_h_plus_1_days():
    f, ranks, _, _ = table()
    days = sorted(ranks["date"].unique())
    for h in H:
        g = f[(f["series"] == "M1-M3") & (f["horizon_days"] == h)]
        assert g["fwd"].isna().tolist() == [False] * (len(days) - h - 1) + [True] * (h + 1)
        last = g.iloc[-1]
        assert last["entry_date"] is None and pd.isna(last["rolls_in_window"]) and last["unchanged_in_window"] is None


def test_rolls_strictly_inside_the_window():
    """Roll at the 6 Jan close. Entry 5 Jan, exit 10 Jan: one roll inside. Entry 6 Jan
    (the roll day itself: entered into the new contracts at its settlement): none."""
    f, ranks, _, _ = table()
    assert row(f, date(2012, 1, 4), "M1", 3)["rolls_in_window"] == 1   # entry 5 Jan, exit 10 Jan
    assert row(f, date(2012, 1, 5), "M1", 3)["rolls_in_window"] == 0   # entry 6 Jan, exit 11 Jan
    assert row(f, date(2012, 1, 3), "M1", 3)["rolls_in_window"] == 1   # entry 4 Jan, exit 9 Jan
    assert row(f, date(2012, 1, 3), "M1", 1)["rolls_in_window"] == 0   # entry 4 Jan, exit 5 Jan
    assert row(f, date(2012, 1, 4), "M1", 1)["rolls_in_window"] == 0   # entry 5 Jan, exit 6 Jan (roll at the exit close)
    assert row(f, date(2012, 1, 12), "M1", 3)["rolls_in_window"] == 0  # entry 13 Jan, exit 18 Jan (roll at the exit close)
    assert row(f, date(2012, 1, 13), "M1", 3)["rolls_in_window"] == 1  # entry 16 Jan, exit 19 Jan


def test_unchanged_in_window():
    """COH12 11 Jan flagged: M1-M3 legs after the 6 Jan roll are COG12 and COJ12, so it is
    not used; the butterfly's middle leg is COH12, used on 11 and 12 Jan."""
    f, *_ = table(unchanged={("COH12", date(2012, 1, 11))})
    assert row(f, date(2012, 1, 9), "M1-2M2+M3", 1)["unchanged_in_window"] is True   # (10, 11 Jan]
    assert row(f, date(2012, 1, 11), "M1-2M2+M3", 1)["unchanged_in_window"] is False  # (12, 13 Jan]
    assert row(f, date(2012, 1, 10), "M1-2M2+M3", 1)["unchanged_in_window"] is True   # (11, 12 Jan]
    assert row(f, date(2012, 1, 9), "M1-M3", 1)["unchanged_in_window"] is False


def test_days_differ_stops():
    f, ranks, rolled, d = table()
    tg = forward.target_series(rolled, d, 2, [(1, 3)], [])
    with pytest.raises(DataError, match="days differ"):
        forward.forward_table(tg, ranks[ranks["date"] < date(2012, 1, 31)], H)


@pytest.mark.parametrize("cut", [date(2012, 1, 13), date(2012, 1, 24)])
def test_truncate_and_recompute(cut):
    """Rows whose exit is on or before the cut are identical; later ones are blank."""
    full, *_ = table()
    part, *_ = table(end=cut)
    a = full[full["date"] <= cut].reset_index(drop=True)
    done = a["exit_date"].notna() & (a["exit_date"].map(lambda x: x is not None and x <= cut))
    pd.testing.assert_frame_equal(a[done].reset_index(drop=True), part[done.values].reset_index(drop=True))
    assert part[~done.values]["fwd"].isna().all()


def test_no_positive_m1_price_on_an_entry_day_stops():
    f, ranks, rolled, d = table()
    tg = forward.target_series(rolled, d, 2, [(1, 3)], [])
    r = ranks.copy()
    r.loc[(r["rank"] == 1) & (r["date"] == date(2012, 1, 10)), "px_last"] = 0.0
    with pytest.raises(DataError, match="no positive M1 price"):
        forward.forward_table(tg, r, H)


def test_no_held_contract_price_on_an_entry_day_stops():
    f, ranks, rolled, d = table()
    tg = forward.target_series(rolled, d, 2, [], [])
    unit, w, g = tg["M1"]
    g = g.copy()
    g.loc[g["date"] == date(2012, 1, 10), "px_held"] = float("nan")
    with pytest.raises(DataError, match="held contract"):
        forward.forward_table({"M1": (unit, w, g)}, ranks, H)
