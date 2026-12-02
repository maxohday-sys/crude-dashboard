"""Phase 2 (P2.3): trade returns with an explicit roll rule (A67, A71).

Rolled position (A67, decided by Max): each contract c has a roll day r_c, the N-th ICE
trading day before its Bloomberg last trading day. At the close of r_c every rank moves
to the next contract together, so after the close of day s rank k holds the k-th
contract, by expiry, among the contracts whose roll day is after s. On r_c the rolled
contract must be the rank M1 contract that day (A69), otherwise the build stops.
Main series N = 5; N = 2 and N = 10 are a labelled sensitivity, never used to choose N.

Returns are log returns in percent (A71, as positioning A44): on day t the return of a
position held from the close of s (the previous ICE trading day) is
100 x ln(P_h,t / P_h,s), both prices of the same contract h, never spliced across
contracts. The chained value is the running sum from 0 on the first day.
Spreads (near rank minus far rank, in $/bbl): the two rolled legs are a fixed pair
between rolls; the daily change is (P_near,t - P_near,s) - (P_far,t - P_far,s), each leg's
own consecutive prices.
Cross-check (A67): one fixed contract per horizon h: from t's close to the close of the
h-th ICE trading day after t, in the nearest contract whose last trading day is strictly
after that exit day. Blank and flagged when the exit is after the series end or no such
contract is in the table.

Rolled returns and spreads for day t use prices up to t only. A fixed-contract return is
an outcome known only after its exit day (outcome_available_from); it is not a signal.
Built by the futures build: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import calendar

ROLLED_COLUMNS = ["n_roll", "role", "rank", "date", "ticker", "prev_date", "px_prev", "px", "ret_log_pct",
                  "chained_log_pct", "held_after_close", "price_available_from", "known_issue"]
SPREAD_COLUMNS = ["n_roll", "role", "near_rank", "far_rank", "date", "ticker_near", "ticker_far", "prev_date",
                  "chg_usd_bbl", "chained_usd_bbl", "price_available_from"]
FIXED_COLUMNS = ["date", "horizon_days", "ticker", "exit_date", "px_entry", "px_exit", "ret_log_pct",
                 "outcome_available_from", "flag"]
MAX_N = 20                 # roll days lie within 60 calendar days before expiry for N <= 20
_LOOKAHEAD_DAYS = 60
EXIT_AFTER_END = "exit after the series end"
NO_CONTRACT = "no contract with a last trading day after the exit"


def _expiries(contracts: pd.DataFrame) -> list:
    exp = sorted(zip(contracts["expiry_bbg"], contracts["ticker"]))
    if len({e for e, _ in exp}) != len(exp):
        raise DataError("two contracts with the same expiry: ranks are undefined")
    return exp


def roll_days(contracts: pd.DataFrame, ice: calendar.BusinessCalendar, n: int, end: date) -> dict:
    """ticker -> roll day (the n-th ICE trading day before expiry), for roll days on or
    before end. A contract expiring more than 60 calendar days after end rolls after end."""
    if not isinstance(n, int) or n < 1 or n > MAX_N:
        raise DataError(f"roll days before expiry must be an integer of at least 1 and at most {MAX_N}, got {n}")
    out = {}
    for e, t in _expiries(contracts):
        if e > end + timedelta(_LOOKAHEAD_DAYS):
            continue
        r = e
        for _ in range(n):
            r = ice.previous_open(r)
        if r <= end:
            out[t] = r
    return out


def _prices(daily: pd.DataFrame) -> dict:
    return {(t, d): (p, a, k) for t, d, p, a, k in zip(daily["ticker"], daily["date"], daily["px_last"],
                                                        daily["price_available_from"], daily["known_issue"])}


def rolled_series(contracts, daily, ranks, ice, n: int, k: int, start: date, end: date,
                  role: str = "main") -> pd.DataFrame:
    """Rolled outright series for ranks 1..k with roll rule N = n (A67)."""
    rd = roll_days(contracts, ice, n, end)
    exp = _expiries(contracts)
    m1 = dict(zip(ranks.loc[ranks["rank"] == 1, "date"], ranks.loc[ranks["rank"] == 1, "ticker"]))
    for t, r in sorted(rd.items(), key=lambda x: x[1]):
        if start <= r <= end and m1.get(r) != t:
            raise DataError(f"roll day {r} of {t} (N = {n}): M1 that day is {m1.get(r)}, not the rolled "
                            f"contract (A69); the roll rule is undefined")
    days = ice.open_days(start, end)
    hold = {}
    for s in days:
        live = [t for _, t in exp if not (t in rd and rd[t] <= s)][:k]
        if len(live) < k:
            raise DataError(f"data missing: after the close of {s} fewer than {k} contracts are left to hold "
                            f"(N = {n}); extend the table")
        hold[s] = live
    px = _prices(daily)
    recs = []
    for rank in range(1, k + 1):
        chained = 0.0
        for i, t in enumerate(days):
            if i == 0:
                h, s, p0 = hold[t][rank - 1], None, None
            else:
                s = days[i - 1]
                h = hold[s][rank - 1]
                if (h, s) not in px:
                    raise DataError(f"data missing: {h} has no price on {s}, held as rank {rank} (N = {n})")
                p0 = px[(h, s)][0]
            if (h, t) not in px:
                raise DataError(f"data missing: {h} has no price on {t}, held as rank {rank} (N = {n})")
            p1, pa, ki = px[(h, t)]
            ret = None if s is None else 100 * math.log(p1 / p0)
            chained += ret or 0.0
            recs.append((n, role, rank, t, h, s, p0, p1, ret, chained, hold[t][rank - 1], pa, ki))
    df = pd.DataFrame(recs, columns=ROLLED_COLUMNS)
    for c in ("px_prev", "px", "ret_log_pct", "chained_log_pct"):
        df[c] = df[c].astype("float64")
    for c in ("prev_date", "known_issue"):
        df[c] = df[c].astype(object)
    return df


def spread_series(rolled: pd.DataFrame, pairs) -> pd.DataFrame:
    """Near minus far rolled spreads in $/bbl for each (near_rank, far_rank) pair."""
    recs = []
    for (n, role), g in rolled.groupby(["n_roll", "role"], sort=True):
        legs = {k: x.reset_index(drop=True) for k, x in g.groupby("rank")}
        for near, far in pairs:
            for k in (near, far):
                if k not in legs:
                    raise DataError(f"spread M{near}-M{far}: M{k} is not in the rolled series")
            a, b = legs[near], legs[far]
            if not (a["date"].equals(b["date"]) and a["prev_date"].equals(b["prev_date"])):
                raise DataError(f"spread M{near}-M{far} (N = {n}): legs are not on the same days")
            chained = 0.0
            for x, y in zip(a.itertuples(), b.itertuples()):
                chg = None if x.prev_date is None or pd.isna(x.prev_date) else (
                    (x.px - x.px_prev) - (y.px - y.px_prev))
                chained += chg or 0.0
                recs.append((n, role, near, far, x.date, x.ticker, y.ticker, x.prev_date, chg, chained,
                             x.price_available_from))
    df = pd.DataFrame(recs, columns=SPREAD_COLUMNS)
    for c in ("chg_usd_bbl", "chained_usd_bbl"):
        df[c] = df[c].astype("float64")
    df["prev_date"] = df["prev_date"].astype(object)
    return df


def fixed_returns(contracts, daily, ice, horizons, start: date, end: date) -> pd.DataFrame:
    """One fixed contract per entry day and horizon (cross-check, A67)."""
    exp = _expiries(contracts)
    px = _prices(daily)
    first = daily.groupby("ticker")["date"].min().to_dict()
    days = ice.open_days(start, end)
    recs = []
    for i, t in enumerate(days):
        for h in horizons:
            r = dict.fromkeys(FIXED_COLUMNS)
            r.update(date=t, horizon_days=h)
            if i + h >= len(days):
                r["flag"] = EXIT_AFTER_END
                recs.append(r)
                continue
            x = days[i + h]
            r["exit_date"] = x
            c = next((tk for e, tk in exp if e > x), None)
            if c is None:
                r["flag"] = NO_CONTRACT
                recs.append(r)
                continue
            missing = [d for d in (t, x) if (c, d) not in px]
            if missing:
                d = missing[0]
                if c in first and d >= first[c]:
                    raise DataError(f"data missing: {c} has no price on {d} (fixed-contract return, {h} days)")
                r["flag"] = f"no price for {c} on {d}: before its history window"
                recs.append(r)
                continue
            p0, p1 = px[(c, t)][0], px[(c, x)][0]
            r.update(ticker=c, px_entry=p0, px_exit=p1, ret_log_pct=100 * math.log(p1 / p0),
                     outcome_available_from=ice.next_open(x))
            recs.append(r)
    df = pd.DataFrame(recs, columns=FIXED_COLUMNS)
    df["horizon_days"] = df["horizon_days"].astype("int64")
    for c in ("px_entry", "px_exit", "ret_log_pct"):
        df[c] = df[c].astype("float64")
    for c in ("ticker", "exit_date", "outcome_available_from", "flag"):
        df[c] = df[c].astype(object)
    return df


@dataclass
class Returns:
    rolled: pd.DataFrame
    spreads: pd.DataFrame
    fixed: pd.DataFrame
    roll_counts: dict  # N -> roll days inside the series


def build_all(contracts, daily, ranks, ice, cfg: dict, end: date) -> Returns:
    rc = cfg["returns"]
    start, k = cfg["full_curve_start"], cfg["full_curve_months"]
    main = rc["roll_days_before_expiry"]
    ns = sorted({main, *rc["sensitivity_roll_days"]})
    rolled = pd.concat([rolled_series(contracts, daily, ranks, ice, n, k, start, end,
                                      "main" if n == main else "sensitivity") for n in ns], ignore_index=True)
    spreads = spread_series(rolled, [tuple(p) for p in rc["spread_pairs"]])
    fixed = fixed_returns(contracts, daily, ice, rc["fixed_horizons"], start, end)
    counts = {n: sum(start <= d <= end for d in roll_days(contracts, ice, n, end).values()) for n in ns}
    return Returns(rolled, spreads, fixed, counts)


def from_validation(res, ranks: pd.DataFrame, cfg: dict) -> Returns:
    ice, _ = calendar.from_config(cfg)
    return build_all(res.contracts, res.daily, ranks, ice, cfg, res.raw.as_of)


def format_section(out: Returns, cfg: dict) -> str:
    rc = cfg["returns"]
    L = ["== Trade returns (A67, A71) ==",
         "Units: log returns in percent, 100 x ln(P_t / P_t-1) inside one contract, chained by summing; "
         "spreads near minus far in $/bbl.",
         f"Roll: all ranks at the close of the N-th ICE trading day before the rank-M1 contract's last trading "
         f"day. Main N = {rc['roll_days_before_expiry']}; sensitivity N = "
         f"{', '.join(map(str, rc['sensitivity_roll_days']))} (labelled, never used to choose N).",
         "N   role         rolls  M1 chained to the pull end (log %)"]
    for n, g in out.rolled.groupby("n_roll"):
        m1 = g[g["rank"] == 1]
        L.append(f"{n:<3d} {g['role'].iloc[0]:12s} {out.roll_counts[n]:5d}  {m1['chained_log_pct'].iloc[-1]:.3f}")
    f = out.fixed
    L += [f"Spreads: {', '.join(f'M{a}-M{b}' for a, b in rc['spread_pairs']) or 'none'}; "
          f"{len(out.spreads):,} rows.",
          f"Fixed-contract cross-check, horizons {', '.join(map(str, rc['fixed_horizons']))} ICE trading days: "
          f"{f['ret_log_pct'].notna().sum():,} returns, {f['ret_log_pct'].isna().sum():,} blank ("
          + ", ".join(f"{k}: {v}" for k, v in f['flag'].value_counts().items()) + ")."]
    return "\n".join(L)
