"""Readers for the EIA weekly stocks files (inventory I1.1): read-only, layout checked.

Four readers, each standard library or xlrd only, each checking the layout cell by cell and
raising DataError on anything it does not recognise (never guessing, never filling):
- EIA dnav "Download Series History" .xls files (items 1-3): Contents sheet (title, release
  date, latest data date, series count) and Data 1 (Sourcekey row, name row, one row per
  week), returned long as series_id, name, date, value (Int64, thousand barrels).
- The WPSR issue index page saved as HTML (item 5): one record per issue, with its release
  date, its data week (the page's own "Data ending" cell) and its folder (A132 finding 6).
- An issue's Table 4 CSV (item 6, A132): week dates and the latest-week and previous-week
  values of each row (previous week added in I1.1b, A141), converted from million to thousand
  barrels exactly.
- wpsr_notes.pdf (item 4): its text, through the PDF's ToUnicode maps (zlib only).
Loaders read data/raw/eia_wpsr/ and data/raw/eia_wpsr_checks/ only, never an archive folder.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
import zlib

import pandas as pd
import xlrd

from crude_dashboard.core import paths
from crude_dashboard.core.config import load_toml
from crude_dashboard.core.errors import DataError

CONFIG_PATH = Path(__file__).with_name("config.toml")


def load_config() -> dict:
    return load_toml(CONFIG_PATH)


# ---------------------------------------------------------------- dnav .xls files

_EMPTY, _TEXT, _NUMBER, _DATE = (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_TEXT, xlrd.XL_CELL_NUMBER,
                                 xlrd.XL_CELL_DATE)
_MDY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
# EIA's Contents layout: (row, column), 0-based, and the fixed label each holds
CONTENTS_LABELS = {(1, 1): "Workbook Contents", (5, 1): "Worksheet Name", (5, 2): "Description",
                   (5, 3): "# Of Series", (5, 4): "Frequency", (5, 5): "Latest Data for",
                   (6, 1): "Data 1", (6, 4): "Weekly", (8, 1): "Release Date:"}
CONTENTS_TITLE, CONTENTS_COUNT = (2, 1), (6, 3)
CONTENTS_LATEST, CONTENTS_RELEASE = (6, 5), (8, 2)


@dataclass(frozen=True)
class DnavFile:
    path: str
    title: str
    release_date: date
    latest_data: date
    n_series: int
    values: pd.DataFrame  # series_id, name, date, value (Int64)


def _cell(rows, rc, what):
    r, c = rc
    if r >= len(rows) or c >= len(rows[r]):
        raise DataError(f"{what}: no cell at Excel row {r + 1}, column {c + 1}")
    return rows[r][c]


def _mdy(text, what) -> date:
    m = _MDY.match(text)
    if not m:
        raise DataError(f"{what} {text!r} is not an M/D/YYYY date")
    try:
        return date(int(m[3]), int(m[1]), int(m[2]))
    except ValueError:
        raise DataError(f"{what} {text!r} is not a valid date") from None


def parse_contents(rows) -> tuple[str, date, date, int]:
    """Title, release date, latest data date and series count from the Contents sheet."""
    for rc, label in CONTENTS_LABELS.items():
        t, v = _cell(rows, rc, "Contents sheet")
        if t != _TEXT or v != label:
            raise DataError(f"Contents sheet: Excel row {rc[0] + 1}, column {rc[1] + 1} is {v!r}, "
                            f"expected {label!r}")
    out = []
    for rc, what in ((CONTENTS_TITLE, "title"), (CONTENTS_RELEASE, "Release Date"),
                     (CONTENTS_LATEST, "Latest Data for")):
        t, v = _cell(rows, rc, "Contents sheet")
        if t != _TEXT or not v.strip():
            raise DataError(f"Contents sheet: {what} cell is {v!r}")
        out.append(v)
    t, n = _cell(rows, CONTENTS_COUNT, "Contents sheet")
    if t != _NUMBER or n != int(n) or n < 1:
        raise DataError(f"Contents sheet: '# Of Series' is {n!r}")
    return (out[0].strip(), _mdy(out[1], "Contents Release Date"),
            _mdy(out[2], "Contents Latest Data for"), int(n))


def parse_data_sheet(rows, datemode: int, title: str) -> pd.DataFrame:
    """Data 1 sheet -> long frame series_id, name, date, value (Int64). Blanks are skipped."""
    if len(rows) < 4:
        raise DataError("Data 1 has no data rows")
    width = len(rows[0])
    if width < 2 or any(len(r) != width for r in rows):
        raise DataError("Data 1 rows differ in width")
    t0 = [v if t == _TEXT else None for t, v in rows[0]]
    if t0[0] != "Back to Contents" or (t0[1] or "").rstrip() != f"Data 1: {title}":
        raise DataError(f"Data 1 title row is {t0[:2]}, expected ['Back to Contents', 'Data 1: {title}']")
    if any(t != _EMPTY for t, _ in rows[0][2:]):
        raise DataError("Data 1 title row has extra cells")
    ids, names = rows[1], rows[2]
    if ids[0] != (_TEXT, "Sourcekey") or names[0] != (_TEXT, "Date"):
        raise DataError(f"Data 1 rows 2-3 start {ids[0][1]!r}, {names[0][1]!r}, "
                        "expected 'Sourcekey', 'Date'")
    sid, snm = [], []
    for c in range(1, width):
        (ti, vi), (tn, vn) = ids[c], names[c]
        if ti != _TEXT or tn != _TEXT or not vi.strip() or not vn.strip():
            raise DataError(f"Data 1 column {c + 1}: Sourcekey {vi!r} / name {vn!r} not both text")
        sid.append(vi)
        snm.append(vn)
    if len(set(sid)) != len(sid):
        raise DataError(f"Data 1: duplicate Sourcekeys {sid}")
    out_id, out_name, out_date, out_val = [], [], [], []
    prev = None
    for i, row in enumerate(rows[3:], start=4):
        dt_, dv = row[0]
        if dt_ != _DATE or dv != int(dv):
            raise DataError(f"Data 1 Excel row {i}: date cell {dv!r} is not a whole Excel date")
        d = xlrd.xldate.xldate_as_datetime(dv, datemode).date()
        if prev is not None and d <= prev:
            raise DataError(f"Data 1 Excel row {i}: dates not strictly ascending ({prev} then {d})")
        prev = d
        for c in range(1, width):
            t, v = row[c]
            if t == _EMPTY:
                continue
            if t != _NUMBER or v != v or v < 0 or v != int(v):
                raise DataError(f"Data 1 Excel row {i}, {sid[c - 1]}: {v!r} is not a "
                                "non-negative whole number of thousand barrels")
            out_id.append(sid[c - 1])
            out_name.append(snm[c - 1])
            out_date.append(d)
            out_val.append(int(v))
    return pd.DataFrame({"series_id": out_id, "name": out_name,
                         "date": pd.Series(out_date, dtype="object"),
                         "value": pd.array(out_val, dtype="Int64")})


def _sheet_rows(sheet):
    return [[(c.ctype, c.value) for c in sheet.row(r)] for r in range(sheet.nrows)]


def read_dnav(path: Path) -> DnavFile:
    wb = xlrd.open_workbook(str(path))
    if wb.sheet_names() != ["Contents", "Data 1"]:
        raise DataError(f"{path.name}: sheets {wb.sheet_names()}, expected ['Contents', 'Data 1']")
    title, release, latest, n = parse_contents(_sheet_rows(wb.sheet_by_name("Contents")))
    values = parse_data_sheet(_sheet_rows(wb.sheet_by_name("Data 1")), wb.datemode, title)
    if values["series_id"].nunique() != n:
        raise DataError(f"{path.name}: {values['series_id'].nunique()} series with values, "
                        f"Contents says {n}")
    last = max(values["date"])
    if last != latest:
        raise DataError(f"{path.name}: last data date {last}, Contents 'Latest Data for' {latest}")
    return DnavFile(path.name, title, release, latest, n, values)


def merge_series(files: list[DnavFile]) -> pd.DataFrame:
    """One long frame over all files; a series in several files must agree name and value."""
    allv = pd.concat([f.values.assign(file=f.path) for f in files], ignore_index=True)
    names = allv.groupby("series_id")["name"].nunique()
    if (names > 1).any():
        raise DataError(f"series with different names across files: {list(names[names > 1].index)}")
    vals = allv.groupby(["series_id", "date"])["value"].nunique()
    if (vals > 1).any():
        bad = vals[vals > 1].index[:5].tolist()
        raise DataError(f"same series and week with different values across files: {bad}")
    for sid, g in allv.groupby("series_id"):
        sets = {f: frozenset(x["date"]) for f, x in g.groupby("file")}
        if len(set(sets.values())) > 1:
            raise DataError(f"{sid}: files differ in which weeks have a value: {sorted(sets)}")
    out = allv.drop_duplicates(["series_id", "date"]).drop(columns="file")
    return out.sort_values(["series_id", "date"], ignore_index=True)


def load_series(cfg: dict | None = None, raw: Path | None = None):
    """Read every configured series file; returns (files, long frame)."""
    cfg = cfg or load_config()
    w = cfg["wpsr"]
    raw = raw or paths.raw_dir(w["source_dir"])
    files = []
    for name in w["series_files"]:
        p = raw / name
        if not p.is_file():
            raise DataError(f"missing raw file {p}")
        files.append(read_dnav(p))
    return files, merge_series(files)


# ---------------------------------------------------------------- issue index (HTML)

MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September",
     "October", "November", "December"], start=1)}
_FOLDER = re.compile(r"^/petroleum/supply/weekly/archive/(\d{4})/(\d{4})_(\d{2})_(\d{2})(_data)?/"
                     r"wpsr_\2_\3_\4(_data)?\.(?:php|html)$")
_YEAR = re.compile(r"^\d{4}$")


@dataclass(frozen=True)
class Issue:
    release_date: date
    data_week: date
    folder_date: date
    irregular: bool  # folder name ends _data: folder date is the data week (A132 finding 6)
    href: str


@dataclass(frozen=True)
class IndexRead:
    issues: list
    implicit_rows: int  # rows whose opening <tr> is missing (A132 finding 6)


class _Cells(HTMLParser):
    """Rows of (text, href) cells from the archive table(s) of class 'contable'."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.rows, self.row, self.cell, self.href = [], None, None, None
        self.implicit = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            if self.depth or "contable" in (a.get("class") or "").split():
                self.depth += 1
            return
        if not self.depth:
            return
        if tag == "tr":
            self._end_row()
            self.row = []
        elif tag == "td":
            if self.row is None:  # a cell outside any row: EIA left out the <tr>
                self.implicit += 1
                self.row = []
            self.cell, self.href = [], None
        elif tag == "a" and self.cell is not None and "href" in a:
            if self.href is not None:
                raise DataError("index: a cell holds two links")
            self.href = a["href"]

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == "td" and self.cell is not None:
            self.row.append(("".join(self.cell).strip(), self.href))
            self.cell = None
        elif tag == "tr":
            self._end_row()
        elif tag == "thead":
            self._end_row()
            self.rows.append("BLOCK")
        elif tag == "table":
            self._end_row()
            self.depth -= 1

    def handle_data(self, data):
        if self.depth and self.cell is not None:
            self.cell.append(data)

    def _end_row(self):
        if self.row:
            self.rows.append(self.row)
        self.row = None


