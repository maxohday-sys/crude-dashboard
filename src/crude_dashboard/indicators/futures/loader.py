"""Bloomberg futures workbook loader: strict layout, values and archive checks.

Reads the raw workbook read-only (openpyxl read_only mode, values as stored). Every
structural problem stops the build with DataError. "#N/A N/A" becomes None; nothing
is filled. Layout (docs/brent_futures_spec.md, "Bloomberg pull of 28 Oct 2026"):

- contract_tickers: A1:C1 ticker, delivery_month, last_tradeable_dt; E1
  "pull_end_date", F1 the pull end as a true date; one row per ticker below, expiry as
  text dd/mm/yyyy, nothing in columns D to F.
- Pull: one 4-column block per ticker in table order; row 1 the ticker in all four
  cells, row 2 Date, PX_LAST, PX_VOLUME, OPEN_INT; data from row 3, contiguous, nothing
  below a block's last row.

load_pull() is the build's reader: layout rules, the ticker range from config.toml,
the identical archive copy and contract_tickers.csv. read_workbook() applies the same
layout and value rules to any pull (for example an archived one, which may end at an
earlier ticker), taking the last ticker from the workbook's own table; it does not
need the archive copy or the CSV.
"""
from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import openpyxl

from crude_dashboard.core.config import load_toml
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import contracts

CONFIG_PATH = Path(__file__).with_name("config.toml")

SHEETS = ["contract_tickers", "Pull"]
CT_HEADER = ("ticker", "delivery_month", "last_tradeable_dt")
FIELDS = ("PX_LAST", "PX_VOLUME", "OPEN_INT")
BLOCK_HEADER = ("Date", *FIELDS)

_NAME_RE = re.compile(r"^bloomberg_futures_asof_(\d{4}-\d{2}-\d{2})\.xlsx$")


@dataclass(frozen=True)
class ContractRow:
    ticker: str
    delivery_month: str
    expiry_bbg: date


@dataclass(frozen=True)
class RawRow:
    date: date
    px: float | None
    vol: int | None
    oi: int | None


@dataclass
class RawPull:
    path: Path
    as_of: date
    sha256: str
    contracts: list
    blocks: dict  # ticker -> list[RawRow]; empty list for an empty block
    na_counts: dict = field(default_factory=dict)  # field -> "#N/A N/A" cells

    @property
    def n_rows(self) -> int:
        return sum(len(b) for b in self.blocks.values())


def load_config(path: Path = CONFIG_PATH) -> dict:
    return load_toml(path)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_current_pull(raw_dir: Path, cfg: dict) -> Path:
    files = sorted(Path(raw_dir).glob(cfg["file_glob"]))
    if not files:
        raise DataError(f"no file matching {cfg['file_glob']} in {raw_dir}")
    if len(files) > 1:
        raise DataError(f"more than one pull in {raw_dir}: {[f.name for f in files]}")
    return files[0]


def _as_of_from_name(path: Path) -> date:
    m = _NAME_RE.match(path.name)
    if not m:
        raise DataError(f"file name {path.name!r} does not match bloomberg_futures_asof_YYYY-MM-DD.xlsx")
    return date.fromisoformat(m[1])


def _check_archive(path: Path, digest: str, cfg: dict):
    copy = path.parent.parent / cfg["archive_dir"] / path.name
    if not copy.is_file():
        raise DataError(f"archive copy missing: {copy}")
    if sha256(copy) != digest:
        raise DataError(f"archive copy differs from {path.name}: {copy}")


def _true_date(v, where: str) -> date:
    if not isinstance(v, datetime):
        raise DataError(f"{where}: expected a true date, got {type(v).__name__} {v!r}")
    if v.time() != datetime.min.time():
        raise DataError(f"{where}: date has a time part {v!r}")
    return v.date()


def _rows(ws) -> list:
    width = ws.max_column or 0
    out = []
    for r in ws.iter_rows(values_only=True):
        r = tuple(r) + (None,) * (width - len(r))
        out.append(r)
    return out


