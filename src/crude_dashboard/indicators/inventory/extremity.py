"""Inventory extremity (I2.2, I2.3): seasonal deviation, the 1-period change, percentiles, z-scores.

For every series in the level table (A147):
- level: the published level;
- seasonal_dev (Q1): level minus the mean of the same week (weekly) or calendar month
  (monthly) in each of the previous 5 years, blank unless all 5 exist. The same week is the
  observation whose data date is within 3 days of t's date moved back k years, 29 February
  moving to 28 February (A128 item 2); two candidates stop the build.
- change_1 (I2.3): level minus the level one period earlier, matched by date (weekly t - 7
  days, monthly the previous calendar month; A128 item 4), blank when the base is missing;
- change_1_seasonal (I2.3): change_1 minus the mean change_1 of the same week (month) in each of
  the previous 5 years, matched as above, blank unless all 5 exist.
Each measure is ranked against its own prior values with core.prior_stats, unchanged, in two
windows (A128 item 3): weekly expanding (minimum 156) and rolling 260; monthly expanding
(minimum 36) and rolling 60. The history is the series' own earlier rows in date order,
pre-index WPSR weeks included (prior history only); rows are written only for data dates with
an available_from (A132 D2). Blank levels stay blank and are not counted as prior values. The
row's own level labels are kept (JODI rows carry the Q3 label); a row also carries the config
carry_labels of every other week it uses: the baseline weeks (seasonal_dev), the base week
(change_1), and the base week, the baseline weeks and their base weeks (change_1_seasonal),
as A132 D1 and D6 require. core.prior_stats is
crude_dashboard.core.stats.prior_stats. Pure functions; build.py writes.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import date, timedelta

import numpy as np
import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.stats import prior_stats

COLUMNS = ["series_id", "data_date", "measure", "window", "value", "percentile", "zscore", "n_prior",
           "seasonal_baseline", "baseline_years", "baseline_dates", "known_issue"]


def _back(t: date, k: int) -> date:
    try:
        return t.replace(year=t.year - k)
    except ValueError:              # 29 February in a non-leap year
        return t.replace(year=t.year - k, day=28)


def same_period_dates(dates: list[date], t: date, freq: str, e: dict) -> list:
    """For k = 1..seasonal_years: the matching date in `dates` (sorted or not), or None."""
    if freq not in ("weekly", "monthly"):
        raise DataError(f"unknown frequency {freq!r}")
    ds = dates if all(a < b for a, b in zip(dates, dates[1:])) else sorted(dates)
    out = []
    for k in range(1, e["seasonal_years"] + 1):
        if freq == "weekly":
            tgt = _back(t, k)
            tol = timedelta(days=e["tolerance_days"])
            lo, hi = tgt - tol, tgt + tol
        else:
            lo = date(t.year - k, t.month, 1)
            hi = date(t.year - k, t.month, 28)
            while True:
                try:
                    hi = hi.replace(day=hi.day + 1)
                except ValueError:
                    break
        m = ds[bisect_left(ds, lo):bisect_right(ds, hi)]
        if len(m) > 1:
            raise DataError(f"{len(m)} observations match {t} moved back {k} years: {m}")
        out.append(m[0] if m else None)
    return out


def _seasonal(dates: list[date], vals: np.ndarray, freq: str, e: dict):
    """Baseline mean, deviation, dates used and years, per row, from the same period of 5 earlier years."""
    by_date = dict(zip(dates, vals))
    have = [d for d, v in zip(dates, vals) if not np.isnan(v)]
    base, dev, bdates, years = [], [], [], []
    for d, v in zip(dates, vals):
        b = same_period_dates(have, d, freq, e)
        if np.isnan(v) or any(x is None for x in b):
            base.append(np.nan), dev.append(np.nan), bdates.append(""), years.append(pd.NA)
            continue
        mean = float(np.mean([by_date[x] for x in b]))
        base.append(mean), dev.append(v - mean), bdates.append(";".join(x.isoformat() for x in b))
        years.append(len(b))
    return base, dev, bdates, pd.array(years, dtype="Int64")


def base_dates(dates: list[date], freq: str) -> list:
    """The 1-period base of each date, matched by date (A128 item 4): weekly t - 7 days;
    monthly the series' row in the previous calendar month. None when absent."""
    have = set(dates)
    if freq == "weekly":
        return [d - timedelta(days=7) if d - timedelta(days=7) in have else None for d in dates]
    by_month = {(d.year, d.month): d for d in dates}
    return [by_month.get((d.year - 1, 12) if d.month == 1 else (d.year, d.month - 1)) for d in dates]