def _week(text: str, release: date, what: str) -> date:
    m = re.match(r"^(\d{1,2})/(\d{1,2})$", text)
    try:
        if m:
            mo, d = int(m[1]), int(m[2])
            return date(release.year if mo <= release.month else release.year - 1, mo, d)
        if re.match(r"^\d{1,2}$", text):
            return date(release.year, release.month, int(text))
    except ValueError:
        pass
    raise DataError(f"index: {what}: 'Data ending' {text!r} is not D or M/D")


def parse_index(html: str) -> IndexRead:
    """Every issue in the archive table, each checked; anything unrecognised stops."""
    p = _Cells()
    p.feed(html)
    p.close()
    issues, years, month, in_block = [], None, None, False
    for row in p.rows:
        if row == "BLOCK":
            years, month, in_block = None, None, True
            continue
        if not in_block:
            raise DataError(f"index: row before any year block: {row}")
        texts = [t for t, _ in row]
        if years is None:  # the year row: an empty cell, then one cell per year column
            if texts[0] or len(row) < 2 or any(t and not _YEAR.match(t) for t in texts[1:]):
                raise DataError(f"index: expected a year row, got {texts}")
            years = [int(t) if t else None for t in texts[1:]]
            continue
        if len(row) != 1 + 2 * len(years):
            raise DataError(f"index: row of {len(row)} cells under years {years}: {texts}")
        label = texts[0]
        pairs = [row[1 + 2 * k: 3 + 2 * k] for k in range(len(years))]
        if all(tuple(t for t, _ in pr) in (("Release date", "Data ending"), ("", "")) for pr in pairs) \
                and not label and any(pr[0][0] for pr in pairs):
            continue  # the column heading row
        if label:
            if label not in MONTHS:
                raise DataError(f"index: row label {label!r} is not a month")
            month = MONTHS[label]
        for k, ((rt, href), (wt, wh)) in enumerate(pairs):
            if href is None:
                if rt or wt or wh:
                    raise DataError(f"index: cell pair without a link: {rt!r}, {wt!r}")
                continue
            if years[k] is None or month is None or wh is not None:
                raise DataError(f"index: link {href} outside a year/month or with a linked week")
            f = _FOLDER.match(href)
            if not f or not re.match(r"^\d{1,2}$", rt):
                raise DataError(f"index: link {href!r} / text {rt!r} not in the archive pattern")
            try:
                release = date(years[k], month, int(rt))
            except ValueError:
                raise DataError(f"index: release day {rt!r} invalid in {years[k]}-{month}") from None
            folder = date(int(f[2]), int(f[3]), int(f[4]))
            week = _week(wt, release, href)
            irregular = bool(f[5])
            if irregular != bool(f[6]):
                raise DataError(f"index: {href}: folder and file name disagree on _data")
            if int(f[1]) != folder.year:
                raise DataError(f"index: {href}: year folder differs from the issue folder")
            if irregular:
                if folder != week:
                    raise DataError(f"index: {href}: _data folder date {folder} is not the data week {week}")
            elif folder != release:
                raise DataError(f"index: {href}: folder date {folder} is not the release date {release}")
            if not week < release:
                raise DataError(f"index: {href}: data week {week} not before release {release}")
            issues.append(Issue(release, week, folder, irregular, href))
    if not issues:
        raise DataError("index: no issues found")
    issues.sort(key=lambda i: (i.release_date, i.data_week))
    return IndexRead(issues, p.implicit)