def _no_formulas(rows: list, sheet: str):
    for i, r in enumerate(rows, start=1):
        for j, v in enumerate(r, start=1):
            if isinstance(v, str) and v.startswith("="):
                raise DataError(f"{sheet}: formula in row {i} column {j}: values must be frozen")


def _read_contracts(rows: list, as_of: date, cfg: dict, last_ticker: str) -> list:
    if not rows:
        raise DataError("contract_tickers: empty sheet")
    head = rows[0]
    if tuple(head[:3]) != CT_HEADER:
        raise DataError(f"contract_tickers header {head[:3]!r}, expected {CT_HEADER!r}")
    if len(head) < 6 or head[3] is not None or head[4] != "pull_end_date" or any(v is not None for v in head[6:]):
        raise DataError(f"contract_tickers: row 1 must be {CT_HEADER} + E1 'pull_end_date' + F1 date: {head!r}")
    f1 = _true_date(head[5], "contract_tickers F1 pull_end_date")
    if f1 != as_of:
        raise DataError(f"pull_end_date {f1} in F1 differs from the file name date {as_of}")
    expected = contracts.ticker_sequence(cfg["first_ticker"], last_ticker)
    body = [r for r in rows[1:] if any(v is not None for v in r)]
    if len(rows) - 1 != len(body):
        raise DataError("contract_tickers: blank row inside the table")
    out = []
    for i, r in enumerate(body, start=2):
        if any(v is not None for v in r[3:]):
            raise DataError(f"contract_tickers row {i}: unexpected values in columns D onward: {r[3:]!r}")
        t, dm, e = r[:3]
        if i - 2 >= len(expected) or t != expected[i - 2]:
            raise DataError(f"contract_tickers row {i}: ticker {t!r}, expected "
                            f"{expected[i - 2] if i - 2 < len(expected) else 'end of table'}")
        if dm != contracts.delivery_month_text(t):
            raise DataError(f"contract_tickers row {i}: {t} delivery_month {dm!r}")
        try:
            exp = contracts.parse_expiry_text(e)
        except DataError as err:
            raise DataError(f"contract_tickers row {i} ({t}): {err} (last_tradeable_dt must be text)") from err
        if exp >= date(*contracts.parse_ticker(t), 1):
            raise DataError(f"contract_tickers {t}: expiry {exp} not before delivery month")
        if out and exp <= out[-1].expiry_bbg:
            raise DataError(f"contract_tickers {t}: expiry {exp} not after {out[-1].ticker}'s")
        out.append(ContractRow(t, dm, exp))
    if len(out) != len(expected):
        raise DataError(f"contract_tickers: {len(out)} tickers, expected {len(expected)} "
                        f"({cfg['first_ticker']} to {last_ticker})")
    return out


def _check_ticker_csv(path: Path, table: list):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    want = [["ticker", "delivery_month"]] + [[c.ticker, c.delivery_month] for c in table]
    if rows != want:
        raise DataError(f"{path.name} differs from the workbook's contract_tickers sheet")


def _value(v, fld: str, where: str, na: str, counts: dict):
    if isinstance(v, str):
        if v == na:
            counts[fld] += 1
            return None
        raise DataError(f"{where} {fld}: unexpected text {v!r} (only {na!r} means blank)")
    if isinstance(v, bool) or v is None:
        raise DataError(f"{where} {fld}: bad value {v!r}")
    if fld == "PX_LAST":
        if not isinstance(v, (int, float)) or not v > 0:
            raise DataError(f"{where} PX_LAST: bad value {v!r}")
        return float(v)
    if not isinstance(v, int) or v < 0:
        raise DataError(f"{where} {fld}: bad value {v!r} (expected a non-negative integer)")
    return v


