"""Phase 5: analog episodes for one week. Descriptive only.

For as-of date t, a past week matches when both of its own point-in-time expanding
percentiles (A25) are within `band` of t's: the level of managed-money net % of OI
and its 13-week change. Matching weeks form episodes: a match more than `gap_weeks`
after the previous matching week (by week-Monday) starts a new one. Each episode is
represented by its first matching week, whose forward k-week log return (entry rule
A32) is the outcome.

No look-ahead: only rows up to t and prices up to t - `price_lag_days` are read.
An episode counts for horizon k only if its scheduled exit Monday (available_from +
7k days) plus the entry cap plus `price_lag_days` is on or before t. This uses dates
only, so it never depends on which prices exist; an eligible episode with a blank
return is excluded and counted. Statistics need at least `min_nonoverlap`
non-overlapping episodes, else "insufficient evidence". Sensitivity bands are
reported and labelled, never used to choose the band. Tables only (A36).
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.positioning import levels, loader, outcomes

PRIMARY, SENSITIVITY = "primary", "sensitivity"
CAVEAT = ("in-sample caveat: the 13-week change in net % of OI (chg_13w_pct_oi_m_money_net) "
          "was already compared with forward returns in Phase 4")
ALL_INSUFFICIENT = "every horizon is insufficient evidence for this band"
SENSITIVITY_NOTE = "sensitivity only: never used to choose the band"
DATA_MISSING = "data missing"

SUMMARY_COLUMNS = ["as_of_date", "available_from", "run", "band", "horizon", "status", "pct_level",
                   "pct_change", "n_matching_weeks", "n_episodes", "n_eligible", "n_blank_return", "n",
                   "n_nonoverlap", "median_pct", "mean_pct", "q25_pct", "q75_pct", "share_positive", "note"]
STAT_COLUMNS = ["median_pct", "mean_pct", "q25_pct", "q75_pct", "share_positive"]
COUNT_COLUMNS = ["n_matching_weeks", "n_episodes", "n_eligible", "n_blank_return", "n", "n_nonoverlap"]


def episode_columns(horizons) -> list:
    cols = ["as_of_date", "run", "band", "episode", "first_week", "last_week", "n_weeks",
            "pct_level", "pct_change", "entry_date", "entry_price"]
    for k in horizons:
        cols += [f"eligible_{k}w", f"exit_date_{k}w", f"ret_pct_{k}w", f"nonoverlap_{k}w"]
    return cols + ["known_issue"]


EPISODE_COLUMNS = episode_columns(loader.load_config()["analogs"]["horizons"])


def match_weeks(p_level, p_change, today: int, band: float, decimals: int) -> np.ndarray:
    """Indexes of rows before `today` whose two percentiles are both within band (inclusive)."""
    lv, ch = np.asarray(p_level[:today], float), np.asarray(p_change[:today], float)
    dl = np.round(np.abs(lv - p_level[today]), decimals)
    dc = np.round(np.abs(ch - p_change[today]), decimals)
    b = round(band, decimals)
    ok = ~np.isnan(dl) & ~np.isnan(dc) & (dl <= b) & (dc <= b)
    return np.flatnonzero(ok)


def group_episodes(mondays, matches, gap_weeks: int) -> list:
    """Episodes of matching rows: a new one when the previous match is > gap_weeks earlier."""
    eps = []
    for i in matches:
        if eps and (mondays[i] - mondays[eps[-1]["last"]]).days <= 7 * gap_weeks:
            eps[-1]["last"] = i
            eps[-1]["n_weeks"] += 1
        else:
            eps.append({"first": i, "last": i, "n_weeks": 1})
    return eps


def is_eligible(available_from: date, k: int, as_of: date, cap_days: int, lag_days: int) -> bool:
    """Scheduled exit Monday + entry cap + price lag on or before as_of (dates only)."""
    return available_from + timedelta(days=7 * k + cap_days + lag_days) <= as_of


def nonoverlap_select(mondays, k: int) -> list:
    """Greedy, earliest first: True for the observations kept (as outcomes.nonoverlap_count)."""
    chosen, last = [], None
    for m in mondays:
        take = last is None or (m - last).days >= 7 * k
        chosen.append(take)
        if take:
            last = m
    return chosen


def describe(ret_pct) -> dict:
    v = np.asarray(ret_pct, float)
    return {"median_pct": float(np.median(v)), "mean_pct": float(v.mean()),
            "q25_pct": float(np.quantile(v, 0.25)), "q75_pct": float(np.quantile(v, 0.75)),
            "share_positive": float((v > 0).mean())}


def _bands(cfg):
    a = cfg["analogs"]
    return [(PRIMARY, a["band"])] + [(SENSITIVITY, b) for b in a["sensitivity_bands"]]


def analogs_from_percentiles(weeks: pd.DataFrame, p_level, p_change, prices: pd.DataFrame,
                             as_of: date, cfg: dict | None = None):
    """(summary, episodes) for as_of, from weeks (as_of_date, available_from, known_issue)
    and their point-in-time percentiles."""
    cfg = cfg or loader.load_config()
    a = cfg["analogs"]
    cap, lag, horizons = cfg["outcomes"]["entry_cap_days"], a["price_lag_days"], a["horizons"]
    decimals = cfg["percentiles"]["tie_decimals"]

    keep = (weeks["as_of_date"] <= as_of).to_numpy()
    weeks = weeks[keep].reset_index(drop=True)
    p_level, p_change = np.asarray(p_level, float)[keep], np.asarray(p_change, float)[keep]
    if not len(weeks) or weeks["as_of_date"].iloc[-1] != as_of:
        raise ValueError(f"no positioning row with as-of date {as_of}")
    prices = prices[prices["date"] <= as_of - timedelta(days=lag)].reset_index(drop=True)
    pt = outcomes.price_table(weeks[["as_of_date", "available_from"]], prices, horizons, cap)

    today = len(weeks) - 1
    mondays = [levels.week_monday(d) for d in weeks["as_of_date"]]
    avail = list(weeks["available_from"])
    missing = math.isnan(p_level[today]) or math.isnan(p_change[today])
    base = {"as_of_date": as_of, "available_from": avail[today],
            "pct_level": p_level[today], "pct_change": p_change[today]}

    summary, episodes = [], []
    for run, band in _bands(cfg):
        eps = [] if missing else group_episodes(
            mondays, match_weeks(p_level, p_change, today, band, decimals), a["gap_weeks"])
        rows = [{"as_of_date": as_of, "run": run, "band": band, "episode": n + 1,
                 "first_week": weeks["as_of_date"][e["first"]], "last_week": weeks["as_of_date"][e["last"]],
                 "n_weeks": e["n_weeks"], "pct_level": p_level[e["first"]], "pct_change": p_change[e["first"]],
                 "entry_date": pt["entry_date"][e["first"]], "entry_price": pt["entry_price"][e["first"]],
                 "known_issue": weeks["known_issue"][e["first"]]} for n, e in enumerate(eps)]
        stats = []
        for k in horizons:
            elig = [is_eligible(avail[e["first"]], k, as_of, cap, lag) for e in eps]
            ret = [100 * pt[f"fwd_ret_{k}w"][e["first"]] if ok else math.nan for e, ok in zip(eps, elig)]
            have = [not math.isnan(r) for r in ret]
            chosen = nonoverlap_select([mondays[e["first"]] for e, h in zip(eps, have) if h], k)
            picked = iter(chosen)
            for row, e, ok, r, h in zip(rows, eps, elig, ret, have):
                row[f"eligible_{k}w"] = ok
                row[f"exit_date_{k}w"] = pt[f"fwd_exit_date_{k}w"][e["first"]] if h else None
                row[f"ret_pct_{k}w"] = r
                row[f"nonoverlap_{k}w"] = next(picked) if h else pd.NA
            vals = [r for r, h in zip(ret, have) if h]
            n_no = sum(chosen)
            stats.append({"horizon": k, "n_eligible": sum(elig), "n_blank_return": sum(elig) - len(vals),
                          "n": len(vals), "n_nonoverlap": n_no,
                          "sufficient": n_no >= a["min_nonoverlap"], "vals": vals})
        all_insufficient = not any(s["sufficient"] for s in stats)
        for s in stats:
            row = {**base, "run": run, "band": band, "horizon": s["horizon"],
                   **{c: math.nan for c in STAT_COLUMNS}}
            notes = []
            if missing:
                row["status"] = DATA_MISSING
                row.update({c: pd.NA for c in COUNT_COLUMNS})
                notes.append("data missing: a percentile for this week is blank")
            else:
                row["status"] = "ok"
                row.update(n_matching_weeks=sum(e["n_weeks"] for e in eps), n_episodes=len(eps),
                           **{c: s[c] for c in ("n_eligible", "n_blank_return", "n", "n_nonoverlap")})
                if s["sufficient"]:
                    row.update(describe(s["vals"]))
                else:
                    notes.append(outcomes.INSUFFICIENT)
                if all_insufficient:
                    notes.append(ALL_INSUFFICIENT)
            if run == SENSITIVITY:
                notes.append(SENSITIVITY_NOTE)
            notes.append(CAVEAT)
            row["note"] = "; ".join(notes)
            summary.append(row)
        episodes += rows

    summary = pd.DataFrame(summary, columns=SUMMARY_COLUMNS)
    for c in COUNT_COLUMNS:
        summary[c] = pd.array(summary[c], dtype="Int64")
    for c in ("band", "pct_level", "pct_change", *STAT_COLUMNS):
        summary[c] = summary[c].astype("float64")
    summary["horizon"] = summary["horizon"].astype("int64")
    return summary, _episode_frame(episodes, horizons)


def _episode_frame(rows, horizons) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=episode_columns(horizons))
    df["band"] = df["band"].astype("float64")
    df["episode"] = df["episode"].astype("int64")
    df["n_weeks"] = df["n_weeks"].astype("int64")
    for c in ("pct_level", "pct_change", "entry_price"):
        df[c] = df[c].astype("float64")
    for c in ("as_of_date", "run", "first_week", "last_week", "entry_date", "known_issue"):
        df[c] = df[c].astype("object")
    for k in horizons:
        df[f"eligible_{k}w"] = df[f"eligible_{k}w"].astype("bool")
        df[f"exit_date_{k}w"] = df[f"exit_date_{k}w"].astype("object")
        df[f"ret_pct_{k}w"] = df[f"ret_pct_{k}w"].astype("float64")
        df[f"nonoverlap_{k}w"] = pd.array(df[f"nonoverlap_{k}w"], dtype="boolean")
    return df


def _labels(table: pd.DataFrame, cfg: dict, measure: str) -> list:
    """known_issue labels for `measure` (as the Phase 3 table), or the table's own column."""
    if all(f"base_date_{k}w" in table for k in levels.HORIZONS):
        out = []
        for _, row in table.iterrows():
            issues = [i for i in levels.row_issues(row, cfg) if levels.issue_affects(i, measure)]
            out.append(" | ".join(levels.issue_label(i) for i in issues) or None)
        return out
    return list(table["known_issue"])


def analogs(table: pd.DataFrame, prices: pd.DataFrame, as_of: date, cfg: dict | None = None):
    """(summary, episodes) for as_of; percentiles recomputed from rows up to as_of only."""
    cfg = cfg or loader.load_config()
    a, pc = cfg["analogs"], cfg["percentiles"]
    table = table[table["as_of_date"] <= as_of].reset_index(drop=True)
    pct = [prior_stats(table[a[c]], min_prior=pc["min_prior"], decimals=pc["tie_decimals"])["percentile"]
           .to_numpy() for c in ("level", "change")]
    weeks = pd.DataFrame({"as_of_date": table["as_of_date"], "available_from": table["available_from"],
                          "known_issue": _labels(table, cfg, a["level"])})
    return analogs_from_percentiles(weeks, pct[0], pct[1], prices, as_of, cfg)


def latest(table: pd.DataFrame, prices: pd.DataFrame, cfg: dict | None = None):
    """(summary, episodes) for the last row of the table."""
    return analogs(table, prices, table["as_of_date"].iloc[-1], cfg)