def seasonal_series(lev: pd.DataFrame, freq: str, cfg: dict) -> pd.DataFrame:
    """Every row of one series: level, change_1, their seasonal baselines and deviations."""
    e = cfg["extremity"]
    dates = [date.fromisoformat(d) for d in lev["data_date"]]
    vals = pd.to_numeric(lev["value"].replace("", np.nan), errors="raise").astype(float).to_numpy()
    by_date = dict(zip(dates, vals))
    bases = base_dates(dates, freq)
    change = np.array([v - by_date[b] if b is not None else np.nan for v, b in zip(vals, bases)])
    lb, ld, lbd, ly = _seasonal(dates, vals, freq, e)
    cb, cd, cbd, cy = _seasonal(dates, change, freq, e)
    return pd.DataFrame({"data_date": lev["data_date"].to_numpy(), "value": vals, "seasonal_baseline": lb,
                         "seasonal_dev": ld, "baseline_dates": lbd, "baseline_years": ly,
                         "base_date": ["" if b is None else b.isoformat() for b in bases],
                         "change_1": change, "change_baseline": cb, "change_1_seasonal": cd,
                         "change_baseline_dates": cbd, "change_baseline_years": cy})


def _join(labels: list[str]) -> str:
    """Labels joined with " | " in first-seen order, each once (A22 format kept as given)."""
    out = []
    for lab in labels:
        for x in (lab or "").split(" | "):
            if x and x not in out:
                out.append(x)
    return " | ".join(out)


def _keep(label: str, carry: tuple) -> str:
    """Only the labels whose key is in config carry_labels."""
    return " | ".join(x for x in (label or "").split(" | ") if x.startswith(carry))


def compute(lev: pd.DataFrame, ser: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    e = cfg["extremity"]
    freq_of = dict(zip(ser["id"], ser["frequency"]))
    out = []
    for sid, g in lev.groupby("series_id", sort=True):
        freq = freq_of.get(sid)
        if freq not in e["windows"]:
            raise DataError(f"{sid}: frequency {freq!r} has no [extremity.windows] entry")
        w = e["windows"][freq]
        g = g.sort_values("data_date").reset_index(drop=True)
        s = seasonal_series(g, freq, cfg)
        keep = (g["available_from"] != "").to_numpy()
        own = dict(zip(g["data_date"], g["known_issue"]))
        carry = tuple(e["carry_labels"])
        base_of = dict(zip(s["data_date"], s["base_date"]))

        def carried(dates):
            return [_keep(own.get(x, ""), carry) for x in dates if x]

        lab = {
            "level": g["known_issue"].to_numpy(),
            "seasonal_dev": [_join([own[d]] + carried(bd.split(";"))) for d, bd in zip(s["data_date"], s["baseline_dates"])],
            "change_1": [_join([own[d]] + carried([b])) for d, b in zip(s["data_date"], s["base_date"])],
            "change_1_seasonal": [_join([own[d]] + carried([b]) + carried(
                [y for x in bd.split(";") if x for y in (x, base_of.get(x, ""))]))
                for d, b, bd in zip(s["data_date"], s["base_date"], s["change_baseline_dates"])],
        }
        spec = {"level": ("value", None, None, None), "seasonal_dev": ("seasonal_dev", "seasonal_baseline",
                "baseline_years", "baseline_dates"), "change_1": ("change_1", None, None, None),
                "change_1_seasonal": ("change_1_seasonal", "change_baseline", "change_baseline_years",
                                      "change_baseline_dates")}
        for measure, (col, bcol, ycol, dcol) in spec.items():
            x = s[col].to_numpy()
            for window, st in (("expanding", prior_stats(x, min_prior=w["min_prior"], decimals=e["decimals"])),
                               ("rolling", prior_stats(x, min_prior=w["rolling"], window=w["rolling"],
                                                       decimals=e["decimals"]))):
                part = pd.DataFrame({
                    "series_id": sid, "data_date": s["data_date"], "measure": measure, "window": window,
                    "value": x, "percentile": st["percentile"], "zscore": st["zscore"], "n_prior": st["n_prior"],
                    "seasonal_baseline": s[bcol] if bcol else np.nan,
                    "baseline_years": s[ycol] if ycol else pd.array([pd.NA] * len(s), dtype="Int64"),
                    "baseline_dates": s[dcol] if dcol else "",
                    "known_issue": lab[measure]})
                out.append(part[keep])
    if not out:
        return pd.DataFrame(columns=COLUMNS)
    t = pd.concat(out, ignore_index=True)
    order = {"level": 0, "seasonal_dev": 1, "change_1": 2, "change_1_seasonal": 3}
    t = t.assign(_m=t["measure"].map(order), _w=(t["window"] == "rolling").astype(int))
    t = t.sort_values(["series_id", "data_date", "_m", "_w"]).drop(columns=["_m", "_w"]).reset_index(drop=True)
    return t[COLUMNS]
