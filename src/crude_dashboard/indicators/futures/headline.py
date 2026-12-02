"""P3.6: the futures headline reading, the standard IndicatorOutput (A80, A88, A91).

- value: the rank-based M1-M6 spread, near minus far, in $/bbl (P3.1) on the as-of day;
- change_since_last_period: the rolled M1-M6 change over 5 ICE trading days in $/bbl
  (P3.3, decided by Max, A88), measured on the same contracts;
- percentile: the rolling percentile of M1-M6 as % of M1 (P3.2; decided by Max, A91); the
  expanding one is kept alongside in the file;
- flag (A91): "high" when that percentile is at or above 0.90, "low" at or below 0.10,
  otherwise none (a descriptive label, A9);
- contracts_note: set when the contracts are not the same throughout the window (the
  rolled pair moved at a roll, or the rank pair changed at an expiry), so the change
  differs from today's value minus the value 5 days ago;
- as_of_date: the settlement date; available_from: the next ICE trading day (A57).
The CSV row also carries the rank-based difference, both pairs, the base date and the
note Max asked for (A88). Uses only data to the as-of day.
Built by the futures build: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
"""
from __future__ import annotations

import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.output import STATUS_MISSING, STATUS_OK, IndicatorOutput

NOTE = ("The change is measured on the same (rolled) contracts over the window, so around a roll it does "
        "not equal today's value minus the value on the base date.")
HEADLINE_COLUMNS = ["name", "value", "percentile", "change_since_last_period", "flag", "source", "as_of_date",
                    "available_from", "frequency", "status", "rank_near", "rank_far", "rank_difference_usd_bbl",
                    "base_date", "rolled_near", "rolled_far", "percentile_window", "percentile_expanding",
                    "percentile_rolling", "contracts_note", "note"]
WINDOWS = ("expanding", "rolling")


def _plain(x):
    return None if x is None or pd.isna(x) else float(x)


def level_flag(percentile, low: float, high: float):
    """'high' at or above high, 'low' at or below low, else None (A91)."""
    if percentile is None or pd.isna(percentile):
        return None
    if percentile >= high:
        return "high"
    if percentile <= low:
        return "low"
    return None


def headline(shape, ext, mom, spreads, n_roll: int, pair, change_days: int, percentile_window: str,
             flag_low: float, flag_high: float, source: str, as_of=None) -> tuple:
    """(IndicatorOutput, details dict) for the as-of day (default: the latest day)."""
    near, far = pair
    label = f"M{near}-M{far}"
    if percentile_window not in WINDOWS:
        raise DataError(f"headline percentile window must be one of {WINDOWS}, got {percentile_window!r}")
    sh = shape[shape["pair"] == label].sort_values("date").reset_index(drop=True)
    if sh.empty:
        raise DataError(f"headline: {label} is not in the curve-shape table")
    mo = mom[(mom["pair"] == label) & (mom["horizon_days"] == change_days)].set_index("date")
    if mo.empty:
        raise DataError(f"headline: no {change_days}-day {label} change in the spread-momentum table")
    sp = spreads[(spreads["n_roll"] == n_roll) & (spreads["near_rank"] == near)
                 & (spreads["far_rank"] == far)].set_index("date")
    days = sh["date"].tolist()
    d = days[-1] if as_of is None else as_of
    if d not in days:
        raise DataError(f"headline: {d} is not a day of the series")
    i = days.index(d)
    s = sh.iloc[i]
    pct = {}
    for w in WINDOWS:
        ex = ext[(ext["pair"] == label) & (ext["window"] == w) & (ext["date"] == d)]
        pct[w] = _plain(ex["percentile"].iloc[0]) if len(ex) == 1 else None
    m = mo.loc[d]
    change = _plain(m["chg_usd_bbl"])
    det = {"rank_near": s["ticker_near"], "rank_far": s["ticker_far"], "rank_difference_usd_bbl": None,
           "base_date": None, "rolled_near": sp.loc[d, "ticker_near"], "rolled_far": sp.loc[d, "ticker_far"],
           "percentile_window": percentile_window, "percentile_expanding": pct["expanding"],
           "percentile_rolling": pct["rolling"], "contracts_note": None, "note": NOTE}
    if change is not None:
        b = days[i - change_days]
        det["base_date"] = b
        det["rank_difference_usd_bbl"] = float(s["spread_usd_bbl"] - sh.iloc[i - change_days]["spread_usd_bbl"])
        held = {(r.ticker_near, r.ticker_far) for r in sp.loc[days[i - change_days + 1]:d].itertuples()}
        pairs = held | {(s["ticker_near"], s["ticker_far"]),
                        (sh.iloc[i - change_days]["ticker_near"], sh.iloc[i - change_days]["ticker_far"])}
        if len(pairs) > 1:
            det["contracts_note"] = (f"contracts differ in the {change_days}-day window: rolled change {change:+.2f} $/bbl, "
                    f"rank-based difference {det['rank_difference_usd_bbl']:+.2f} $/bbl")
    value = _plain(s["spread_usd_bbl"])
    out = IndicatorOutput(
        name=f"futures.m{near}_m{far}", value=value,
        percentile=pct[percentile_window],
        change_since_last_period=change, flag=level_flag(pct[percentile_window], flag_low, flag_high), source=source, as_of_date=d,
        available_from=s["price_available_from"], frequency="daily",
        status=STATUS_OK if value is not None else STATUS_MISSING)
    return out, det


def as_row(out: IndicatorOutput, det: dict) -> pd.DataFrame:
    row = {"name": out.name, "value": out.value, "percentile": out.percentile,
           "change_since_last_period": out.change_since_last_period, "flag": out.flag, "source": out.source,
           "as_of_date": out.as_of_date, "available_from": out.available_from, "frequency": out.frequency,
           "status": out.status, **det}
    return pd.DataFrame([row], columns=HEADLINE_COLUMNS)


def format_section(row: pd.DataFrame | None, reason: str | None = None) -> str:
    L = ["== Headline (A80, A88, A91) =="]
    if row is None:
        return "\n".join(L + [reason or "no headline"])
    r = row.iloc[0]
    pct = "blank" if pd.isna(r["percentile"]) else f"{r['percentile']:.6f}"
    chg = "blank" if pd.isna(r["change_since_last_period"]) else f"{r['change_since_last_period']:+.2f}"
    diff = "blank" if pd.isna(r["rank_difference_usd_bbl"]) else f"{r['rank_difference_usd_bbl']:+.2f}"
    L += [f"{r['name']} on {r['as_of_date']} (available from {r['available_from']}), status {r['status']}:",
          f"  value {r['value']:.2f} $/bbl ({r['rank_near']} - {r['rank_far']}); {r['percentile_window']} "
          f"percentile {pct}",
          f"  change {chg} $/bbl from {r['base_date']} to {r['as_of_date']} on the rolled pair (held on the "
          f"as-of day: {r['rolled_near']} - {r['rolled_far']}); rank-based difference {diff} $/bbl",
          f"  flag: {r['flag'] if isinstance(r['flag'], str) else 'none'} (level flag on the {r['percentile_window']} percentile, A91)",
          f"  expanding percentile " + ("blank" if pd.isna(r["percentile_expanding"]) else f"{r['percentile_expanding']:.6f}"),
          f"  contracts: {r['contracts_note'] if isinstance(r['contracts_note'], str) else 'the same throughout the window'}",
          f"  note: {r['note']}",
          f"  source: {r['source']}"]
    return "\n".join(L)
