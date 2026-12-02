"""Build the full-history FutOnly tables in data/processed/ (derived, gitignored).

Run: PYTHONPATH=src python -m crude_dashboard.indicators.positioning.build
Validation (Phase 1) runs first and the price file is loaded before anything is
written; nothing is written if either fails. Outputs, all next to the weekly table:
Phase 2 weekly table, Phase 3 percentiles, Phase 4 price table, summary and buckets,
Phase 5 analog summary and episodes for the latest week, and the one-row dashboard
headline (readiness block R2).
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.positioning import (analogs, headline, levels, loader, outcomes, percentiles,
                                                    price, validation)

DEFAULT_OUTPUT = paths.PROCESSED_DIR / "positioning_futonly_weekly.csv"
PERCENTILES_NAME = "positioning_futonly_percentiles.csv"  # written next to the table
PRICE_WEEKLY_NAME = "positioning_price_weekly.csv"  # Phase 4, also next to the table
PRICE_SUMMARY_NAME = "positioning_price_summary.csv"
PRICE_BUCKETS_NAME = "positioning_price_buckets.csv"
ANALOGS_SUMMARY_NAME = "positioning_analogs_summary.csv"  # Phase 5, latest week
ANALOGS_EPISODES_NAME = "positioning_analogs_episodes.csv"
HEADLINE_NAME = "positioning_headline.csv"  # dashboard headline, latest week (R2)

_CHG_RE = re.compile(r"^chg_\d+w_(.+)$")
_DATE_COLS = ("as_of_date", "available_from")


def _kind(col: str) -> str:
    if col in _DATE_COLS or col.startswith("base_date_"):
        return "date"
    if col == "known_issue":
        return "text"
    if col.startswith("span_days_"):
        return "int"
    m = _CHG_RE.match(col)
    measure = m[1] if m else col
    if measure in levels.CONTRACT_MEASURES:
        return "int"
    if measure in levels.PCT_MEASURES:
        return "float"
    raise DataError(f"unknown column {col!r}")


def _write(df: pd.DataFrame, path: Path):
    tmp = path.with_name(path.name + ".tmp")
    df.to_csv(tmp, index=False, na_rep="", lineterminator="\n")
    tmp.replace(path)


def run(raw_dir: Path | None = None, out: Path = DEFAULT_OUTPUT, cfg: dict | None = None,
        percentiles_out: Path | None = None, price_file: Path | None = None,
        prices: pd.DataFrame | None = None) -> Path:
    """Write the weekly table to `out`, the Phase 3, 4 and 5 tables and the headline next to it.

    Prices come from `price_file` (default data/raw/price/rbrted.xls), or from an
    already loaded `prices` table (tests).
    """
    cfg = cfg or loader.load_config()
    raw_dir = Path(raw_dir) if raw_dir is not None else paths.raw_dir(cfg["source_dir"])
    report = validation.validate(raw_dir, cfg)  # raises DataError before anything is written
    if prices is None:
        prices = price.load_prices(price_file, cfg["price"])  # raises DataError likewise
    table = levels.build_table(report.load.futonly, cfg)
    long = percentiles.compute_percentiles(table, cfg)
    weekly, summary, buckets = outcomes.compute(table, prices, cfg)
    an_summary, an_episodes = analogs.latest(table, prices, cfg)
    head = headline.headline(table, cfg)
    out = Path(out)
    percentiles_out = Path(percentiles_out) if percentiles_out is not None else out.parent / PERCENTILES_NAME
    out.parent.mkdir(parents=True, exist_ok=True)
    percentiles_out.parent.mkdir(parents=True, exist_ok=True)
    _write(table, out)
    _write(long, percentiles_out)
    _write(weekly, out.parent / PRICE_WEEKLY_NAME)
    _write(summary, out.parent / PRICE_SUMMARY_NAME)
    _write(buckets, out.parent / PRICE_BUCKETS_NAME)
    _write(an_summary, out.parent / ANALOGS_SUMMARY_NAME)
    _write(an_episodes, out.parent / ANALOGS_EPISODES_NAME)
    _write(head, out.parent / HEADLINE_NAME)
    return out


def read_table(path: Path) -> pd.DataFrame:
    """Read a built table back with its types: dates, Int64, float64, text."""
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    cols = {}
    for c in raw.columns:
        kind, s = _kind(c), raw[c]
        if kind == "date":
            cols[c] = pd.Series([date.fromisoformat(x) if x else None for x in s], dtype="object")
        elif kind == "int":
            cols[c] = pd.array([int(x) if x else pd.NA for x in s], dtype="Int64")
        elif kind == "float":
            cols[c] = pd.Series([float(x) if x else float("nan") for x in s], dtype="float64")
        else:
            cols[c] = pd.Series([x if x else None for x in s], dtype="object")
    return pd.DataFrame(cols)


def read_percentiles(path: Path) -> pd.DataFrame:
    """Read the Phase 3 long table back with its types."""
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(raw.columns) != percentiles.COLUMNS:
        raise DataError(f"unexpected columns in {path}")

    def floats(s):
        return pd.Series([float(x) if x else float("nan") for x in s], dtype="float64")

    return pd.DataFrame({
        "as_of_date": pd.Series([date.fromisoformat(x) for x in raw["as_of_date"]], dtype="object"),
        "available_from": pd.Series([date.fromisoformat(x) for x in raw["available_from"]], dtype="object"),
        "measure": raw["measure"].astype("object"),
        "horizon": raw["horizon"].astype("int64"),
        "window": raw["window"].astype("object"),
        "value": floats(raw["value"]),
        "n_prior": pd.array([int(x) for x in raw["n_prior"]], dtype="Int64"),
        "percentile": floats(raw["percentile"]),
        "zscore": floats(raw["zscore"]),
        "known_issue": pd.Series([x if x else None for x in raw["known_issue"]], dtype="object"),
    })


def _typed(raw: pd.DataFrame, kinds: dict) -> pd.DataFrame:
    cols = {}
    for c in raw.columns:
        kind, s = kinds[c], raw[c]
        if kind == "date":
            cols[c] = pd.Series([date.fromisoformat(x) if x else None for x in s], dtype="object")
        elif kind == "Int64":
            cols[c] = pd.array([int(x) if x else pd.NA for x in s], dtype="Int64")
        elif kind == "int":
            cols[c] = pd.Series([int(x) for x in s], dtype="int64")
        elif kind == "float":
            cols[c] = pd.Series([float(x) if x else float("nan") for x in s], dtype="float64")
        else:
            cols[c] = pd.Series([x if x else None for x in s], dtype="object")
    return pd.DataFrame(cols)


def _price_weekly_kind(col: str) -> str:
    if col in ("as_of_date", "available_from", "entry_date") or col.startswith("fwd_exit_date_"):
        return "date"
    if col == "entry_gap_days":
        return "Int64"
    if col in ("price_asof", "entry_price") or re.match(r"^(same|fwd)_ret_\d+w$", col):
        return "float"
    raise DataError(f"unknown column {col!r}")


def read_price_weekly(path: Path) -> pd.DataFrame:
    """Read the Phase 4 price table back with its types."""
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    return _typed(raw, {c: _price_weekly_kind(c) for c in raw.columns})


_TEXT_COLS = ("analysis", "role", "measure", "x", "y", "bucket", "note")
_INT_COLS = ("horizon", "n", "n_nonoverlap", "n_offsets", "n_per_offset_min", "n_per_offset_max", "n_zero")


def _read_fixed(path: Path, columns: list) -> pd.DataFrame:
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(raw.columns) != columns:
        raise DataError(f"unexpected columns in {path}")
    kinds = {c: "text" if c in _TEXT_COLS else "int" if c in _INT_COLS else "float" for c in columns}
    return _typed(raw, kinds)


def read_price_summary(path: Path) -> pd.DataFrame:
    """Read the Phase 4 summary back with its types."""
    return _read_fixed(path, outcomes.SUMMARY_COLUMNS)


def read_price_buckets(path: Path) -> pd.DataFrame:
    """Read the Phase 4 bucket table back with its types."""
    return _read_fixed(path, outcomes.BUCKET_COLUMNS)


def _analogs_kind(col: str) -> str:
    if col in ("as_of_date", "available_from", "first_week", "last_week", "entry_date") \
            or col.startswith("exit_date_"):
        return "date"
    if col in ("run", "status", "note", "known_issue"):
        return "text"
    if col in analogs.COUNT_COLUMNS:
        return "Int64"
    if col in ("horizon", "episode", "n_weeks"):
        return "int"
    if col.startswith("eligible_"):
        return "bool"
    if col.startswith("nonoverlap_"):
        return "boolean"
    return "float"


def _read_analogs(path: Path, columns: list) -> pd.DataFrame:
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(raw.columns) != columns:
        raise DataError(f"unexpected columns in {path}")
    kinds = {c: _analogs_kind(c) for c in columns}
    flags = {c: k for c, k in kinds.items() if k in ("bool", "boolean")}
    df = _typed(raw[[c for c in columns if c not in flags]], kinds)
    for c, k in flags.items():
        vals = [{"True": True, "False": False}.get(x, pd.NA) for x in raw[c]]
        df[c] = pd.Series(vals, dtype="bool") if k == "bool" else pd.array(vals, dtype="boolean")
    return df[columns]


def read_analogs_summary(path: Path) -> pd.DataFrame:
    """Read the Phase 5 summary back with its types."""
    return _read_analogs(path, analogs.SUMMARY_COLUMNS)


def read_analogs_episodes(path: Path) -> pd.DataFrame:
    """Read the Phase 5 episode list back with its types."""
    return _read_analogs(path, analogs.EPISODE_COLUMNS)


def read_headline(path: Path, cfg: dict | None = None) -> pd.DataFrame:
    """Read the headline row back with its types: dates, ints, floats, text; blanks None."""
    cfg = cfg or loader.load_config()
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    kinds = headline.column_kinds(cfg)
    if list(raw.columns) != list(kinds):
        raise DataError(f"unexpected columns in {path}")
    conv = {"date": date.fromisoformat, "int": int, "float": float, "text": str}
    rows = [{c: conv[kinds[c]](r[c]) if r[c] else None for c in raw.columns} for _, r in raw.iterrows()]
    return pd.DataFrame(rows, columns=list(raw.columns)).astype(object)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        out = run(args.raw_dir, args.out)
    except DataError as e:
        print(f"BUILD FAILED: {e}", file=sys.stderr)
        return 1
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
