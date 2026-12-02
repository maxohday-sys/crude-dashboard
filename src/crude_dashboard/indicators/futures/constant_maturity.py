"""Phase 2 (P2.2): constant-maturity series from the rank-based M1-Mk series (A68).

For a tenor of T calendar days on day t: take the two adjacent ranked contracts a and b
(P2.1, A69) with d_a <= T < d_b, where d is calendar days from t to the contract's
Bloomberg last trading day, and interpolate linearly in price:
    CM = P_a + w (P_b - P_a),  w = (T - d_a) / (d_b - d_a)  (b's weight, 0 <= w < 1).
A tenor below M1's days to expiry, or at or above Mk's, cannot be bracketed: the value
is blank and flagged, never extrapolated.

No-jump check (A68, exact, no tuned threshold): on a day the bracketing pair changes
from (a, b) to (b, c), the formula gives exactly
    CM_t - CM_t-1 - (P_b,t - P_b,t-1) = v_t (P_c,t - P_b,t) + (1 - w_t-1)(P_b,t-1 - P_a,t-1)
(v_t is c's weight on t, w_t-1 is b's weight on t-1), so the change in CM is the held
contract b's own price change plus the two interpolation terms. jump_check stops the
build on any other kind of pair change, on a weight outside [0, 1] or if the identity
fails by more than the floating-point tolerance in config (cm_identity_tolerance).
Values for day t use only that day's rank rows, so there is no look-ahead.
Built by the futures build: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
"""
from __future__ import annotations

import pandas as pd

from crude_dashboard.core.errors import DataError

CM_COLUMNS = ["date", "tenor_days", "cm_price", "ticker_a", "days_a", "px_a", "ticker_b", "days_b",
              "px_b", "weight_b", "price_available_from", "flag", "known_issue"]
DEFAULT_TOLERANCE = 1e-9


def _label(*labels):
    found = [x for x in labels if isinstance(x, str) and x]
    return " | ".join(dict.fromkeys(found)) if found else None


def cm_series(ranks: pd.DataFrame, tenors) -> pd.DataFrame:
    """One row per day in the rank series and tenor (calendar days)."""
    recs = []
    g = ranks.sort_values(["date", "rank"], kind="stable")
    for d, day in g.groupby("date", sort=True):
        tk, dd, px = day["ticker"].tolist(), day["days_to_expiry"].tolist(), day["px_last"].tolist()
        ki, pa = day["known_issue"].tolist(), day["price_available_from"].iloc[0]
        k = len(tk)
        for T in tenors:
            r = dict.fromkeys(CM_COLUMNS)
            r.update(date=d, tenor_days=T, price_available_from=pa)
            i = next((j for j in range(k - 1) if dd[j] <= T < dd[j + 1]), None)
            if i is None:
                where = (f"below M1 days to expiry ({dd[0]})" if T < dd[0]
                         else f"at or above M{k} days to expiry ({dd[-1]})")
                r["flag"] = f"unbracketed: tenor {where}"
            else:
                w = (T - dd[i]) / (dd[i + 1] - dd[i])
                r.update(cm_price=px[i] + w * (px[i + 1] - px[i]), ticker_a=tk[i], days_a=dd[i], px_a=px[i],
                         ticker_b=tk[i + 1], days_b=dd[i + 1], px_b=px[i + 1], weight_b=w,
                         known_issue=_label(ki[i], ki[i + 1]))
            recs.append(r)
    cols = {c: [r[c] for r in recs] for c in CM_COLUMNS}
    df = pd.DataFrame(cols, columns=CM_COLUMNS)
    df["tenor_days"] = df["tenor_days"].astype("int64")
    for c in ("cm_price", "px_a", "px_b", "weight_b"):
        df[c] = df[c].astype("float64")
    for c in ("days_a", "days_b"):
        df[c] = pd.array(df[c].tolist(), dtype="Int64")
    for c in ("ticker_a", "ticker_b", "flag", "known_issue"):
        df[c] = df[c].astype(object)
    return df


def jump_check(cm: pd.DataFrame, tolerance: float = DEFAULT_TOLERANCE) -> dict:
    """Per tenor: pair_changes, max_identity_error, max_abs_jump (largest
    |CM_t - CM_t-1 - (P_b,t - P_b,t-1)| on pair-change days) and blank_days."""
    w = cm["weight_b"].dropna()
    if ((w < 0) | (w > 1)).any():
        raise DataError(f"constant maturity: weight outside [0, 1]: {sorted(w[(w < 0) | (w > 1)])[:5]}")
    out = {}
    for tenor, g in cm.groupby("tenor_days", sort=True):
        g = g.sort_values("date")
        rows = list(zip(g["date"], g["cm_price"], g["ticker_a"], g["ticker_b"], g["px_a"], g["px_b"],
                        g["weight_b"]))
        n, err, jump = 0, 0.0, 0.0
        for p, t in zip(rows, rows[1:]):
            if pd.isna(p[1]) or pd.isna(t[1]) or (p[2], p[3]) == (t[2], t[3]):
                continue
            if t[2] != p[3]:
                raise DataError(f"constant maturity {tenor} days: pair change {p[2]}/{p[3]} on {p[0]} to "
                                f"{t[2]}/{t[3]} on {t[0]} is not of the form (a, b) to (b, c)")
            lhs = t[1] - p[1] - (t[4] - p[5])
            rhs = t[6] * (t[5] - t[4]) + (1 - p[6]) * (p[5] - p[4])
            if abs(lhs - rhs) > tolerance:
                raise DataError(f"constant maturity {tenor} days on {t[0]}: no-jump identity fails by "
                                f"{lhs - rhs:.3g}")
            n += 1
            err, jump = max(err, abs(lhs - rhs)), max(jump, abs(lhs))
        out[int(tenor)] = {"pair_changes": n, "max_identity_error": err, "max_abs_jump": jump,
                           "blank_days": int(g["cm_price"].isna().sum())}
    return out


def format_section(cm: pd.DataFrame, check: dict, tolerance: float) -> str:
    L = ["== Constant maturity (A68) ==",
         "Linear in price between the adjacent ranked contracts with d_a <= T < d_b (calendar days to the "
         "Bloomberg last trading day); unbracketed tenors blank and flagged, never extrapolated.",
         f"{cm['date'].nunique():,} days x {len(check)} tenors = {len(cm):,} rows.",
         "tenor  blank days  pair changes  max |CM_t - CM_t-1 - (P_b,t - P_b,t-1)|  max identity error"]
    L += [f"{t:5d}  {c['blank_days']:10d}  {c['pair_changes']:12d}  {c['max_abs_jump']:40.4f}  "
          f"{c['max_identity_error']:.1e}" for t, c in check.items()]
    L.append(f"Every pair change is (a, b) to (b, c), every weight is in [0, 1] and the no-jump identity holds "
             f"within {tolerance:g} (floating point).")
    return "\n".join(L)