def read_index(path: Path) -> IndexRead:
    return parse_index(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Table 4 CSV

_T4_NAME = re.compile(r"^wpsr_issue_(\d{4})-(\d{2})-(\d{2})_table4\.csv$")
_T4_NUM = re.compile(r"^-?\d{1,3}(,\d{3})*\.\d{3}$")
_T4_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2})$")
T4_HEADER = ["STUB_1", None, None, "Difference", None, "Percent Change", None, "Percent Change"]


@dataclass(frozen=True)
class Table4:
    file: str
    issue_date: date      # from the file name
    latest_week: date
    previous_week: date
    latest: dict          # row label -> thousand barrels (int) or None ("not available")
    previous: dict        # same, the previous-week column (A141)


def _t4_date(text, what):
    m = _T4_DATE.match(text)
    if not m:
        raise DataError(f"Table 4: {what} {text!r} is not M/D/YY")
    return date(2000 + int(m[3]), int(m[1]), int(m[2]))


def parse_table4(text: str, rows_expected: list, scale: int, not_available: str,
                 file: str, issue_date: date) -> Table4:
    lines = list(csv.reader(io.StringIO(text, newline="")))
    if not lines or len(lines[0]) != len(T4_HEADER):
        raise DataError(f"{file}: header is {lines[:1]}")
    head = lines[0]
    for want, got in zip(T4_HEADER, head):
        if want is not None and got != want:
            raise DataError(f"{file}: header cell {got!r}, expected {want!r}")
    weeks = [_t4_date(head[i], f"{file} header") for i in (1, 2, 4, 6)]
    if weeks[0] - weeks[1] != timedelta(days=7):
        raise DataError(f"{file}: latest week {weeks[0]} and previous week {weeks[1]} not 7 days apart")
    labels = [ln[0].strip() if ln else "" for ln in lines[1:]]
    if labels != list(rows_expected):
        raise DataError(f"{file}: row labels {labels} differ from the configured list")
    latest, previous = {}, {}
    for ln in lines[1:]:
        if len(ln) != len(T4_HEADER):
            raise DataError(f"{file}: row {ln[0]!r} has {len(ln)} cells")
        for col, what, out in ((1, "latest", latest), (2, "previous", previous)):
            out[ln[0].strip()] = _t4_value(ln[col], scale, not_available, f"{file}: row {ln[0]!r} {what}")
    return Table4(file, issue_date, weeks[0], weeks[1], latest, previous)


