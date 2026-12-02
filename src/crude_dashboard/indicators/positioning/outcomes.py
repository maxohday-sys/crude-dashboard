"""Phase 4: price vs position changes over 4/8/13/26 weeks. Descriptive only.

Two analyses, each pairing the k-week position change at row t (Phase 2) with a
k-week log price change (A31-A35):
- forward (the outcome, main result): from the entry price of row t to the entry
  price of the row k weeks later. Entry = first price on or after available_from,
  at most `entry_cap_days` later (option B, tradeable from Monday);
- same period: from the price on the as-of date k weeks earlier to the price on
  t's as-of date (option A, Tuesday to Tuesday). A Tuesday with no price is blank.
Rows are matched by week-Monday, as in Phase 2; a missing row or price gives a
blank, never a neighbouring value. No p-values or significance tests (Phase 6).
Tables only, no IndicatorOutput (A36). Written by build.py.
"""
from __future__ import annotations

import math
from datetime import timedelta

import numpy as np
import pandas as pd

from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.positioning import levels, loader

INSUFFICIENT = "insufficient evidence"
NO_PERCENTILE = "no percentile"

SUMMARY_COLUMNS = ["analysis", "role", "measure", "horizon", "x", "y", "n", "n_nonoverlap",
                   "n_offsets", "n_per_offset_min", "n_per_offset_max", "n_zero",
                   "sign_agree_share", "spearman", "spearman_offset_min", "spearman_offset_max"]
BUCKET_COLUMNS = ["analysis", "role", "measure", "horizon", "bucket", "n", "n_nonoverlap",
                  "median", "mean", "q25", "q75", "share_positive", "note"]
ANALYSES = (("forward", "outcome", "fwd_ret_{k}w"), ("same_period", "same period", "same_ret_{k}w"))


def _check_ascending(dates, what):
    for prev, cur in zip(dates, dates[1:]):
        if cur <= prev:
            raise ValueError(f"{what} must be strictly ascending: {prev} then {cur}")


def _floats(values) -> np.ndarray:
    s = pd.Series(values)
    if pd.api.types.is_extension_array_dtype(s.dtype):
        return s.astype("Float64").to_numpy(dtype="float64", na_value=np.nan)
    return s.to_numpy(dtype="float64")


def _log_ret(start, end):
    return math.nan if start is None or end is None else math.log(end / start)


def price_table(weeks: pd.DataFrame, prices: pd.DataFrame, horizons, cap_days: int) -> pd.DataFrame:
    """One row per positioning week: aligned prices and k-week log returns."""
    as_of, avail = list(weeks["as_of_date"]), list(weeks["available_from"])
    _check_ascending(as_of, "as-of dates")
    _check_ascending(list(prices["date"]), "price dates")
    have = dict(zip(prices["date"], prices["price"]))

    p_asof = [have.get(d) for d in as_of]
    entry_date = []
    for a in avail:
        hit = next((a + timedelta(days=g) for g in range(cap_days + 1) if a + timedelta(days=g) in have), None)
        entry_date.append(hit)
    entry_price = [None if d is None else have[d] for d in entry_date]

    mondays = [levels.week_monday(d) for d in as_of]
    if len(set(mondays)) != len(mondays):
        raise ValueError("more than one row in the same week")
    pos = {m: i for i, m in enumerate(mondays)}

    cols = {
        "as_of_date": pd.Series(as_of, dtype="object"),
        "available_from": pd.Series(avail, dtype="object"),
        "price_asof": pd.Series([math.nan if p is None else p for p in p_asof], dtype="float64"),
        "entry_date": pd.Series(entry_date, dtype="object"),
        "entry_gap_days": pd.array([pd.NA if d is None else (d - a).days for d, a in zip(entry_date, avail)],
                                   dtype="Int64"),
        "entry_price": pd.Series([math.nan if p is None else p for p in entry_price], dtype="float64"),
    }
    for k in horizons:
        step = timedelta(days=7 * k)
        base = [pos.get(m - step) for m in mondays]
        cols[f"same_ret_{k}w"] = pd.Series(
            [math.nan if b is None else _log_ret(p_asof[b], p_asof[i]) for i, b in enumerate(base)],
            dtype="float64")
        later = [pos.get(m + step) for m in mondays]
        fwd = [math.nan if j is None else _log_ret(entry_price[i], entry_price[j]) for i, j in enumerate(later)]
        cols[f"fwd_exit_date_{k}w"] = pd.Series(
            [None if math.isnan(r) else entry_date[j] for r, j in zip(fwd, later)], dtype="object")
        cols[f"fwd_ret_{k}w"] = pd.Series(fwd, dtype="float64")
    return pd.DataFrame(cols)


def spearman(x, y) -> float:
    """Pearson correlation of average ranks; blank if either side is constant."""
    rx = pd.Series(_floats(x)).rank(method="average").to_numpy()
    ry = pd.Series(_floats(y)).rank(method="average").to_numpy()
    dx, dy = rx - rx.mean(), ry - ry.mean()
    den = math.sqrt((dx * dx).sum() * (dy * dy).sum())
    return math.nan if den == 0 else float((dx * dy).sum() / den)


