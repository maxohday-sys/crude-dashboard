"""Phase 2 (P2.1): rank-based series M1 to Mk from the Phase 1 tables.

Rank rule (A69, decided by Max): on each ICE trading day, Mk is the k-th contract by
Bloomberg expiry among the contracts whose last trading day is strictly after that day.
A contract therefore has no rank on its own last trading day; on that day M1 is the
next contract. This differs from the usual vendor front-month convention on purpose: a
signal on day t is acted on from the next ICE trading day (A57), when the expiring
contract no longer trades.

Every rank must be priced on every ICE trading day from the start date: a missing rank
(too few contracts in the table, or no price for a ranked contract) stops the build.
Nothing is filled. Ranks depend only on expiries (known in advance) and prices dated
that day, so the series for day t uses no data after t.
Built by the futures build: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import calendar

RANK_COLUMNS = ["date", "rank", "ticker", "expiry_bbg", "days_to_expiry", "px_last",
                "price_available_from", "known_issue"]


def _expiries(contracts: pd.DataFrame) -> list:
    exp = sorted(zip(contracts["expiry_bbg"], contracts["ticker"]))
    for (e1, t1), (e2, t2) in zip(exp, exp[1:]):
        if e1 == e2:
            raise DataError(f"{t1} and {t2} have the same expiry {e1}: ranks are undefined")
    return exp


def rank_series(contracts: pd.DataFrame, daily: pd.DataFrame, ice: calendar.BusinessCalendar,
                start: date, end: date, k: int) -> pd.DataFrame:
    """One row per ICE trading day from start to end and rank 1..k (A69)."""
    exp = _expiries(contracts)
    if daily.duplicated(["ticker", "date"]).any():
        raise DataError("duplicate (ticker, date) rows in the daily table")
    rows = {(t, d): (px, pa, ki) for t, d, px, pa, ki in zip(
        daily["ticker"], daily["date"], daily["px_last"], daily["price_available_from"], daily["known_issue"])}
    cols = {c: [] for c in RANK_COLUMNS}
    for d in ice.open_days(start, end):
        live = [(e, t) for e, t in exp if e > d][:k]
        if len(live) < k:
            raise DataError(f"data missing: on {d} the ticker table has fewer than {k} contracts with a "
                            f"last trading day after it ({len(live)}); extend the table")
        for rank, (e, t) in enumerate(live, start=1):
            px, pa, ki = rows.get((t, d), (None, None, None))
            if px is None or pd.isna(px):
                raise DataError(f"data missing: {t} has no price on {d}, where it is M{rank}")
            for c, v in (("date", d), ("rank", rank), ("ticker", t), ("expiry_bbg", e),
                         ("days_to_expiry", (e - d).days), ("px_last", px),
                         ("price_available_from", pa), ("known_issue", ki)):
                cols[c].append(v)
    df = pd.DataFrame(cols, columns=RANK_COLUMNS)
    df["rank"] = df["rank"].astype("int64")
    df["days_to_expiry"] = df["days_to_expiry"].astype("int64")
    df["px_last"] = df["px_last"].astype("float64")
    df["known_issue"] = df["known_issue"].astype(object)
    return df


def from_validation(res, cfg: dict) -> pd.DataFrame:
    """The rank series for a validated pull: from config full_curve_start to the pull end."""
    ice, _ = calendar.from_config(cfg)
    return rank_series(res.contracts, res.daily, ice, cfg["full_curve_start"], res.raw.as_of,
                       cfg["full_curve_months"])


def last_trading_day_check(contracts: pd.DataFrame, ranks: pd.DataFrame) -> list:
    """For each contract whose last trading day falls inside the series: (that day, the
    contract, M1 that day). Stops unless M1 is the next contract by expiry (A69)."""
    exp = _expiries(contracts)
    m1 = dict(zip(ranks.loc[ranks["rank"] == 1, "date"], ranks.loc[ranks["rank"] == 1, "ticker"]))
    out = []
    for i, (e, t) in enumerate(exp):
        if e not in m1:
            continue
        nxt = exp[i + 1][1] if i + 1 < len(exp) else None
        if m1[e] != nxt:
            raise DataError(f"on {t}'s last trading day {e} M1 is {m1[e]}, expected the next contract {nxt}")
        out.append((e, t, m1[e]))
    return out


def format_section(ranks: pd.DataFrame, checked: list, cfg: dict) -> str:
    k = cfg["full_curve_months"]
    days = ranks["date"].nunique()
    m1 = ranks[ranks["rank"] == 1]
    mk = ranks[ranks["rank"] == k]
    lab = ranks[ranks["known_issue"].notna()]
    L = [f"== Rank-based M1-M{k} (A69) ==",
         "Mk = the k-th contract by Bloomberg expiry among contracts whose last trading day is strictly "
         "after the day; a contract has no rank on its own last trading day.",
         f"{days:,} ICE trading days from {ranks['date'].min()} to {ranks['date'].max()}, {len(ranks):,} rows; "
         f"every rank priced on every day (a missing rank stops the build).",
         f"Calendar days to expiry: M1 {m1['days_to_expiry'].min()} to {m1['days_to_expiry'].max()}; "
         f"M{k} {mk['days_to_expiry'].min()} to {mk['days_to_expiry'].max()}.",
         f"Last trading days inside the series: {len(checked)}; on each, M1 is the next contract."]
    L += [f"Labelled: {r.ticker} as M{r.rank} on {r.date}: {r.known_issue}" for r in lab.itertuples()]
    return "\n".join(L)

