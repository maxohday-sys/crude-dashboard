"""Dashboard headline: one IndicatorOutput row for the latest week (readiness block R2-R4).

- measure: config [headline] measure, managed-money net as % of OI (pct_oi_m_money_net);
  only a share of OI is accepted;
- the IndicatorOutput fields come from levels.indicator_output on that measure, with the
  percentile in config [headline] percentile_window: the rolling-260 level percentile
  (decided by Max 18 Nov 2026, A109, as the futures headline, futures A91);
- both windows are kept alongside, each column named by its window:
  percentile_expanding / n_prior_expanding (A9's primary window) and
  percentile_rolling<N> / n_prior_rolling<N>; percentile_window names the one in
  `percentile`;
- unusual flag (R3, A110): "low" when a window's percentile is at or below flag_low,
  "high" at or above flag_high (the futures bounds 0.10 / 0.90, both inclusive), blank
  otherwise or when that window has no percentile. A descriptive label only (A9).
  flag_expanding and flag_rolling<N> give it per window; the IndicatorOutput `flag` is
  the dashboard flag, from percentile_window, named in flag_window;
- known_issue: the known-issue label (A15) that indicator_output puts in its flag;
- prediction: config [headline] prediction, "not tested for prediction" (R4, A111): the
  headline makes no direction claim, and no positioning output carries a direction label;
- change_unit states the unit of change_since_last_period (the 1-week change).
Uses only rows up to the as-of week (A25). Written by the positioning build:
PYTHONPATH=src python -m crude_dashboard.indicators.positioning.build
Print the share of weeks flagged under each window (validates the raw files first, as the
build does; read-only, writes nothing):
PYTHONPATH=src python -m crude_dashboard.indicators.positioning.headline
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import asdict, fields
from datetime import date
from pathlib import Path

import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.core.output import IndicatorOutput
from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.positioning import levels, validation
from crude_dashboard.indicators.positioning.loader import load_config

OUTPUT_FIELDS = [f.name for f in fields(IndicatorOutput)]
SHARE_COLUMNS = ["window", "n_weeks", "n_with_percentile", "first_week", "n_low", "n_high", "n_flagged",
                 "share_flagged", "share_low", "share_high"]


def windows(cfg: dict) -> list:
    """The two percentile windows, by their labels in the Phase 3 table."""
    return ["expanding", f"rolling{cfg['percentiles']['rolling_window']}"]


def column_kinds(cfg: dict) -> dict:
    """Column -> kind ("date", "int", "float", "text"), in file order."""
    kinds = {"name": "text", "value": "float", "percentile": "float", "change_since_last_period": "float",
             "flag": "text", "source": "text", "as_of_date": "date", "available_from": "date",
             "frequency": "text", "status": "text", "percentile_window": "text"}
    if list(kinds)[:len(OUTPUT_FIELDS)] != OUTPUT_FIELDS:  # IndicatorOutput changed in core
        raise DataError("headline columns do not match the IndicatorOutput fields")
    for w in windows(cfg):
        kinds[f"percentile_{w}"] = "float"
        kinds[f"n_prior_{w}"] = "int"
    kinds["flag_window"] = "text"
    for w in windows(cfg):
        kinds[f"flag_{w}"] = "text"
    kinds["known_issue"] = "text"
    kinds["prediction"] = "text"
    kinds["change_unit"] = "text"
    return kinds


def columns(cfg: dict) -> list:
    """IndicatorOutput fields, then the window, flag, label and prediction columns, then the unit."""
    return list(column_kinds(cfg))


def change_unit() -> str:
    """Unit of change_since_last_period: the measure is a share of OI (_settings) and
    levels.indicator_output uses its 1-week change."""
    return "percentage points of open interest, change over 1 week"


def level_flag(percentile, low: float, high: float):
    """'low' at or below low, 'high' at or above high, else None; None for a blank (A110)."""
    if percentile is None or pd.isna(percentile):
        return None
    if percentile <= low:
        return "low"
    if percentile >= high:
        return "high"
    return None


def _settings(cfg: dict) -> tuple:
    hc = cfg["headline"]
    measure, window = hc["measure"], hc["percentile_window"]
    if measure not in levels.PCT_MEASURES:
        raise DataError(f"[headline] measure must be a share of OI (pct_oi_*), got {measure!r}")
    if window not in windows(cfg):
        raise ValueError(f"unknown [headline] percentile window {window!r}: expected one of {windows(cfg)}")
    low, high = hc["flag_low"], hc["flag_high"]
    if not 0 <= low < high <= 1:
        raise DataError(f"[headline] needs 0 <= flag_low < flag_high <= 1, got {low} and {high}")
    return measure, window, low, high


def flag_history(table: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Every week: the level percentile and unusual flag in each window (point-in-time, A25)."""
    cfg = cfg or load_config()
    measure, _, low, high = _settings(cfg)
    table = table.reset_index(drop=True)
    out = {"as_of_date": list(table["as_of_date"]), "available_from": list(table["available_from"])}
    pcts = {w: prior_stats(table[measure], **levels.window_kwargs(cfg, w))["percentile"] for w in windows(cfg)}
    for w in windows(cfg):
        out[f"percentile_{w}"] = pcts[w].astype("float64")
    for w in windows(cfg):
        out[f"flag_{w}"] = pd.Series([level_flag(p, low, high) for p in pcts[w]], dtype="object")
    return pd.DataFrame(out)