def _t4_value(v: str, scale: int, not_available: str, what: str):
    if v == not_available:
        return None
    if not _T4_NUM.match(v):
        raise DataError(f"{what} value {v!r} is not a 3-decimal number")
    x = Decimal(v.replace(",", "")) * scale
    if x != x.to_integral_value() or x < 0:
        raise DataError(f"{what} value {v!r} is not whole thousand barrels")
    return int(x)


def read_table4(path: Path, cfg: dict) -> Table4:
    m = _T4_NAME.match(path.name)
    if not m:
        raise DataError(f"{path.name}: not named wpsr_issue_YYYY-MM-DD_table4.csv")
    t4 = cfg["wpsr"]["table4"]
    try:
        text = path.read_bytes().decode(t4["encoding"])
    except UnicodeDecodeError as e:
        raise DataError(f"{path.name}: not {t4['encoding']}: {e}") from None
    return parse_table4(text, t4["rows"], t4["scale"], t4["not_available"], path.name,
                        date(int(m[1]), int(m[2]), int(m[3])))


def load_issues(cfg: dict | None = None, checks: Path | None = None) -> list[Table4]:
    cfg = cfg or load_config()
    checks = checks or paths.raw_dir(cfg["wpsr"]["checks_dir"])
    files = sorted(checks.glob(cfg["wpsr"]["issue_glob"]))
    if not files:
        raise DataError(f"no issue files {cfg['wpsr']['issue_glob']} in {checks}")
    return [read_table4(p, cfg) for p in files]


