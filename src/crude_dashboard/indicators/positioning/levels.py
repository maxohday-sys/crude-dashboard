"""Phase 2: FutOnly levels, % of OI and k-week changes. Data only, no statistics.

A k-week change at t compares t with the row whose week-Monday is exactly 7k days
before t's week-Monday. If that row does not exist the change is blank, never a
longer change. Only earlier rows are read, so nothing looks ahead.
"""
from __future__ import annotations

from datetime import date, timedelta
from fnmatch import fnmatch

import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.output import STATUS_MISSING, STATUS_OK, IndicatorOutput
from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.positioning.loader import CATEGORY_SIDES, load_config

HORIZONS = (1, 2, 3, 4, 8, 13, 26, 52)
CONTRACT_MEASURES = ["open_interest"] + [
    f"{cat}_{side}" for cat, sides in CATEGORY_SIDES.items() for side in (*sides, "net")
]
PCT_MEASURES = ["pct_oi_" + m for m in CONTRACT_MEASURES[1:]]  # percent of OI, 0-100 (A17)

# Source labels follow the spec's category wording (A23).
SOURCE_PREFIX = "ICE Futures Europe COT, Brent, FutOnly"
CATEGORY_LABELS = {
    "prod_merc": "Prod/Merc",
    "swap": "Swap",
    "m_money": "Managed Money",
    "other_rept": "Other",
    "nonrept": "Non-Reportable",
}


def _check_ascending(dates):
    for prev, cur in zip(dates, dates[1:]):
        if cur <= prev:
            raise ValueError(f"as-of dates must be strictly ascending: {prev} then {cur}")


def compute_levels(futonly: pd.DataFrame) -> pd.DataFrame:
    """Long, short, spread, net (long - short) and % of OI per category."""
    _check_ascending(list(futonly["as_of_date"]))
    oi = futonly["open_interest"]
    if (oi <= 0).any():
        bad = list(futonly.loc[oi <= 0, "as_of_date"])
        raise DataError(f"open_interest must be > 0, not on {bad}")

    cols = {
        "as_of_date": list(futonly["as_of_date"]),
        "available_from": list(futonly["available_from"]),
    }
    for m in CONTRACT_MEASURES:
        if m.endswith("_net"):
            cat = m[: -len("_net")]
            cols[m] = cols[f"{cat}_long"] - cols[f"{cat}_short"]
        else:
            cols[m] = pd.array(futonly[m], dtype="Int64")
    oi_f = cols["open_interest"].astype("float64")
    for m in CONTRACT_MEASURES[1:]:
        cols["pct_oi_" + m] = 100.0 * cols[m].astype("float64") / oi_f
    return pd.DataFrame(cols)


def week_monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _base_positions(dates, k):
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    mondays = [week_monday(d) for d in dates]
    if len(set(mondays)) != len(mondays):
        raise ValueError("more than one row in the same week")
    pos = {m: i for i, m in enumerate(mondays)}
    return [pos.get(m - timedelta(days=7 * k)) for m in mondays]


def find_base_dates(dates: list, k: int) -> list:
    """For each date, the as-of date exactly k weeks earlier by week-Monday, or None."""
    return [None if p is None else dates[p] for p in _base_positions(dates, k)]


def compute_changes(lv: pd.DataFrame, horizons=HORIZONS) -> pd.DataFrame:
    """k-week changes of every level: contracts (Int64) and % of OI in percentage points."""
    lv = lv.reset_index(drop=True)
    dates = list(lv["as_of_date"])
    _check_ascending(dates)
    cols = {"as_of_date": dates, "available_from": list(lv["available_from"])}
    for k in horizons:
        pos = _base_positions(dates, k)
        missing = pd.Series([p is None for p in pos])
        taker = [0 if p is None else p for p in pos]
        cols[f"base_date_{k}w"] = [None if p is None else dates[p] for p in pos]
        cols[f"span_days_{k}w"] = pd.array(
            [pd.NA if p is None else (d - dates[p]).days for d, p in zip(dates, pos)], dtype="Int64")
        for m in CONTRACT_MEASURES + PCT_MEASURES:
            base = lv[m].iloc[taker].reset_index(drop=True).mask(missing)
            cols[f"chg_{k}w_{m}"] = lv[m] - base
    return pd.DataFrame(cols)


def issue_affects(issue: dict, measure: str) -> bool:
    return any(fnmatch(measure, pattern) for pattern in issue["affects"])


def issue_label(issue: dict) -> str:
    return f"{issue['id']} ({issue['date']}): {issue['note']}; affects {', '.join(issue['affects'])}"