def flag_shares(history: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Per window: weeks with a percentile, weeks flagged low / high, and their shares."""
    cfg = cfg or load_config()
    rows = []
    for w in windows(cfg):
        has = history[f"percentile_{w}"].notna()
        n = int(has.sum())
        flags = history.loc[has, f"flag_{w}"]
        n_low, n_high = int((flags == "low").sum()), int((flags == "high").sum())
        rows.append({"window": w, "n_weeks": len(history), "n_with_percentile": n,
                     "first_week": history.loc[has, "as_of_date"].iloc[0] if n else None,
                     "n_low": n_low, "n_high": n_high, "n_flagged": n_low + n_high,
                     "share_flagged": (n_low + n_high) / n if n else None,
                     "share_low": n_low / n if n else None, "share_high": n_high / n if n else None})
    return pd.DataFrame(rows, columns=SHARE_COLUMNS)


def headline(table: pd.DataFrame, cfg: dict | None = None, as_of: date | None = None) -> pd.DataFrame:
    """One-row DataFrame with columns(cfg), for the latest week or `as_of`."""
    cfg = cfg or load_config()
    measure, window, low, high = _settings(cfg)
    table = table.reset_index(drop=True)
    out = levels.indicator_output(table, measure, as_of=as_of, cfg=cfg, window=window)
    i = levels.row_index(table, as_of)
    row = asdict(out)
    row["percentile_window"] = window
    for w in windows(cfg):
        st = levels.level_stats(table, measure, i, cfg, w)
        row[f"percentile_{w}"] = st["percentile"]
        row[f"n_prior_{w}"] = st["n_prior"]
        row[f"flag_{w}"] = level_flag(st["percentile"], low, high)
    row["flag_window"] = window
    row["known_issue"] = out.flag
    row["flag"] = row[f"flag_{window}"]  # the dashboard flag (A110)
    row["prediction"] = cfg["headline"]["prediction"]
    row["change_unit"] = change_unit()
    return pd.DataFrame([row], columns=columns(cfg)).astype(object)


def format_shares(shares: pd.DataFrame, cfg: dict) -> str:
    """Plain-text share report, one line per window."""
    hc = cfg["headline"]
    lines = [f"Unusual-flag shares for {hc['measure']} (level), low at or below {hc['flag_low']}, "
             f"high at or above {hc['flag_high']}; share of weeks that have a percentile in that window"]
    for _, r in shares.iterrows():
        if r["n_with_percentile"] == 0:
            lines.append(f"{r['window']}: 0 of {r['n_weeks']} weeks have a percentile; no shares")
            continue
        lines.append(f"{r['window']}: {r['n_with_percentile']} of {r['n_weeks']} weeks have a percentile "
                     f"(from {r['first_week']}); low {r['n_low']}, high {r['n_high']}, flagged {r['n_flagged']}"
                     f" = {r['share_flagged']:.6f} (low {r['share_low']:.6f}, high {r['share_high']:.6f})")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Print the unusual-flag shares per window (read-only).")
    parser.add_argument("--raw-dir", type=Path, default=None, help="default data/raw/ice_cot/")
    args = parser.parse_args(argv)
    cfg = load_config()
    raw_dir = args.raw_dir if args.raw_dir is not None else paths.raw_dir(cfg["source_dir"])
    try:
        futonly = validation.validate(raw_dir, cfg).load.futonly  # raises DataError, as the build
        table = levels.build_table(futonly, cfg)
        shares = flag_shares(flag_history(table, cfg), cfg)
    except DataError as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    print(format_shares(shares, cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