def _read_blocks(rows: list, table: list, as_of: date, cfg: dict) -> tuple:
    n = len(table)
    if len(rows) < 2:
        raise DataError("Pull: fewer than 2 rows")
    width = len(rows[0])
    if width != 4 * n:
        raise DataError(f"Pull: {width} columns, expected {4 * n} ({n} blocks of 4)")
    na = cfg["na_token"]
    counts = {f: 0 for f in FIELDS}
    blocks = {}
    for b, c in enumerate(table):
        col = 4 * b
        if any(rows[0][col + j] != c.ticker for j in range(4)):
            raise DataError(f"Pull block {b + 1}: ticker row {rows[0][col:col + 4]!r}, expected {c.ticker}")
        if tuple(rows[1][col:col + 4]) != BLOCK_HEADER:
            raise DataError(f"Pull block {b + 1} ({c.ticker}): header {rows[1][col:col + 4]!r}")
        out, ended, prev = [], False, None
        for i, r in enumerate(rows[2:], start=3):
            cells = r[col:col + 4]
            if cells[0] is None:
                if any(v is not None for v in cells):
                    where = " below the block's end" if ended else ""
                    raise DataError(f"Pull {c.ticker} row {i}: values without a date{where}")
                ended = True
                continue
            if ended:
                raise DataError(f"Pull {c.ticker} row {i}: data below the block's end")
            where = f"Pull {c.ticker} row {i}"
            d = _true_date(cells[0], f"{where} date")
            if d.weekday() >= 5:
                raise DataError(f"{where}: weekend date {d}")
            if prev is not None and d <= prev:
                raise DataError(f"{where}: date {d} not after {prev}")
            if d > as_of:
                raise DataError(f"{where}: date {d} after the pull end {as_of}")
            if d > c.expiry_bbg:
                raise DataError(f"{where}: date {d} after expiry {c.expiry_bbg}")
            px, vol, oi = (_value(v, f, where, na, counts) for v, f in zip(cells[1:], FIELDS))
            out.append(RawRow(d, px, vol, oi))
            prev = d
        blocks[c.ticker] = out
    return blocks, counts


def _workbook_last_ticker(ct_rows: list) -> str:
    """The ticker in column A of the table's last non-blank row."""
    body = [r for r in ct_rows[1:] if any(v is not None for v in r)]
    if not body:
        raise DataError("contract_tickers: no tickers")
    contracts.parse_ticker(body[-1][0])
    return body[-1][0]


def _read(path: Path, cfg: dict, layout_only: bool) -> RawPull:
    path = Path(path)
    as_of = _as_of_from_name(path)
    digest = sha256(path)
    if not layout_only:
        _check_archive(path, digest, cfg)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=False)
    try:
        if wb.sheetnames != SHEETS:
            raise DataError(f"sheets {wb.sheetnames}, expected {SHEETS}")
        ct_rows = _rows(wb["contract_tickers"])
        pull_rows = _rows(wb["Pull"])
    finally:
        wb.close()
    _no_formulas(ct_rows, "contract_tickers")
    _no_formulas(pull_rows, "Pull")
    last = _workbook_last_ticker(ct_rows) if layout_only else cfg["last_ticker"]
    table = _read_contracts(ct_rows, as_of, cfg, last)
    if not layout_only:
        _check_ticker_csv(path.parent / cfg["ticker_list_file"], table)
    blocks, counts = _read_blocks(pull_rows, table, as_of, cfg)
    if sha256(path) != digest:
        raise DataError(f"{path.name} changed while being read")
    return RawPull(path, as_of, digest, table, blocks, counts)


def load_pull(path: Path, cfg: dict | None = None) -> RawPull:
    """The build's reader: every layout rule plus the config ticker range, the
    identical archive copy and contract_tickers.csv."""
    return _read(path, cfg or load_config(), layout_only=False)


def read_workbook(path: Path, cfg: dict | None = None) -> RawPull:
    """Same layout and value rules as load_pull, for any pull: the table must start
    at config first_ticker and run without gaps to the workbook's own last ticker. No
    archive copy or contract_tickers.csv is needed. Read-only."""
    return _read(path, cfg or load_config(), layout_only=True)
