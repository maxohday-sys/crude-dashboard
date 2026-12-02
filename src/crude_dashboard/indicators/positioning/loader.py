"""ICE Brent COT loader: file layout, column mapping, dates, Combined splice.

Reads raw files read-only. Never fills values: a row with a missing or malformed
value fails (FutOnly) or is excluded with a warning (Combined).
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.config import load_toml
from crude_dashboard.core.errors import DataError  # re-exported: loader.DataError still works

CONFIG_PATH = Path(__file__).with_name("config.toml")

CATEGORY_SIDES = {
    "prod_merc": ("long", "short"),
    "swap": ("long", "short", "spread"),
    "m_money": ("long", "short", "spread"),
    "other_rept": ("long", "short", "spread"),
    "nonrept": ("long", "short"),
}
POSITION_FIELDS = ["open_interest"] + [
    f"{cat}_{side}" for cat, sides in CATEGORY_SIDES.items() for side in sides
]
FRAME_COLUMNS = ["as_of_date", "available_from", "market", "kind", "source_file", *POSITION_FIELDS]

_FILE_RE = re.compile(r"^COTHist(\d{4})\.csv$")
_YEAR_PREFIX_RE = re.compile(r"^COTHist(\d{4})(?!\d)")
_YYMMDD_RE = re.compile(r"^\d{6}$")
_MDY_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_INT_RE = re.compile(r"^-?\d+$")


@dataclass
class LayoutInfo:
    trailing_unnamed: bool
    name_diffs: list  # (index, reference name, name) where names differ


@dataclass
class FileReport:
    name: str
    year: int
    n_cols: int
    n_rows: int
    trailing_unnamed: bool
    matched: dict  # field -> column name used
    renamed: dict  # fields whose column name differs from the reference file
    name_diffs: list  # all header name differences vs reference, mapped or not
    market_counts: dict = field(default_factory=dict)  # (market, kind) -> rows


@dataclass
class LoadResult:
    futonly: pd.DataFrame
    combined: pd.DataFrame
    files: list
    warnings: list


def load_config(path: Path = CONFIG_PATH) -> dict:
    return load_toml(path)


def read_csv_strict(path: Path):
    """(header, rows) with every row the same length as the header."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        raise DataError(f"{path.name}: empty file")
    header, data = rows[0], rows[1:]
    for n, r in enumerate(data, start=1):
        if len(r) != len(header):
            raise DataError(f"{path.name}: record {n} has {len(r)} fields, header has {len(header)}")
    return header, data


def check_layout(header: list, ref_header: list) -> LayoutInfo:
    """Same column count as the reference, or exactly one extra unnamed trailing column."""
    trailing = False
    if len(header) == len(ref_header) + 1 and header[-1].strip() == "":
        trailing = True
        header = header[:-1]
    elif len(header) != len(ref_header):
        raise DataError(f"{len(header)} columns, reference has {len(ref_header)}")
    diffs = [(i, a, b) for i, (a, b) in enumerate(zip(ref_header, header)) if a != b]
    return LayoutInfo(trailing, diffs)


def resolve_columns(header: list, ref_header: list, column_map: dict) -> dict:
    """field -> column name: exactly one candidate present, at the reference index."""
    matched = {}
    for fld, candidates in column_map.items():
        present = [c for c in candidates if c in header]
        if len(present) != 1:
            raise DataError(f"field {fld}: expected exactly one of {candidates}, found {present}")
        name = present[0]
        if header.count(name) != 1:
            raise DataError(f"field {fld}: column {name!r} appears {header.count(name)} times")
        ref_present = [c for c in candidates if c in ref_header]
        if len(ref_present) != 1:
            raise DataError(f"field {fld}: reference header has {ref_present} of {candidates}")
        i, j = header.index(name), ref_header.index(ref_present[0])
        if i != j:
            raise DataError(f"field {fld}: {name!r} at index {i}, reference {ref_present[0]!r} at index {j}")
        matched[fld] = name
    return matched


def parse_yymmdd(s: str) -> date:
    s = s.strip()
    if not _YYMMDD_RE.match(s):
        raise DataError(f"bad YYMMDD date {s!r}")
    try:
        return date(2000 + int(s[:2]), int(s[2:4]), int(s[4:]))  # data starts 2011
    except ValueError as e:
        raise DataError(f"bad YYMMDD date {s!r}") from e


def parse_mdy(s: str) -> date:
    """Month-first M/D/YYYY, zero-padding optional."""
    m = _MDY_RE.match(s.strip())
    if not m:
        raise DataError(f"bad MM/DD/YYYY date {s!r}")
    try:
        return date(int(m[3]), int(m[1]), int(m[2]))
    except ValueError as e:
        raise DataError(f"bad MM/DD/YYYY date {s!r}") from e


def available_from(as_of: date, extra_lag_days: int = 0) -> date:
    """Monday after the first Friday strictly after as_of, plus extra_lag_days."""
    if extra_lag_days < 0:
        raise ValueError("extra_lag_days must be >= 0")
    to_friday = (4 - as_of.weekday()) % 7 or 7
    return as_of + timedelta(days=to_friday + 3 + extra_lag_days)


