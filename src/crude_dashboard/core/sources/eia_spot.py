"""EIA Brent spot price file (RBRTE, daily): shared loader for every indicator.

Reads exactly the file it is given, read-only; callers pass data/raw/price/rbrted.xls
and never the archive folder (A30). The layout below is EIA's file format, not an
indicator setting, so it lives here as constants. Every cell is checked: sheet names,
title, source key and header rows, then one (date, price) pair per row. Any
deviation fails; nothing is skipped or filled. `load_with_release` also reads the
release date and the latest data date from fixed cells of the Contents sheet.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import xlrd

from crude_dashboard.core.errors import DataError

SHEET = "Data 1"
REQUIRED_SHEETS = ["Contents", "Data 1"]
TITLE_ROW = ["Back to Contents", "Data 1: Europe Brent Spot Price FOB (Dollars per Barrel)"]
SOURCE_KEY_ROW = ["Sourcekey", "RBRTE"]
HEADER_ROW = ["Date", "Europe Brent Spot Price FOB (Dollars per Barrel)"]
# Contents sheet: (row, column) of fixed labels and of the two dates (0-based)
CONTENTS_LABELS = {(5, 1): "Worksheet Name", (5, 5): "Latest Data for", (6, 1): "Data 1",
                   (8, 1): "Release Date:"}
CONTENTS_LATEST_CELL = (6, 5)
CONTENTS_RELEASE_CELL = (8, 2)
_MDY_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")

# xlrd cell types
_TEXT, _NUMBER, _DATE = xlrd.XL_CELL_TEXT, xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE
_N_COLS = 2


def _text_row(rows, i, expected, what):
    got = [v if t == _TEXT else None for t, v in rows[i]]
    if got != list(expected):
        raise DataError(f"{what} row (Excel row {i + 1}) is {got}, expected {list(expected)}")


def parse_sheet(sheet_names, rows, datemode: int) -> pd.DataFrame:
    """Check the fixed layout; return date (datetime.date) and price (float64), ascending.

    rows: the sheet's cells as lists of (xlrd cell type, value).
    """
    missing = [s for s in REQUIRED_SHEETS if s not in sheet_names]
    if missing:
        raise DataError(f"missing sheet(s) {missing}; found {list(sheet_names)}")
    for i, row in enumerate(rows):
        if len(row) != _N_COLS:
            raise DataError(f"Excel row {i + 1} has {len(row)} columns, expected {_N_COLS}")
    if len(rows) < 3:
        raise DataError("sheet too short for its three header rows")
    _text_row(rows, 0, TITLE_ROW, "title")
    _text_row(rows, 1, SOURCE_KEY_ROW, "source key")
    _text_row(rows, 2, HEADER_ROW, "header")
    if len(rows) == 3:
        raise DataError("no data rows")

    dates, prices = [], []
    for i, ((dt, dv), (pt, pv)) in enumerate(rows[3:], start=4):
        if dt != _DATE:
            raise DataError(f"Excel row {i}: date cell is not an Excel date: {dv!r}")
        if dv != int(dv):
            raise DataError(f"Excel row {i}: date {dv!r} has a time part")
        d = xlrd.xldate.xldate_as_datetime(dv, datemode).date()
        if d.weekday() >= 5:
            raise DataError(f"Excel row {i}: {d} is a weekend")
        if pt != _NUMBER or not isinstance(pv, float) or math.isnan(pv) or pv <= 0:
            raise DataError(f"Excel row {i}: price {pv!r} for {d} is not a positive number")
        if dates and d <= dates[-1]:
            raise DataError(f"Excel row {i}: dates must be strictly ascending: {dates[-1]} then {d}")
        dates.append(d)
        prices.append(pv)
    return pd.DataFrame({"date": pd.Series(dates, dtype="object"),
                         "price": pd.Series(prices, dtype="float64")})


@dataclass(frozen=True)
class ReleaseInfo:
    release_date: date  # "Release Date:" on the Contents sheet
    latest_data: date  # "Latest Data for" of sheet Data 1


def _contents_cell(rows, rc):
    r, c = rc
    if r >= len(rows) or c >= len(rows[r]):
        raise DataError(f"Contents sheet has no cell at Excel row {r + 1}, column {c + 1}")
    return rows[r][c]


def _contents_date(rows, rc, what):
    t, v = _contents_cell(rows, rc)
    m = _MDY_RE.match(v) if t == _TEXT else None
    if not m:
        raise DataError(f"Contents sheet: {what} {v!r} is not an M/D/YYYY date")
    try:
        return date(int(m[3]), int(m[1]), int(m[2]))
    except ValueError:
        raise DataError(f"Contents sheet: {what} {v!r} is not a valid date") from None


def parse_contents(rows) -> ReleaseInfo:
    """Release date and latest data date from the Contents sheet's fixed cells."""
    for rc, label in CONTENTS_LABELS.items():
        t, v = _contents_cell(rows, rc)
        if t != _TEXT or v != label:
            raise DataError(f"Contents sheet: Excel row {rc[0] + 1}, column {rc[1] + 1} is {v!r}, "
                            f"expected {label!r}")
    return ReleaseInfo(release_date=_contents_date(rows, CONTENTS_RELEASE_CELL, "Release Date"),
                       latest_data=_contents_date(rows, CONTENTS_LATEST_CELL, "Latest Data for"))


def check_latest(prices: pd.DataFrame, info: ReleaseInfo):
    last = prices["date"].iloc[len(prices) - 1]
    if info.latest_data != last:
        raise DataError(f"Contents 'Latest Data for' is {info.latest_data}, but the last data row is {last}")


def _read_book(path: Path):
    path = Path(path)
    if not path.is_file():
        raise DataError(f"price file not found: {path}")
    with open(path, "rb") as fh:  # the only file opened; xlrd parses the bytes
        content = fh.read()
    try:
        book = xlrd.open_workbook(file_contents=content, on_demand=True)
    except Exception as e:  # xlrd raises several types for a corrupt file
        raise DataError(f"cannot read {path}: {e}") from e
    names = book.sheet_names()
    if SHEET not in names:
        raise DataError(f"missing sheet(s) {[SHEET]}; found {names}")
    return book, names


def _rows(book, name):
    sheet = book.sheet_by_name(name)
    return [[(c.ctype, c.value) for c in sheet.row(i)] for i in range(sheet.nrows)]


def load_prices(path: Path) -> pd.DataFrame:
    book, names = _read_book(path)
    return parse_sheet(names, _rows(book, SHEET), book.datemode)


def load_with_release(path: Path) -> tuple[pd.DataFrame, ReleaseInfo]:
    """Prices plus Contents release info; fails if 'Latest Data for' is not the last row."""
    book, names = _read_book(path)
    prices = parse_sheet(names, _rows(book, SHEET), book.datemode)
    info = parse_contents(_rows(book, "Contents"))
    check_latest(prices, info)
    return prices, info
