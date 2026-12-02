"""Inventory headline (I2.4): one IndicatorOutput row, weekly, for US commercial crude.

- series: config [headline] series, WCESTUS1 (US commercial crude excluding SPR, decision 4);
  the as-of week is its latest week in the level table, with that week's available_from;
- value and percentile (Q1): its seasonal_dev (level minus the mean of the same week in the
  previous 5 years) and that measure's percentile in config percentile_window, "rolling"
  (260 weeks, the flag window); the expanding percentile alongside;
- change_since_last_period (Q6): change_1, the 1-week change in the level (the weekly build or
  draw), its unit in change_unit;
- flag: "high" at or above flag_high, "low" at or below flag_low, both inclusive, on the rolling
  percentile; flag_expanding and flag_rolling per window; blank otherwise. A descriptive label
  only: "not tested for prediction" (column evidence_status) and "US only" (scope) in their own
  columns;
- n_prior_expanding, n_prior_rolling and baseline_years beside them (A129 P4); the level itself;
- status "data missing" with blank value and percentile when the deviation is blank.
The IndicatorOutput fields are built through core.output.IndicatorOutput, so its checks apply.
Reads only the extremity table (prior values only) and the level table. Pure; build.py writes.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import date

import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.output import STATUS_MISSING, STATUS_OK, IndicatorOutput

WINDOWS = ("expanding", "rolling")


def _flag(p, low: float, high: float) -> str:
    if p is None or pd.isna(p):
        return ""
    if p <= low:
        return "low"
    if p >= high:
        return "high"
    return ""


def _num(x):
    return None if x is None or pd.isna(x) else float(x)


def headline(ext: pd.DataFrame, lev: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    h = cfg["headline"]
    low, high = h["flag_low"], h["flag_high"]
    if not 0 <= low < high <= 1:
        raise DataError(f"[headline] needs 0 <= flag_low < flag_high <= 1, got {low} and {high}")
    if h["percentile_window"] not in WINDOWS:
        raise DataError(f"[headline] percentile_window must be one of {WINDOWS}, got {h['percentile_window']!r}")
    sid = h["series"]
    lv = lev[lev["series_id"] == sid]
    if lv.empty:
        raise DataError(f"[headline] series {sid} is not in the level table")
    last = lv.sort_values("data_date").iloc[-1]
    d, avail = last["data_date"], last["available_from"]
    e = ext[(ext["series_id"] == sid) & (ext["data_date"] == d)]
    if e.empty:
        raise DataError(f"[headline] {sid} has no extremity rows for its latest week {d}")

    def get(measure, window):
        r = e[(e["measure"] == measure) & (e["window"] == window)]
        if len(r) != 1:
            raise DataError(f"[headline] {sid} {d}: expected one {measure} {window} row, found {len(r)}")
        return r.iloc[0]

    dev = {w: get(h["measure"], w) for w in WINDOWS}
    main = dev[h["percentile_window"]]
    value = _num(main["value"])
    pct = _num(main["percentile"]) if value is not None else None
    change = _num(get(h["change_measure"], h["percentile_window"])["value"])
    flags = {w: _flag(_num(dev[w]["percentile"]), low, high) for w in WINDOWS}
    out = IndicatorOutput(name=h["name"], value=value, percentile=pct, change_since_last_period=change,
                          flag=flags[h["percentile_window"]] or None, source=h["source"],
                          as_of_date=date.fromisoformat(d),
                          available_from=date.fromisoformat(avail) if avail else None,
                          frequency="weekly", status=STATUS_OK if value is not None else STATUS_MISSING)
    row = asdict(out)
    row["flag"] = row["flag"] or ""
    row["as_of_date"] = out.as_of_date.isoformat()
    row["available_from"] = out.available_from.isoformat() if out.available_from else ""
    row["percentile_window"] = h["percentile_window"]
    for w in WINDOWS:
        row[f"percentile_{w}"] = _num(dev[w]["percentile"])
    for w in WINDOWS:
        n = dev[w]["n_prior"]
        row[f"n_prior_{w}"] = pd.NA if pd.isna(n) else int(n)
    row["flag_window"] = h["percentile_window"]
    for w in WINDOWS:
        row[f"flag_{w}"] = flags[w]
    by = dev["expanding"]["baseline_years"]
    row["baseline_years"] = pd.NA if pd.isna(by) else int(by)
    row["level"] = _num(get("level", h["percentile_window"])["value"])
    labels = []                                   # the deviation's and the change's labels, each once
    for r in (main, get(h["change_measure"], h["percentile_window"])):
        ki = r["known_issue"]
        for x in ("" if ki is None or pd.isna(ki) else str(ki)).split(" | "):
            if x and x not in labels:
                labels.append(x)
    row["known_issue"] = " | ".join(labels)
    row["scope"], row["evidence_status"] = h["scope"], h["evidence_status"]
    row["value_unit"], row["change_unit"] = h["value_unit"], h["change_unit"]
    df = pd.DataFrame([row])
    for c in ("n_prior_expanding", "n_prior_rolling", "baseline_years"):
        df[c] = df[c].astype("Int64")
    return df
