"""P2.2 constant-maturity series (A68) on SYNTHETIC rank tables (made-up prices and expiries)."""
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import constant_maturity as cmat
from crude_dashboard.indicators.futures import curve

from .test_curve import END, EXP, ICE, START, tables

TENORS = [5, 12, 20]


def syn_ranks(k=3, end=END, **kw):
    ct, daily = tables(**kw)
    return curve.rank_series(ct, daily, ICE, START, end, k)


def row(cm, d, tenor):
    r = cm[(cm["date"] == d) & (cm["tenor_days"] == tenor)]
    assert len(r) == 1, (d, tenor)
    return r.iloc[0]


def test_columns_and_shape():
    r = syn_ranks()
    cm = cmat.cm_series(r, TENORS)
    assert list(cm.columns) == cmat.CM_COLUMNS
    assert len(cm) == r["date"].nunique() * len(TENORS)
    assert cm["tenor_days"].tolist()[:3] == TENORS


def test_value_is_linear_in_price_by_calendar_days():
    r = syn_ranks()
    cm = cmat.cm_series(r, TENORS)
    d = date(2012, 1, 4)  # COF12 6 days, COG12 16 days, COH12 30 days
    x = row(cm, d, 12)
    a = r[(r["date"] == d) & (r["rank"] == 1)].iloc[0]
    b = r[(r["date"] == d) & (r["rank"] == 2)].iloc[0]
    assert (x["ticker_a"], x["ticker_b"], x["days_a"], x["days_b"]) == ("COF12", "COG12", 6, 16)
    w = (12 - 6) / (16 - 6)
    assert x["weight_b"] == pytest.approx(w, abs=1e-15)
    assert x["cm_price"] == pytest.approx(a["px_last"] + w * (b["px_last"] - a["px_last"]), abs=1e-12)
    assert (x["px_a"], x["px_b"]) == (a["px_last"], b["px_last"])
    assert x["price_available_from"] == a["price_available_from"]
    assert pd.isna(x["flag"])


def test_bracket_is_half_open():
    r = syn_ranks()
    cm = cmat.cm_series(r, [6, 16])
    d = date(2012, 1, 4)  # days 6, 16, 30
    lo, hi = row(cm, d, 6), row(cm, d, 16)
    assert (lo["ticker_a"], lo["weight_b"], lo["cm_price"]) == ("COF12", 0.0, lo["px_a"])  # T = d_a
    assert (hi["ticker_a"], hi["ticker_b"], hi["weight_b"]) == ("COG12", "COH12", 0.0)    # T = d_b: next pair


def test_unbracketed_is_blank_and_flagged():
    r = syn_ranks()
    cm = cmat.cm_series(r, [2, 40])
    d = date(2012, 1, 4)  # M1 6 days, M3 30 days
    below, above = row(cm, d, 2), row(cm, d, 40)
    for x in (below, above):
        assert pd.isna(x["cm_price"]) and pd.isna(x["weight_b"]) and pd.isna(x["ticker_a"])
    assert below["flag"] == "unbracketed: tenor below M1 days to expiry (6)"
    assert above["flag"] == "unbracketed: tenor at or above M3 days to expiry (30)"
    assert below["price_available_from"] == r[r["date"] == d]["price_available_from"].iloc[0]


def test_known_issue_of_either_leg_carried():
    r = syn_ranks(label=("COG12", date(2012, 1, 4), "SYN (2012-01-20): synthetic"))
    cm = cmat.cm_series(r, TENORS)
    assert row(cm, date(2012, 1, 4), 12)["known_issue"] == "SYN (2012-01-20): synthetic"
    assert pd.isna(row(cm, date(2012, 1, 4), 5)["known_issue"])  # blank: tenor 5 is below M1 (6 days)
    assert pd.isna(row(cm, date(2012, 1, 5), 12)["known_issue"])


def test_inputs_not_modified():
    r = syn_ranks()
    r0 = r.copy()
    cmat.cm_series(r, TENORS)
    pd.testing.assert_frame_equal(r, r0)