# ---------------------------------------------------------------- notes PDF (text only)

def _pdf_objects(data: bytes) -> dict:
    return {int(m[1]): m[2] for m in re.finditer(rb"(\d+) 0 obj(.*?)endobj", data, re.S)}


def _pdf_stream(body: bytes):
    m = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
    if not m:
        return None
    if b"/FlateDecode" not in body:
        return m[1]
    try:
        return zlib.decompress(m[1])
    except zlib.error:
        raise DataError("notes PDF: a FlateDecode stream does not decompress") from None


def _cmap(s: bytes) -> tuple[int, dict]:
    """(code width in hex digits, code -> text) from a ToUnicode CMap stream."""
    ranges = re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
                        b"".join(re.findall(rb"begincodespacerange(.*?)endcodespacerange", s, re.S)))
    widths = {len(x) for r in ranges for x in r}
    if len(widths) != 1 or widths & {0}:
        raise DataError(f"notes PDF: ToUnicode code-space widths {sorted(widths)} not one fixed width")
    mp = {}
    for blk in re.findall(rb"beginbfchar(.*?)endbfchar", s, re.S):
        for a, u in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
            mp[int(a, 16)] = bytes.fromhex(u.decode()).decode("utf-16-be")
    for blk in re.findall(rb"beginbfrange(.*?)endbfrange", s, re.S):
        for a, z, u in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
            for k in range(int(a, 16), int(z, 16) + 1):
                mp[k] = chr(int(u, 16) + k - int(a, 16))
    return widths.pop(), mp


def pdf_text(data: bytes) -> str:
    """Text of a PDF whose fonts all carry ToUnicode maps (Chrome's print output).

    Font resource names are resolved to their ToUnicode map; a code with no map entry, or a
    font name with no map, stops (the text would be guessed otherwise).
    """
    if not data.startswith(b"%PDF-"):
        raise DataError("notes PDF: not a PDF file")
    objs = _pdf_objects(data)
    font_maps = {}
    for n, body in objs.items():
        m = re.search(rb"/ToUnicode (\d+) 0 R", body)
        if m:
            s = _pdf_stream(objs.get(int(m[1]), b""))
            if s is None:
                raise DataError(f"notes PDF: ToUnicode object {m[1].decode()} has no stream")
            font_maps[n] = _cmap(s)
    names = {}
    for body in objs.values():
        for fd in re.findall(rb"/Font\s*<<(.*?)>>", body, re.S):
            for fn, fo in re.findall(rb"/(\S+?)\s+(\d+) 0 R", fd):
                if int(fo) in font_maps:
                    names[fn] = font_maps[int(fo)]
    out = []
    tok = re.compile(rb"/(\S+)\s+[\d.]+\s+Tf|<([0-9A-Fa-f]*)>\s*Tj|\[(.*?)\]\s*TJ", re.S)
    for n in sorted(objs):
        s = _pdf_stream(objs[n])
        if not s or b"BT" not in s or b"beginbfchar" in s:
            continue
        cur = None
        for t in tok.finditer(s):
            if t[1] is not None:
                if t[1] not in names:
                    raise DataError(f"notes PDF: font {t[1].decode()} has no ToUnicode map")
                cur = names[t[1]]
                continue
            hexes = [t[2]] if t[2] is not None else re.findall(rb"<([0-9A-Fa-f]*)>", t[3])
            if cur is None:
                raise DataError("notes PDF: text shown before any font is set")
            width, cmap = cur
            for h in hexes:
                h = h.decode()
                if len(h) % width:
                    raise DataError(f"notes PDF: text code {h!r} is not a multiple of {width} hex digits")
                for i in range(0, len(h), width):
                    code = int(h[i:i + width], 16)
                    if code not in cmap:
                        raise DataError(f"notes PDF: code {code:#06x} has no Unicode mapping")
                    out.append(cmap[code])
    if not out:
        raise DataError("notes PDF: no text found")
    return "".join(out)


def squash(text: str) -> str:
    """Text with all whitespace removed and full-width digits made ASCII, for quote matching."""
    text = text.translate({0xFF10 + i: 0x30 + i for i in range(10)})
    return re.sub(r"\s+", "", text)
