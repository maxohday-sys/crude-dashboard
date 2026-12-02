"""Phase 3: point-in-time percentiles and z-scores for every level and k-week change.

Long format, one row per (as-of date, measure, horizon, window). horizon 0 is the
level; horizon k is the k-week change. Windows: expanding (>= min_prior prior values)
and rolling (exactly the last rolling_window prior values). See stats.py and A25-A28.

Run the one-off A15 sensitivity check:
    PYTHONPATH=src python -m crude_dashboard.indicators.positioning.percentiles
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.positioning import levels, loader
from crude_dashboard.indicators.positioning.loader import load_config

COLUMNS = ["as_of_date", "available_from", "measure", "horizon", "window",
           "value", "n_prior", "percentile", "zscore", "known_issue"]


def _windows(cfg):
    pc = cfg["percentiles"]
    return [
        ("expanding", {"min_prior": pc["min_prior"], "decimals": pc["tie_decimals"]}),
        (f"rolling{pc['rolling_window']}", {"window": pc["rolling_window"], "decimals": pc["tie_decimals"]}),
    ]


def _column(measure, horizon):
    return measure if horizon == 0 else f"chg_{horizon}w_{measure}"


def compute_percentiles(table: pd.DataFrame, cfg: dict | None = None,
                        measures: list | None = None) -> pd.DataFrame:
    cfg = cfg or load_config()
    all_measures = levels.CONTRACT_MEASURES + levels.PCT_MEASURES
    measures = all_measures if measures is None else list(measures)
    for m in measures:
        if m not in all_measures:
            raise KeyError(m)
    table = table.reset_index(drop=True)
    n = len(table)
    issues = [levels.row_issues(row, cfg) for _, row in table.iterrows()]

    meta, values, n_prior, pct, z, labels = [], [], [], [], [], []
    for m in measures:
        m_labels = [" | ".join(levels.issue_label(i) for i in iss if levels.issue_affects(i, m)) or None
                    for iss in issues]
        for h in (0, *levels.HORIZONS):
            col = table[_column(m, h)]
            v = col.astype("float64").to_numpy(dtype="float64", na_value=np.nan) \
                if pd.api.types.is_extension_array_dtype(col.dtype) else col.to_numpy(dtype="float64")
            for wname, kw in _windows(cfg):
                st = prior_stats(col, **kw)
                meta.append((m, h, wname))
                values.append(v)
                n_prior.append(st["n_prior"].to_numpy(dtype="int64"))
                pct.append(st["percentile"].to_numpy())
                z.append(st["zscore"].to_numpy())
                labels.append(m_labels)

    s = len(meta)

    def date_major(blocks, dtype=None):  # (series, rows) -> rows-major flat
        return np.asarray(blocks, dtype=dtype).reshape(s, n).T.ravel() if s else np.array([], dtype=dtype)

    return pd.DataFrame({
        "as_of_date": np.repeat(np.array(list(table["as_of_date"]), dtype=object), s),
        "available_from": np.repeat(np.array(list(table["available_from"]), dtype=object), s),
        "measure": np.tile(np.array([x[0] for x in meta], dtype=object), n),
        "horizon": np.tile(np.array([x[1] for x in meta], dtype="int64"), n),
        "window": np.tile(np.array([x[2] for x in meta], dtype=object), n),
        "value": date_major(values, "float64"),
        "n_prior": pd.array(date_major(n_prior, "int64"), dtype="Int64"),
        "percentile": date_major(pct, "float64"),
        "zscore": date_major(z, "float64"),
        "known_issue": date_major(labels, object),
    }, columns=COLUMNS)


# A15 sensitivity ------------------------------------------------------------

def _compare(col, drop, dates, variant, measure, horizon, cfg):
    sc = cfg["percentiles"]["a15_sensitivity"]
    lo, hi = sc["bands"]
    dropped = col.copy()
    dropped[drop] = pd.NA if pd.api.types.is_extension_array_dtype(col.dtype) else np.nan
    out = []
    for wname, kw in _windows(cfg):
        base = prior_stats(col, **kw)["percentile"]
        alt = prior_stats(dropped, **kw)["percentile"]
        keep = ~drop & base.notna() & alt.notna()
        diff = (alt[keep] - base[keep]).abs()
        b, a = base[keep], alt[keep]
        crossings = ((b < lo) != (a < lo)) | ((b > hi) != (a > hi))
        out.append({
            "variant": variant, "measure": measure, "horizon": horizon, "window": wname,
            "n_compared": int(keep.sum()),
            "n_over_threshold": int((diff > sc["threshold"]).sum()),
            "max_abs_change": float(diff.max()) if len(diff) else float("nan"),
            "date_of_max": dates[int(diff.idxmax())] if len(diff) else None,
            "n_band_crossings": int(crossings.sum()),
        })
    return out


def a15_sensitivity(table: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Percentile change when the A15 outlier is removed from the history (A27)."""
    cfg = cfg or load_config()
    sc = cfg["percentiles"]["a15_sensitivity"]
    (issue,) = [i for i in cfg["known_issues"] if i["id"] == "A15"]
    jump = issue["date"]
    table = table.reset_index(drop=True)
    dates = list(table["as_of_date"])
    d = pd.Series(dates)
    rows = []
    for m in sc["measures"]:
        for first, last in sc["level_drops"]:
            name = f"level_drop_{first}" if first == last else f"level_drop_{first}_to_{last}"
            rows += _compare(table[m], (d >= first) & (d <= last), dates, name, m, 0, cfg)
        for k in levels.HORIZONS:
            spans = pd.Series([b is not None and not pd.isna(b) and b < jump <= t
                               for b, t in zip(table[f"base_date_{k}w"], dates)])
            rows += _compare(table[f"chg_{k}w_{m}"], spans, dates,
                             f"changes_drop_spanning_{jump}", m, k, cfg)
    return pd.DataFrame(rows)


def format_sensitivity(res: pd.DataFrame) -> str:
    lines = [
        "A15 sensitivity: percentile change when the 2021-01-12 outlier is removed from the history.",
        "Note: the swap spread level stepped up over 2021-01-12 to 2021-01-26 (several weekly",
        "steps, not one spike), so later levels stay affected after any single-week drop.",
        "",
        res.to_string(index=False),
    ]
    return "\n".join(lines)


def main() -> int:
    cfg = load_config()
    try:
        fut = loader.load(paths.raw_dir(cfg["source_dir"]), cfg).futonly
    except DataError as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    print(format_sensitivity(a15_sensitivity(levels.build_table(fut, cfg), cfg)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