@pytest.mark.parametrize("cut", [date(2012, 1, 9), date(2012, 1, 10), date(2012, 1, 13)])
def test_truncate_and_recompute(cut):
    ct, daily = tables()
    full = cmat.cm_series(curve.rank_series(ct, daily, ICE, START, END, 3), TENORS)
    short = cmat.cm_series(curve.rank_series(ct, daily[daily["date"] <= cut], ICE, START, cut, 3), TENORS)
    pd.testing.assert_frame_equal(short, full[full["date"] <= cut].reset_index(drop=True))


# --- no-jump check (A68): exact identity, no tuned threshold ----------------------

def independent_residuals(cm, exp):
    """Recompute w and v from calendar days to expiry (not from the series' weights) and
    return, per pair-change day, LHS - RHS of the A68 identity."""
    out = []
    for tenor, g in cm.groupby("tenor_days"):
        g = g.sort_values("date").reset_index(drop=True)
        for i in range(1, len(g)):
            p, t = g.iloc[i - 1], g.iloc[i]
            if p["ticker_b"] != t["ticker_a"] or p["ticker_a"] == t["ticker_a"]:
                continue
            w = (tenor - (exp[p["ticker_a"]] - p["date"]).days) / (
                (exp[p["ticker_b"]] - p["date"]).days - (exp[p["ticker_a"]] - p["date"]).days)
            v = (tenor - (exp[t["ticker_a"]] - t["date"]).days) / (
                (exp[t["ticker_b"]] - t["date"]).days - (exp[t["ticker_a"]] - t["date"]).days)
            lhs = t["cm_price"] - p["cm_price"] - (t["px_a"] - p["px_b"])
            rhs = v * (t["px_b"] - t["px_a"]) + (1 - w) * (p["px_b"] - p["px_a"])
            out.append((tenor, t["date"], lhs - rhs))
    return out


def test_identity_holds_on_every_pair_change():
    cm = cmat.cm_series(syn_ranks(), TENORS)
    res = independent_residuals(cm, EXP)
    assert len(res) >= 3
    assert max(abs(x) for _, _, x in res) < 1e-9


def test_jump_check_counts_and_passes():
    cm = cmat.cm_series(syn_ranks(), TENORS)
    out = cmat.jump_check(cm)
    indep = independent_residuals(cm, EXP)
    for tenor in TENORS:
        assert out[tenor]["pair_changes"] == sum(1 for t, _, _ in indep if t == tenor)
        assert out[tenor]["max_identity_error"] < 1e-9
        assert out[tenor]["max_abs_jump"] >= 0


def test_jump_check_stops_on_skipped_contract():
    cm = cmat.cm_series(syn_ranks(), TENORS)
    i = cm.index[(cm["tenor_days"] == 12) & (cm["date"] == date(2012, 1, 5))][0]
    cm.loc[i, ["ticker_a", "ticker_b"]] = ["COH12", "COJ12"]  # (COF12, COG12) -> (COH12, COJ12)
    with pytest.raises(DataError, match="pair change"):
        cmat.jump_check(cm)


def test_jump_check_stops_on_weight_outside_unit_interval():
    cm = cmat.cm_series(syn_ranks(), TENORS)
    cm.loc[cm.index[0], "weight_b"] = 1.2
    with pytest.raises(DataError, match="weight"):
        cmat.jump_check(cm)


def test_jump_check_stops_on_identity_failure():
    cm = cmat.cm_series(syn_ranks(), TENORS)
    ch = [(t, d) for t, d, _ in independent_residuals(cm, EXP)]
    tenor, d = ch[0]
    i = cm.index[(cm["tenor_days"] == tenor) & (cm["date"] == d)][0]
    cm.loc[i, "cm_price"] += 0.01
    with pytest.raises(DataError, match="identity"):
        cmat.jump_check(cm)


def test_jump_check_skips_blank_days():
    cm = cmat.cm_series(syn_ranks(), [2, 12])  # tenor 2 is blank on most days
    out = cmat.jump_check(cm)
    assert out[2]["blank_days"] > 0