def _parse_record(row, idx, file_year):
    yymmdd, mdy = row[idx["date_yymmdd"]], row[idx["date_mdy"]]
    d = parse_yymmdd(yymmdd)
    if d != parse_mdy(mdy):
        raise DataError(f"date columns disagree: {yymmdd!r} vs {mdy!r}")
    if d.year != file_year:
        raise DataError(f"as-of year {d.year} differs from file year {file_year}")
    bad = [f for f in POSITION_FIELDS if not _INT_RE.match(row[idx[f]].strip())]
    if bad:
        raise DataError(f"missing or non-integer values in {bad}")
    return d, {f: int(row[idx[f]].strip()) for f in POSITION_FIELDS}


def _in_segment(market, d, segments):
    return any(
        s["name"] == market and s.get("first", date.min) <= d <= s.get("last", date.max)
        for s in segments
    )


def _read_file(p: Path, year: int, ref_header: list, ref_matched: dict, columns: dict):
    """(FileReport, header, rows) after the layout and column-mapping checks."""
    header, data = read_csv_strict(p)
    try:
        layout = check_layout(header, ref_header)
        matched = resolve_columns(header, ref_header, columns)
    except DataError as e:
        raise DataError(f"{p.name}: {e}") from e
    report = FileReport(
        name=p.name, year=year, n_cols=len(header), n_rows=len(data),
        trailing_unnamed=layout.trailing_unnamed, matched=matched,
        renamed={f: n for f, n in matched.items() if n != ref_matched[f]},
        name_diffs=layout.name_diffs,
    )
    return report, header, data


def _read_rows(files, cfg) -> LoadResult:
    """FutOnly and spliced Combined Brent rows from already checked files."""
    fut_name = cfg["markets"]["futonly"]
    segments = cfg["markets"]["combined"]
    names = {fut_name} | {s["name"] for s in segments}
    extra_lag = cfg["lag"]["extra_lag_days"]
    out = {"futonly": [], "combined": []}
    warnings = []
    for report, header, data in files:
        idx = {f: header.index(n) for f, n in report.matched.items()}
        counts = Counter()
        for n, row in enumerate(data, start=1):
            market = row[idx["market"]].strip()
            kind = row[idx["futonly_or_combined"]].strip()
            if market not in names:
                continue
            counts[(market, kind)] += 1
            if market == fut_name and kind == "FutOnly":
                target = "futonly"
            elif kind == "Combined":
                target = "combined"
            else:
                continue  # counted and reported, not used
            where = f"{report.name} record {n} ({market}, {kind})"
            try:
                d, values = _parse_record(row, idx, report.year)
                if target == "combined" and not _in_segment(market, d, segments):
                    raise DataError(f"as-of {d} is outside this market's Combined splice segment")
            except DataError as e:
                if target == "futonly":
                    raise DataError(f"{where}: {e}") from e
                warnings.append(f"{where}: {e}; row excluded")
                continue
            out[target].append({
                "as_of_date": d, "available_from": available_from(d, extra_lag),
                "market": market, "kind": kind, "source_file": report.name, **values,
            })
        report.market_counts = dict(sorted(counts.items()))

    frames = {
        k: pd.DataFrame(v, columns=FRAME_COLUMNS).sort_values("as_of_date", kind="stable").reset_index(drop=True)
        for k, v in out.items()
    }
    return LoadResult(frames["futonly"], frames["combined"], [r for r, _, _ in files], warnings)


def _reference(ref_dir: Path, cfg: dict):
    ref_path = Path(ref_dir) / cfg["reference_file"]
    if not ref_path.is_file():
        raise DataError(f"reference file {cfg['reference_file']} not found in {ref_dir}")
    ref_header, _ = read_csv_strict(ref_path)
    return ref_header, resolve_columns(ref_header, ref_header, cfg["columns"])


def load(raw_dir: Path, cfg: dict | None = None) -> LoadResult:
    """Load FutOnly and spliced Combined Brent series from all yearly files.

    Layout and column mapping are checked for every file before any row is read.
    """
    cfg = cfg or load_config()
    raw_dir = Path(raw_dir)
    ref_header, ref_matched = _reference(raw_dir, cfg)
    files = []
    for p in sorted(raw_dir.glob(cfg["file_glob"])):
        m = _FILE_RE.match(p.name)
        if not m:
            raise DataError(f"unexpected file name {p.name}")
        files.append(_read_file(p, int(m[1]), ref_header, ref_matched, cfg["columns"]))
    return _read_rows(files, cfg)


def load_file(path: Path, cfg: dict | None = None, ref_dir: Path | None = None) -> LoadResult:
    """Load one COT file of any name starting COTHist<year> (e.g. an archived copy).

    Same layout, column and row rules as `load`; the header is checked against the
    reference file in `ref_dir` (default data/raw/ice_cot/). Read-only.
    """
    cfg = cfg or load_config()
    path = Path(path)
    m = _YEAR_PREFIX_RE.match(path.name)
    if not m:
        raise DataError(f"{path.name}: file name must start with COTHist<year>")
    ref_dir = Path(ref_dir) if ref_dir is not None else paths.raw_dir(cfg["source_dir"])
    ref_header, ref_matched = _reference(ref_dir, cfg)
    return _read_rows([_read_file(path, int(m[1]), ref_header, ref_matched, cfg["columns"])], cfg)