def _row_spans(issue_date: date, as_of: date, base_dates) -> bool:
    """Issue date is this row, or lies inside one of its change windows (base, as_of]."""
    return as_of == issue_date or any(
        b is not None and not pd.isna(b) and b < issue_date <= as_of for b in base_dates)


def row_issues(row, cfg, horizons=HORIZONS):
    bases = [row[f"base_date_{k}w"] for k in horizons]
    return [i for i in cfg.get("known_issues", []) if _row_spans(i["date"], row["as_of_date"], bases)]


def build_table(futonly: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Full-history table: levels, then changes, then the known_issue label."""
    cfg = cfg or load_config()
    lv = compute_levels(futonly)
    ch = compute_changes(lv)
    table = pd.concat([lv, ch.iloc[:, 2:]], axis=1)
    labels = []
    for _, row in table.iterrows():
        issues = row_issues(row, cfg)
        labels.append(" | ".join(issue_label(i) for i in issues) if issues else None)
    table["known_issue"] = pd.Series(labels, dtype="object")
    return table


def _plain(x):
    """Python int/float, or None for a blank. Never NaN."""
    if x is None or pd.isna(x):
        return None
    return float(x) if isinstance(x, float) else int(x)


def _source(measure: str) -> str:
    base = measure.removeprefix("pct_oi_")
    if base == "open_interest":
        return f"{SOURCE_PREFIX}, Open Interest"
    cat = next(c for c in CATEGORY_LABELS if base.startswith(c + "_"))
    return f"{SOURCE_PREFIX}, {CATEGORY_LABELS[cat]}"


def window_kwargs(cfg: dict, window: str) -> dict:
    """prior_stats arguments for "expanding" or "rolling<rolling_window>" (A25)."""
    pc = cfg["percentiles"]
    if window == "expanding":
        return {"min_prior": pc["min_prior"], "decimals": pc["tie_decimals"]}
    if window == f"rolling{pc['rolling_window']}":
        return {"window": pc["rolling_window"], "decimals": pc["tie_decimals"]}
    raise ValueError(f"unknown percentile window {window!r}: expected 'expanding' or "
                     f"'rolling{pc['rolling_window']}'")


def level_stats(table: pd.DataFrame, measure: str, i: int, cfg: dict, window: str) -> dict:
    """Percentile and n_prior of the level at row i, from rows up to i only (A25)."""
    st = prior_stats(table[measure].iloc[: i + 1], **window_kwargs(cfg, window)).iloc[-1]
    pct = st["percentile"]
    return {"percentile": None if pd.isna(pct) else float(pct), "n_prior": int(st["n_prior"])}


def row_index(table: pd.DataFrame, as_of: date | None) -> int:
    """Position of the as-of row (default: the latest row) in a 0..n-1 indexed table."""
    if as_of is None:
        return len(table) - 1
    match = table.index[table["as_of_date"] == as_of]
    if match.empty:
        raise KeyError(as_of)
    return int(match[0])


def indicator_output(table: pd.DataFrame, measure: str, as_of: date | None = None,
                     cfg: dict | None = None, window: str = "expanding") -> IndicatorOutput:
    """Standard output for one measure at one as-of date (default: latest row).

    percentile is the level's percentile in `window`: "expanding" (default, A9) or
    "rolling<rolling_window>".
    """
    if measure not in CONTRACT_MEASURES + PCT_MEASURES:
        raise KeyError(measure)
    cfg = cfg or load_config()
    window_kwargs(cfg, window)  # an unknown window fails before any work
    table = table.reset_index(drop=True)
    i = row_index(table, as_of)
    row = table.iloc[i]
    # percentile of the level in the chosen window; only rows before i are used (A25)
    pct_rank = level_stats(table, measure, i, cfg, window)["percentile"]
    value = _plain(row[measure])
    pct = measure.startswith("pct_oi_")
    if pct and value is not None:
        value = float(value)
    change = _plain(row[f"chg_1w_{measure}"])
    if pct and change is not None:
        change = float(change)
    issues = [i for i in row_issues(row, cfg) if issue_affects(i, measure)]
    return IndicatorOutput(
        name=f"positioning.{measure}",
        value=value,
        percentile=pct_rank,
        change_since_last_period=change,
        flag=" | ".join(issue_label(i) for i in issues) if issues else None,
        source=_source(measure),
        as_of_date=row["as_of_date"],
        available_from=row["available_from"],
        frequency=cfg["frequency"],
        status=STATUS_OK if value is not None else STATUS_MISSING,
    )
