"""P4.3 evaluation engine (A95, A96, A99): the statistics the Phase 4 evidence rule needs.

Pure functions on one hypothesis's sample, in date order. A sample has, per signal day:
pos, the ICE trading-day index of the signal day; value, the signal (continuous
hypotheses) or the side +1 / -1 / 0 (event hypotheses); fwd, the forward value; and
position, the one-lot position in the predicted direction (+1, -1 or 0: D13 for
continuous hypotheses, predicted sign x side for events).
- statistic: Spearman with average ranks of value against fwd (continuous), or the mean of
  position x fwd over event days (events). The direction is right when predicted_sign x
  Spearman > 0 (continuous) or the mean > 0 (events).
- hit rate: the share of nonzero positions with position x fwd > 0.
- non-overlapping n: the greedy count of observations at least h ICE trading days apart
  (positions for continuous hypotheses, event days for events).
- shuffle (D6): blocks of h consecutive observations (the last, shorter block a block too)
  of value (continuous) or position (events, side-0 days included) are permuted, fwd stays
  in place; numpy default_rng([seed, k]); the statistic is recomputed on each draw and
  signed as above. Threshold: numpy.quantile of its absolute values at 1 - alpha / family.
- Newey-West (D9): statsmodels OLS of position x fwd (nonzero positions) on a constant,
  HAC with maxlags h - 1; reported only, no p-values (A91).
- verdict: "insufficient evidence" when the full sample or a half has fewer than
  min_nonoverlap non-overlapping observations (spec); "supported" when the direction is
  right in the full sample, each half and without the excluded window, |statistic| is
  strictly above the shuffle threshold, and the mean net value is positive; "opposite to
  prediction, not supported" when the full-sample direction is wrong and |statistic| is
  above the threshold (D1); otherwise "not supported".
Tested on SYNTHETIC series only in P4.3; used by backtest.py from P4.4, run by the futures build
(PYTHONPATH=src python -m crude_dashboard.indicators.futures.build).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import statsmodels.api as sm

from crude_dashboard.core.errors import DataError

SUPPORTED = "supported"
NOT_SUPPORTED = "not supported"
OPPOSITE = "opposite to prediction, not supported"
INSUFFICIENT = "insufficient evidence"


def _ranks(x: np.ndarray) -> np.ndarray:
    return pd.Series(x).rank(method="average").to_numpy()


def spearman(x, y) -> float:
    x, y = np.asarray(x, dtype="float64"), np.asarray(y, dtype="float64")
    if len(x) != len(y):
        raise DataError("spearman: lengths differ")
    if len(x) < 3:
        return math.nan
    rx, ry = _ranks(x), _ranks(y)
    if rx.std() == 0 or ry.std() == 0:
        return math.nan
    return float(np.corrcoef(rx, ry)[0, 1])


def event_mean(position, fwd) -> float:
    p, f = np.asarray(position, dtype="float64"), np.asarray(fwd, dtype="float64")
    m = p != 0
    return float((p[m] * f[m]).mean()) if m.any() else math.nan


def hit_rate(position, fwd) -> float:
    p, f = np.asarray(position, dtype="float64"), np.asarray(fwd, dtype="float64")
    m = p != 0
    return float((p[m] * f[m] > 0).mean()) if m.any() else math.nan


def nonoverlap(pos, h: int) -> int:
    """Greedy count of positions at least h apart (sorted)."""
    n, last = 0, None
    for p in sorted(int(x) for x in pos):
        if last is None or p - last >= h:
            n, last = n + 1, p
    return n


def blocks(n: int, h: int) -> list:
    if h < 1:
        raise DataError(f"block length must be at least 1, got {h}")
    return [np.arange(i, min(i + h, n)) for i in range(0, n, h)]


def block_permute(values: np.ndarray, h: int, rng) -> np.ndarray:
    b = blocks(len(values), h)
    order = rng.permutation(len(b))
    return np.asarray(values)[np.concatenate([b[i] for i in order])] if b else np.asarray(values)


def shuffle_stats(kind: str, value, fwd, h: int, draws: int, seed: int, k: int) -> np.ndarray:
    """The statistic on `draws` block permutations of value (fwd fixed)."""
    rng = np.random.default_rng([seed, k])
    value, fwd = np.asarray(value, dtype="float64"), np.asarray(fwd, dtype="float64")
    b = blocks(len(value), h)
    out = np.empty(draws)
    if kind == "continuous":
        rx, ry = _ranks(value), _ranks(fwd)
        rx, ry = (rx - rx.mean()) / rx.std(), (ry - ry.mean()) / ry.std()
        for d in range(draws):
            idx = np.concatenate([b[i] for i in rng.permutation(len(b))])
            out[d] = float(np.dot(rx[idx], ry)) / len(rx)
    elif kind == "event":
        for d in range(draws):
            idx = np.concatenate([b[i] for i in rng.permutation(len(b))])
            out[d] = event_mean(value[idx], fwd)
    else:
        raise DataError(f"unknown hypothesis kind {kind!r}")
    return out


def threshold(shuffled: np.ndarray, alpha: float, family: int) -> float:
    s = np.abs(shuffled[~np.isnan(shuffled)])
    return float(np.quantile(s, 1 - alpha / family)) if len(s) else math.nan


def newey_west_se(y, h: int) -> float:
    y = np.asarray(y, dtype="float64")
    if len(y) < 2:
        return math.nan
    r = sm.OLS(y, np.ones(len(y))).fit(cov_type="HAC", cov_kwds={"maxlags": max(h - 1, 0)})
    return float(r.bse[0])


def statistic(kind: str, value, fwd, position, predicted_sign: int) -> float:
    """Signed so that > 0 means the predicted direction."""
    if kind == "continuous":
        return predicted_sign * spearman(value, fwd)
    if kind == "event":
        return event_mean(position, fwd)
    raise DataError(f"unknown hypothesis kind {kind!r}")


def halves(n: int) -> int:
    """Index of the first observation of the second half (D5)."""
    return n // 2


def excluded(dates, exit_dates, start, end) -> pd.Series:
    """True for a signal day on or before end whose exit is on or after start (A96)."""
    d, x = list(dates), list(exit_dates)
    if len(d) != len(x):
        raise DataError("excluded window: dates and exit dates differ in length")
    if any(v is None or pd.isna(v) for v in x):
        raise DataError("excluded window: a blank exit date")
    kinds = {type(v) for v in d + x + [start, end]}
    if len(kinds) != 1:
        raise DataError(f"excluded window: mixed date types {sorted(k.__name__ for k in kinds)}")
    return pd.Series([(a <= end) and (b >= start) for a, b in zip(d, x)])


def part_summary(kind: str, s: pd.DataFrame, h: int, predicted_sign: int) -> dict:
    """Statistic, hit rate and effective sample of one part of a sample. n_nonoverlap counts
    the sample's days (continuous) or event days (events); n_nonoverlap_positions counts the
    days with a position, which hit rate, net values and Newey-West use."""
    events = s[s["position"] != 0]
    raw = (spearman(s["value"], s["fwd"]) if kind == "continuous" else event_mean(s["position"], s["fwd"]))
    sides = {}
    if kind == "event":  # unsigned mean forward value by side (PLAN.md P4.3), report only
        for side, key in ((1, "high_side"), (-1, "low_side")):
            f = s.loc[s["value"] == side, "fwd"]
            sides[f"mean_{key}"] = float(f.mean()) if len(f) else math.nan
            sides[f"n_{key}"] = len(f)
    return {"n": len(s), "n_positions": len(events), **sides,
            "n_nonoverlap_positions": nonoverlap(events["pos"], h),
            "n_nonoverlap": nonoverlap(s["pos"] if kind == "continuous" else events["pos"], h),
            "raw": raw, "statistic": statistic(kind, s["value"], s["fwd"], s["position"], predicted_sign),
            "hit_rate": hit_rate(s["position"], s["fwd"]),
            "mean_signed": event_mean(s["position"], s["fwd"])}


def evaluate(kind: str, s: pd.DataFrame, h: int, predicted_sign: int, excluded: pd.Series, net,
             draws: int, seed: int, k: int, alpha: float, family: int, min_nonoverlap: int) -> dict:
    """Primary evaluation of one hypothesis. s: columns date, pos, value, fwd, position in
    date order; excluded: True where the observation is in the excluded window; net: the
    net value per observation (nan where no position)."""
    s = s.reset_index(drop=True)
    if s.empty:
        raise DataError("evaluate: empty sample")
    if not s["date"].is_monotonic_increasing:
        raise DataError("evaluate: sample is not in date order")
    if s[["value", "fwd"]].isna().any().any():
        raise DataError("evaluate: blank signal or forward value in the sample")
    if s["position"].isna().any():
        raise DataError("evaluate: blank position in the sample")
    if not s["position"].isin([-1, 0, 1]).all():
        raise DataError("evaluate: a position outside -1, 0, +1")
    if len(excluded) != len(s) or len(net) != len(s):
        raise DataError("evaluate: excluded or net length differs from the sample")
    cut = halves(len(s))
    full = part_summary(kind, s, h, predicted_sign)
    first = part_summary(kind, s.iloc[:cut], h, predicted_sign)
    second = part_summary(kind, s.iloc[cut:], h, predicted_sign)
    ex = part_summary(kind, s[~excluded.to_numpy()], h, predicted_sign)
    shuffled_input = s["value"] if kind == "continuous" else s["position"]
    sh = shuffle_stats(kind, shuffled_input, s["fwd"], h, draws, seed, k)
    if kind == "continuous":
        sh = predicted_sign * sh
    thr = threshold(sh, alpha, family)
    held = s["position"] != 0
    net = np.asarray(net, dtype="float64")
    if np.isnan(net[held.to_numpy()]).any():
        raise DataError("evaluate: blank net value on a day with a position")
    mean_net = float(np.nanmean(net[held.to_numpy()])) if held.any() else math.nan
    nw = newey_west_se((s["position"] * s["fwd"])[held].to_numpy(), h)
    direction = [p["statistic"] > 0 for p in (full, first, second, ex)]
    larger = abs(full["statistic"]) > thr
    if min(full["n_nonoverlap"], first["n_nonoverlap"], second["n_nonoverlap"]) < min_nonoverlap:
        verdict = INSUFFICIENT
    elif all(direction) and larger and mean_net > 0:
        verdict = SUPPORTED
    elif full["statistic"] < 0 and larger:  # D1 "strong": beyond the same shuffle threshold (A99)
        verdict = OPPOSITE
    else:
        verdict = NOT_SUPPORTED
    return {"full": full, "first": first, "second": second, "excluded": ex,
            "split_date": s["date"].iloc[cut] if len(s) else None, "threshold": thr,
            "shuffle_mean_abs": float(np.nanmean(np.abs(sh))), "larger_than_shuffled": bool(larger),
            "mean_gross": full["mean_signed"], "mean_net": mean_net, "nw_se": nw,
            "direction_ok": dict(zip(("full", "first", "second", "excluded"), direction)), "verdict": verdict}
