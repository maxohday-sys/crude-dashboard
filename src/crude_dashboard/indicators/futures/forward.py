"""Phase 4 series: rolled spreads, butterflies, the residual (P4.1) and forward values (P4.2).

P4.1 (A88 item 6, A96, A97): weighted rolled series from the rolled M1-M12 legs (P2.3, main
roll rule N = 5): spreads near minus far, weights (1, -1); butterflies M_a - 2 x M_b +
M_c, weights (1, -2, 1). The daily change is the sum over legs of weight x (the leg's
price today - the same contract's price on the previous ICE trading day), so a change
never splices two contracts; the legs are a fixed set between rolls; the chained value is
the running sum from 0 on the first day. A day is flagged unchanged when any price it uses
(today's or the previous day's settlement of a leg) is flagged unchanged (A56).

The rolled relative-value residual y - b x (A97): b is fixed at its value on the signal
day (the P3.7 prior fit), so it is not one daily series; residual_change gives its change
between two days from the chained rolled y and x spreads, and residual_weights the sum of
absolute leg weights for costs (y = Ma - Mb, x = Mb - Mc: Ma - (1 + b) Mb + b Mc).

P4.2 (A95 D11, A96): for each signal day t and horizon h, entry at the settlement of t+1
(the next ICE trading day of the series) and exit h ICE trading days after entry; the
forward value is the chained value at exit minus at entry, on the rolled series (log %
for the rolled M1, $/bbl and % of the rank-based M1 entry price for spreads and
butterflies, D4). Blank when the exit is after the series end. rolls_in_window counts roll
closes strictly between entry and exit; unchanged_in_window is set when a price used on a
day in (entry, exit] is flagged unchanged (D12); px_held_entry is the entry-day price of
the M1 contract held after the entry close (the outright cost base, A96). A forward value
is an outcome, known only from outcome_available_from; it is never a signal.
Built by the futures build: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from crude_dashboard.core.errors import DataError

SERIES_COLUMNS = ["series", "kind", "date", "tickers", "prev_date", "chg_usd_bbl", "chained_usd_bbl", "unchanged",
                  "roll_after_close", "price_available_from"]


def spread_label(near: int, far: int) -> str:
    return f"M{near}-M{far}"


def fly_label(a: int, b: int, c: int) -> str:
    return f"M{a}-2M{b}+M{c}"


def _main(rolled: pd.DataFrame, n_roll: int) -> dict:
    r = rolled[rolled["n_roll"] == n_roll]
    if r.empty:
        raise DataError(f"Phase 4 series: no rolled series with N = {n_roll}")
    return {k: g.reset_index(drop=True) for k, g in r.groupby("rank")}


def _unchanged_set(daily: pd.DataFrame) -> set:
    u = daily[daily["px_unchanged"].astype(bool)]
    return set(zip(u["ticker"], u["date"]))


def _leg_unchanged(g: pd.DataFrame, unch: set) -> np.ndarray:
    return np.array([(t, d) in unch or (p is not None and not pd.isna(p) and (t, p) in unch)
                     for t, d, p in zip(g["ticker"], g["date"], g["prev_date"])], dtype=bool)


def weighted_series(legs_by_rank: dict, unch: set, name: str, kind: str, legs) -> pd.DataFrame:
    """One weighted rolled series; legs = [(rank, weight), ...]."""
    for k, _ in legs:
        if k not in legs_by_rank:
            raise DataError(f"{name}: M{k} is not in the rolled series")
    gs = [legs_by_rank[k] for k, _ in legs]
    base = gs[0]
    for g in gs[1:]:
        if not (g["date"].equals(base["date"]) and g["prev_date"].equals(base["prev_date"])):
            raise DataError(f"{name}: legs are not on the same days")
    chg = sum(w * (g["px"].to_numpy() - g["px_prev"].to_numpy()) for (_, w), g in zip(legs, gs))
    first = base["prev_date"].isna().to_numpy()
    chg = np.where(first, np.nan, chg)
    if np.isnan(chg[~first]).any():
        raise DataError(f"{name}: a blank price inside the series")
    chained = np.cumsum(np.where(first, 0.0, chg))
    unchanged = np.logical_or.reduce([_leg_unchanged(g, unch) for g in gs])
    roll = np.logical_or.reduce([(g["held_after_close"] != g["ticker"]).to_numpy() for g in gs])
    out = pd.DataFrame({
        "series": name, "kind": kind, "date": base["date"].tolist(),
        "tickers": ["/".join(x) for x in zip(*[g["ticker"].tolist() for g in gs])],
        "prev_date": base["prev_date"].astype(object).tolist(), "chg_usd_bbl": chg.astype("float64"),
        "chained_usd_bbl": chained.astype("float64"), "unchanged": unchanged, "roll_after_close": roll,
        "price_available_from": base["price_available_from"].tolist()})
    return out[SERIES_COLUMNS]


def phase4_series(rolled: pd.DataFrame, daily: pd.DataFrame, n_roll: int, spreads, flies) -> pd.DataFrame:
    """The P4.1 series: spreads (near, far) then butterflies (a, b, c), series-major."""
    by = _main(rolled, n_roll)
    unch = _unchanged_set(daily)
    parts = [weighted_series(by, unch, spread_label(a, b), "spread", [(a, 1), (b, -1)]) for a, b in spreads]
    parts += [weighted_series(by, unch, fly_label(a, b, c), "butterfly", [(a, 1), (b, -2), (c, 1)])
              for a, b, c in flies]
    if not parts:
        return pd.DataFrame(columns=SERIES_COLUMNS)
    return pd.concat(parts, ignore_index=True)


def residual_change(y_chained, x_chained, b: float, i: int, j: int) -> float:
    """Change of the rolled residual y - b x from day i to day j, b fixed (A97)."""
    y, x = np.asarray(y_chained, dtype="float64"), np.asarray(x_chained, dtype="float64")
    if len(y) != len(x):
        raise DataError("rolled residual: the y and x series have different lengths")
    return float((y[j] - y[i]) - b * (x[j] - x[i]))


def residual_weights(b: float) -> float:
    """Sum of absolute leg weights of Ma - (1 + b) Mb + b Mc."""
    return 1 + abs(1 + b) + abs(b)


FORWARD_COLUMNS = ["date", "series", "unit", "horizon_days", "entry_date", "exit_date", "fwd", "px_m1_entry",
                   "px_held_entry", "fwd_pct_m1", "rolls_in_window", "unchanged_in_window", "abs_weight", "outcome_available_from"]
UNIT_LOG = "log_pct"
UNIT_USD = "usd_bbl"


def target_series(rolled: pd.DataFrame, daily: pd.DataFrame, n_roll: int, spreads, flies) -> dict:
    """name -> (unit, sum of |leg weights|, per-day frame with date, chained, unchanged,
    roll_after_close, price_available_from). The outright is rolled M1 (log %, A71)."""
    by = _main(rolled, n_roll)
    if 1 not in by:
        raise DataError("Phase 4 targets: M1 is not in the rolled series")
    unch = _unchanged_set(daily)
    m1 = by[1]
    price = dict(zip(zip(daily["ticker"], daily["date"]), daily["px_last"]))
    held_px = [price.get((h, d), np.nan) for h, d in zip(m1["held_after_close"], m1["date"])]
    out = {"M1": (UNIT_LOG, 1, pd.DataFrame({
        "px_held": np.asarray(held_px, dtype="float64"),
        "date": m1["date"], "chained": m1["chained_log_pct"].astype("float64"),
        "unchanged": _leg_unchanged(m1, unch), "roll_after_close": (m1["held_after_close"] != m1["ticker"]).to_numpy(),
        "price_available_from": m1["price_available_from"]}))}
    s = phase4_series(rolled, daily, n_roll, spreads, flies)
    for name, g in s.groupby("series", sort=False):
        w = 2 if g["kind"].iloc[0] == "spread" else 4
        f = g.rename(columns={"chained_usd_bbl": "chained"})[
            ["date", "chained", "unchanged", "roll_after_close", "price_available_from"]].reset_index(drop=True)
        f["px_held"] = np.nan  # spreads are scaled by the rank-based M1 (D4)
        out[name] = (UNIT_USD, w, f)
    return out


def forward_table(targets: dict, ranks: pd.DataFrame, horizons) -> pd.DataFrame:
    """One row per (signal day, series, horizon), date-major. Entry t+1, exit entry + h."""
    m1 = ranks[ranks["rank"] == 1].set_index("date")["px_last"]
    blocks = []
    for s_order, (name, (unit, absw, g)) in enumerate(targets.items()):
        days = g["date"].tolist()
        if days != sorted(m1.index):
            raise DataError(f"forward values {name}: its days differ from the rank series days")
        n = len(days)
        ch = g["chained"].to_numpy()
        roll_cum = np.cumsum(g["roll_after_close"].to_numpy().astype(int))
        unch_cum = np.cumsum(g["unchanged"].to_numpy().astype(int))
        avail = g["price_available_from"].tolist()
        px = m1.reindex(days).to_numpy(dtype="float64")
        ph = g["px_held"].to_numpy(dtype="float64")
        for h_order, h in enumerate(horizons):
            i = np.arange(n)
            e, x = i + 1, i + 1 + h
            ok = x < n
            ee, xx = np.where(ok, e, 0), np.where(ok, x, 0)
            fwd = np.where(ok, ch[xx] - ch[ee], np.nan)
            pe = np.where(ok, px[ee], np.nan)
            phe = np.where(ok, ph[ee], np.nan)
            if unit == UNIT_LOG and ok.any() and (np.isnan(phe[ok]).any() or (phe[ok] <= 0).any()):
                raise DataError(f"data missing: no positive price of the held contract on an entry day ({name})")
            if ok.any() and (np.isnan(pe[ok]).any() or (pe[ok] <= 0).any()):
                raise DataError(f"data missing: no positive M1 price on an entry day ({name})")
            t = pd.DataFrame({
                "date": days, "series": name, "unit": unit, "horizon_days": int(h),
                "entry_date": [days[k] if o else None for k, o in zip(ee, ok)],
                "exit_date": [days[k] if o else None for k, o in zip(xx, ok)],
                "fwd": fwd, "px_m1_entry": pe, "px_held_entry": phe,
                "fwd_pct_m1": 100 * fwd / pe if unit == UNIT_USD else np.full(n, np.nan),
                # rolls at the close of a day strictly between entry and exit
                "rolls_in_window": pd.array(np.where(ok, roll_cum[np.maximum(xx - 1, 0)] - roll_cum[ee], 0),
                                            dtype="Int64"),
                # a price used on a day in (entry, exit] is flagged unchanged
                "unchanged_in_window": np.where(ok, unch_cum[xx] - unch_cum[ee] > 0, False),
                "abs_weight": absw,
                "outcome_available_from": [avail[k] if o else None for k, o in zip(xx, ok)]})
            t.loc[~ok, "rolls_in_window"] = pd.NA
            t["unchanged_in_window"] = t["unchanged_in_window"].astype(object).where(ok, None)
            t["_row"], t["_series"] = range(n), s_order * len(horizons) + h_order
            blocks.append(t)
    out = pd.concat(blocks, ignore_index=True).sort_values(["_row", "_series"], kind="stable")
    out = out.drop(columns=["_row", "_series"])[FORWARD_COLUMNS].reset_index(drop=True)
    out["horizon_days"] = out["horizon_days"].astype("int64")
    for c in ("entry_date", "exit_date", "outcome_available_from"):
        out[c] = out[c].astype(object)
    return out