def nonoverlap_count(mondays, k: int) -> int:
    """Largest number of observations whose k-week windows share no week (greedy)."""
    n, last = 0, None
    for m in sorted(mondays):
        if last is None or (m - last).days >= 7 * k:
            n, last = n + 1, m
    return n


def pair_summary(mondays, x, y, k: int, min_n: int) -> dict:
    """n, overlap counts, sign agreement (zeros excluded) and Spearman, full and per offset."""
    x, y = _floats(x), _floats(y)
    ok = ~np.isnan(x) & ~np.isnan(y)
    first = mondays[0] if len(mondays) else None
    idx = np.array([(m - first).days // 7 for m in mondays], dtype=int)
    xo, yo, io = x[ok], y[ok], idx[ok]
    present_mondays = [m for m, keep in zip(mondays, ok) if keep]

    zero = (xo == 0) | (yo == 0)
    signed = ~zero
    agree = np.sign(xo[signed]) == np.sign(yo[signed])

    counts = [int(((io % k) == o).sum()) for o in range(k)]
    if min(counts) >= min_n:
        rhos = [spearman(xo[io % k == o], yo[io % k == o]) for o in range(k)]
        rmin, rmax = float(np.nanmin(rhos)), float(np.nanmax(rhos))
    else:
        rmin = rmax = math.nan
    return {
        "n": int(ok.sum()),
        "n_nonoverlap": nonoverlap_count(present_mondays, k),
        "n_offsets": k,
        "n_per_offset_min": min(counts),
        "n_per_offset_max": max(counts),
        "n_zero": int(zero.sum()),
        "sign_agree_share": float(agree.mean()) if signed.any() else math.nan,
        "spearman": spearman(xo, yo) if ok.sum() >= 2 else math.nan,
        "spearman_offset_min": rmin,
        "spearman_offset_max": rmax,
    }


def _bucket_labels(bands):
    lo, hi = bands
    return [f"below {lo:g}", f"{lo:g} to {hi:g}", f"above {hi:g}", NO_PERCENTILE]


def bucket_summary(mondays, pct, y, k: int, bands, min_n: int) -> list:
    """Distribution of y by percentile bucket; statistics only with >= min_n non-overlapping."""
    pct, y = _floats(pct), _floats(y)
    lo, hi = bands
    has_y = ~np.isnan(y)
    has_p = ~np.isnan(pct)
    masks = [has_y & has_p & (pct < lo), has_y & has_p & (pct >= lo) & (pct <= hi),
             has_y & has_p & (pct > hi), has_y & ~has_p]
    out = []
    for label, mask in zip(_bucket_labels(bands), masks):
        v = y[mask]
        n_no = nonoverlap_count([m for m, keep in zip(mondays, mask) if keep], k)
        row = {"bucket": label, "n": int(mask.sum()), "n_nonoverlap": n_no,
               "median": math.nan, "mean": math.nan, "q25": math.nan, "q75": math.nan,
               "share_positive": math.nan, "note": None}
        if label == NO_PERCENTILE:
            row["note"] = NO_PERCENTILE
        elif n_no < min_n:
            row["note"] = INSUFFICIENT
        else:
            row.update(median=float(np.median(v)), mean=float(v.mean()),
                       q25=float(np.quantile(v, 0.25)), q75=float(np.quantile(v, 0.75)),
                       share_positive=float((v > 0).mean()))
        out.append(row)
    return out


def bucket_percentiles(table: pd.DataFrame, measure: str, k: int, cfg: dict) -> np.ndarray:
    """Expanding point-in-time percentile of the k-week change, as in Phase 3."""
    pc = cfg["percentiles"]
    st = prior_stats(table[f"chg_{k}w_{measure}"], min_prior=pc["min_prior"], decimals=pc["tie_decimals"])
    return st["percentile"].to_numpy()


def compute(table: pd.DataFrame, prices: pd.DataFrame, cfg: dict | None = None):
    """(weekly price table, summary, buckets) for every measure, horizon and analysis."""
    cfg = cfg or loader.load_config()
    oc = cfg["outcomes"]
    table = table.reset_index(drop=True)
    weekly = price_table(table[["as_of_date", "available_from"]], prices, oc["horizons"], oc["entry_cap_days"])
    mondays = [levels.week_monday(d) for d in table["as_of_date"]]
    summary, buckets = [], []
    for analysis, role, ycol in ANALYSES:
        for m in oc["measures"]:
            for k in oc["horizons"]:
                xname, yname = f"chg_{k}w_{m}", ycol.format(k=k)
                x, y = _floats(table[xname]), weekly[yname].to_numpy()
                key = {"analysis": analysis, "role": role, "measure": m, "horizon": k}
                summary.append({**key, "x": xname, "y": yname,
                                **pair_summary(mondays, x, y, k, oc["min_nonoverlap"])})
                both = ~np.isnan(x) & ~np.isnan(y)
                pct = bucket_percentiles(table, m, k, cfg)
                sel = [mm for mm, keep in zip(mondays, both) if keep]
                for b in bucket_summary(sel, pct[both], y[both], k, oc["bands"], oc["min_nonoverlap"]):
                    buckets.append({**key, **b})
    return (weekly, pd.DataFrame(summary, columns=SUMMARY_COLUMNS),
            pd.DataFrame(buckets, columns=BUCKET_COLUMNS))
