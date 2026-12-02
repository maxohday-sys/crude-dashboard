"""EIA STEO reader and checks (inventory I1.2): release vintages of the inventory rows.

Reads each sample release in data/raw/eia_steo/ (EIA's "monthly data tables" workbooks, .xls
through xlrd or .xlsx through openpyxl), checking the layout cell by cell and raising DataError
on anything it does not recognise (never guessing, never filling):
- the release month from the Dates sheet ("Forecast Month"), equal to the file name's; the
  release date from steo_release_dates.csv (the files state none), inside the release month
  and not before the file's own modelling-completion date where it gives one;
- Tables 3a and 4a: the months from each table's own year and month header rows; the inventory
  rows found by section heading and by EIA row code and label, all listed in config.toml;
- the first projected month from the file itself: each table's note names its marker (italics
  or gray shading) and every inventory row must show one clean switch at the same month; the
  Dates sheet's Last Historical Month, where present, must agree. Max's ruling A142: Table 3a
  of the 2025-11 and 2026-11 releases names italics but shows only shading; shading is used,
  the Dates boundary is required to agree, and the release is labelled;
- a vintage table release x month x series (million barrels as published, floats unrounded),
  first-published values (the earliest release in which a month is historical, optionally as
  of a date: no look-ahead) and the revisions between historical vintages;
- report only: the identities in config and the inventory rows of the other petroleum tables
  (a coded row naming inventories, or under a heading naming inventories in million barrels).
Writes nothing. Archive copies (data/raw/eia_steo_archive/) are never read. Run:
    PYTHONPATH=src python -m crude_dashboard.indicators.inventory.steo
"""
from __future__ import annotations

import csv
import io
import re
from collections import namedtuple
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import openpyxl
import pandas as pd
import xlrd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import loader

# value as stored; italic font; fill "none" / "white" / "gray" / "other" (xlsx) or "unread"
# (.xls, where only the font is read); formula: the cell holds a formula (xlsx only)
Cell = namedtuple("Cell", "value italic fill formula", defaults=(False,))

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_MONTH_YEAR = re.compile(r"^(January|February|March|April|May|June|July|August|September|October|November|December) (\d{4})$")
_FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
         "October", "November", "December"]
VINTAGE_COLUMNS = ["release_month", "release_date", "series_id", "table", "label", "month",
                   "value", "period_type"]


# ---------------------------------------------------------------- reading workbooks

def _fill_kind(fill, fills: dict) -> str:
    if fill is None or fill.fill_type is None:
        return "none"
    fg = fill.fgColor
    if fill.fill_type != "solid" or fg.type not in ("theme", "indexed", "rgb"):
        return "other"
    got = {"type": fg.type, "value": getattr(fg, fg.type), "tint": float(fg.tint)}
    if got == fills["gray"]:
        return "gray"
    if got in fills["white"] or (fg.type == "rgb" and fg.rgb == "FFFFFFFF" and fg.tint == 0):
        return "white"
    return "other"


def read_grids(path: Path, sheets: list, cfg: dict) -> dict:
    """{sheet: rows of Cell} for the named sheets; a missing sheet stops."""
    path = Path(path)
    fills = cfg["steo"]["fills"]
    out = {}
    if path.suffix == ".xls":
        book = xlrd.open_workbook(path, formatting_info=True)
        for name in sheets:
            if name not in book.sheet_names():
                raise DataError(f"{path.name}: no sheet {name!r}")
            s = book.sheet_by_name(name)
            rows = []
            for r in range(s.nrows):
                row = []
                for c in range(s.ncols):
                    font = book.font_list[book.xf_list[s.cell_xf_index(r, c)].font_index]
                    t, v = s.cell_type(r, c), s.cell_value(r, c)
                    if t in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        v = None
                    elif t == xlrd.XL_CELL_BOOLEAN:
                        v = bool(v)
                    row.append(Cell(v, bool(font.italic), "unread"))
                rows.append(row)
            out[name] = rows
        return out
    values = openpyxl.load_workbook(path, data_only=True)
    forms = openpyxl.load_workbook(path, data_only=False)
    for name in sheets:
        if name not in values.sheetnames:
            raise DataError(f"{path.name}: no sheet {name!r}")
        rows = []
        for vr, fr in zip(values[name].iter_rows(), forms[name].iter_rows()):
            rows.append([Cell(v.value, bool(v.font and v.font.i), _fill_kind(v.fill, fills),
                              isinstance(f.value, str) and f.value.startswith("="))
                         for v, f in zip(vr, fr)])
        out[name] = rows
    return out


def sheet_names(path: Path) -> list:
    path = Path(path)
    if path.suffix == ".xls":
        return xlrd.open_workbook(path, on_demand=True).sheet_names()
    return openpyxl.load_workbook(path, read_only=True).sheetnames


# ---------------------------------------------------------------- parsing

def parse_name(name: str, cfg: dict) -> str:
    m = re.match(cfg["steo"]["file_pattern"], name)
    if not m or not 1 <= int(m[2]) <= 12:
        raise DataError(f"{name}: not named steo_YYYY-MM.xls or .xlsx")
    return f"{m[1]}-{m[2]}"


def read_release_dates(text: str) -> dict:
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows or rows[0] != ["release_month", "release_date"]:
        raise DataError(f"release dates CSV: header {rows[:1]}, expected release_month,release_date")
    out = {}
    for r in rows[1:]:
        if not r:
            continue
        if len(r) != 2 or not re.match(r"^\d{4}-\d{2}$", r[0]):
            raise DataError(f"release dates CSV: row {r} is not YYYY-MM,YYYY-MM-DD")
        try:
            d = date.fromisoformat(r[1])
        except ValueError:
            raise DataError(f"release dates CSV: {r[1]!r} is not YYYY-MM-DD") from None
        if r[0] in out:
            raise DataError(f"release dates CSV: {r[0]} given twice")
        out[r[0]] = d
    return out


def _cell(g, r, c):
    return g[r][c] if r < len(g) and c < len(g[r]) else Cell(None, False, "none")


def _as_date(v, what):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    raise DataError(f"{what}: {v!r} is not a date")


def parse_dates(g: list, cfg: dict, what: str) -> dict:
    """The Dates sheet: labels in column A, values in column D."""
    lab = cfg["steo"]["dates"]
    found = {}
    for r in range(len(g)):
        a = _cell(g, r, 0).value
        for key, text in lab.items():
            if a == text:
                if key in found:
                    raise DataError(f"{what} Dates: {text!r} twice")
                found[key] = _cell(g, r, 3).value
    for key in ("forecast_month", "begin_year"):
        if key not in found:
            raise DataError(f"{what} Dates: no {lab[key]!r} row")
    m = _MONTH_YEAR.match(str(found["forecast_month"]))
    if not m:
        raise DataError(f"{what} Dates: forecast month {found['forecast_month']!r} not 'Month YYYY'")
    out = {"release_month": f"{m[2]}-{_FULL.index(m[1]) + 1:02d}",
           "begin_year": _int(found["begin_year"], f"{what} Dates begin year"),
           "last_historical": None, "modeling_completion": None}
    if "last_historical" in found:
        n = _int(found["last_historical"], f"{what} Dates Last Historical Month")
        if not 1 <= n % 100 <= 12:
            raise DataError(f"{what} Dates: Last Historical Month {n} is not YYYYMM")
        out["last_historical"] = f"{n // 100}-{n % 100:02d}"
    if "modeling_completion" in found:
        out["modeling_completion"] = _as_date(found["modeling_completion"], f"{what} Dates modelling completion")
    return out


def _int(v, what) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v):
        raise DataError(f"{what}: {v!r} is not a whole number")
    return int(v)


def month_columns(g: list, begin_year: int, what: str, expected: int | None = None) -> list:
    """'YYYY-MM' per value column (from column C), from the table's own year and month rows."""
    years, mons = g[2][2:], g[3][2:]
    n = len(mons)
    while n and mons[n - 1].value in (None, ""):
        n -= 1
    if n == 0 or n % 12:
        raise DataError(f"{what}: {n} month columns, not whole years")
    if expected is not None and n != expected:
        raise DataError(f"{what}: {n} month columns, expected {expected}")
    out = []
    for k in range(n):
        if mons[k].value != MONTHS[k % 12]:
            raise DataError(f"{what}: month header {mons[k].value!r} in column {k + 3}, expected {MONTHS[k % 12]}")
        y = years[k].value if k < len(years) else None
        if k % 12 == 0:
            if y in (None, "") or _int(y, f"{what} year header") != begin_year + k // 12:
                raise DataError(f"{what}: year header {y!r} in column {k + 3}, expected {begin_year + k // 12}")
        elif y not in (None, ""):
            raise DataError(f"{what}: unexpected year header {y!r} in column {k + 3}")
        out.append(f"{begin_year + k // 12}-{k % 12 + 1:02d}")
    return out


def table_marker(g: list, cfg: dict, what: str) -> str:
    key = cfg["steo"]["note_key"]
    notes = [str(c.value) for row in g for c in row[1:2] if isinstance(c.value, str) and key in c.value]
    if len(notes) != 1:
        raise DataError(f"{what}: {len(notes)} break notes found, expected one")
    text = notes[0][notes[0].index(key) + len(key):].strip()
    if text not in cfg["steo"]["markers"]:
        raise DataError(f"{what}: break note {text!r} is not a known marker")
    return cfg["steo"]["markers"][text]


def section_rows(g: list, table: str, cfg: dict, what: str) -> list:
    """[(code, label, value cells)] of the table's inventory section, every row checked."""
    tc, series = cfg["steo"]["tables"][table], cfg["steo"]["series"]
    starts = [r for r in range(len(g)) if isinstance(_cell(g, r, 1).value, str)
              and _cell(g, r, 1).value.strip() in tc["sections"] and _cell(g, r, 0).value in (None, "")]
    if len(starts) != 1:
        raise DataError(f"{what}: {len(starts)} inventory section headings found, expected one")
    out, seen = [], set()
    for r in range(starts[0] + 1, len(g)):
        code, label = _cell(g, r, 0).value, _cell(g, r, 1).value
        label = label.strip() if isinstance(label, str) else label
        if code in (None, ""):
            if label in (None, ""):
                continue
            if label in tc["subheaders"]:
                continue
            if label.startswith(tuple(cfg["steo"]["section_end_prefixes"])):
                break                              # a footnote or the no-data line ends the section
            raise DataError(f"{what}: unexpected label-only row {label!r} inside the inventory section")
        if code not in series:
            raise DataError(f"{what}: row code {code!r} ({label!r}) in the inventory section is not configured")
        if series[code]["table"] != table:
            raise DataError(f"{what}: row code {code!r} configured for table {series[code]['table']}")
        if label not in series[code]["labels"]:
            raise DataError(f"{what}: {code} label {label!r} is not a configured label")
        if code in seen:
            raise DataError(f"{what}: row code {code} twice")
        seen.add(code)
        out.append((code, label, g[r][2:]))
    return out


def cell_value(c: Cell, no_data: str, what: str):
    if c.formula:
        raise DataError(f"{what}: cell holds a formula, not a stored value")
    v = c.value
    if v is None or v == "" or v == no_data:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise DataError(f"{what}: value {v!r} is not a number")
    if v < 0:
        raise DataError(f"{what}: value {v!r} is negative")
    return float(v)


def row_boundary(cells: list, marker: str, months: list, what: str) -> str:
    """First projected month: one clean switch from historical to projected."""
    flags = []
    for k, c in enumerate(cells[:len(months)]):
        if marker == "italic":
            flags.append(c.italic)
        else:
            if c.fill not in ("none", "white", "gray"):
                raise DataError(f"{what}: {months[k]} has fill {c.fill!r}, neither white nor gray")
            flags.append(c.fill == "gray")
    if len(flags) != len(months):
        raise DataError(f"{what}: {len(flags)} value cells for {len(months)} months")
    if not any(flags):
        raise DataError(f"{what}: no projected month shown")
    k = flags.index(True)
    if k == 0:
        raise DataError(f"{what}: no historical month shown")
    if not all(flags[k:]):
        raise DataError(f"{what}: marker {marker} is not one clean switch")
    return months[k]


def _prev_month(m: str) -> str:
    y, mo = int(m[:4]), int(m[5:])
    return f"{y - 1}-12" if mo == 1 else f"{y}-{mo - 1:02d}"


@dataclass
class Release:
    file: str
    release_month: str
    release_date: date
    boundary: str                  # first projected month
    last_historical: str | None    # the Dates sheet's, where stated
    markers: dict                  # table -> marker used
    known_issues: list             # [(id, label)]
    labels: dict                   # series_id -> label as read
    vintages: pd.DataFrame
    unused_exceptions: list = field(default_factory=list)  # tables whose configured exception was not needed


def parse_release(file: str, release_month: str, grids: dict, cfg: dict, release_date) -> Release:
    s = cfg["steo"]
    d = parse_dates(grids["Dates"], cfg, file)
    if d["release_month"] != release_month:
        raise DataError(f"{file}: Dates release month {d['release_month']}, file name {release_month}")
    if release_date is None:
        raise DataError(f"{file}: no release date in the file or in {s['release_dates_file']}")
    if release_date.strftime("%Y-%m") != release_month:
        raise DataError(f"{file}: release date {release_date} is outside the release month {release_month}")
    if d["modeling_completion"] and release_date < d["modeling_completion"]:
        raise DataError(f"{file}: release date {release_date} before the modelling completion "
                        f"{d['modeling_completion']}")
    exceptions = {(e["table"], r): e for e in s.get("note_exception", []) for r in e["releases"]}
    recs, labels, markers, kis, bounds, unused = [], {}, {}, [], set(), []
    for table, tc in s["tables"].items():
        g = grids[table]
        what = f"{file} {table}"
        title = _cell(g, 0, 1).value
        if not (isinstance(title, str) and title.startswith(tc["title_prefix"])):
            raise DataError(f"{what}: title {title!r} does not start {tc['title_prefix']!r}")
        months = month_columns(g, d["begin_year"], what, s["months_per_table"])
        named = table_marker(g, cfg, what)
        rows = section_rows(g, table, cfg, what)
        shown = {"italic": any(c.italic for _, _, cells in rows for c in cells[:len(months)]),
                 "shading": any(c.fill == "gray" for _, _, cells in rows for c in cells[:len(months)])}
        use = named
        if shown[named] and (table, release_month) in exceptions:
            unused.append(table)
        if not shown[named]:
            e = exceptions.get((table, release_month))
            if not (e and e["note_marker"] == named and shown[e["use"]] and not shown[named]):
                raise DataError(f"{what}: its note names {named}, but the file does not show it in the inventory rows")
            if d["last_historical"] is None:
                raise DataError(f"{what}: note exception (A142) needs the Dates sheet's Last Historical Month")
            use = e["use"]
            kis.append((e["known_issue"], f"{e['known_issue']} ({release_month}): {e['note']}; affects {table}"))
        markers[table] = use
        for code, label, cells in rows:
            b = row_boundary(cells, use, months, f"{what} {code}")
            bounds.add(b)
            labels[code] = label
            for k, m in enumerate(months):
                v = cell_value(cells[k], s["no_data"], f"{what} {code} {m}")
                recs.append((release_month, release_date, code, table, label, m, v,
                             "projected" if m >= b else "historical"))
    if len(bounds) != 1:
        raise DataError(f"{file}: inventory rows disagree on the boundary (first projected month): {sorted(bounds)}")
    boundary = bounds.pop()
    if d["last_historical"] is not None and d["last_historical"] != _prev_month(boundary):
        raise DataError(f"{file}: Dates Last Historical Month {d['last_historical']} disagrees with the "
                        f"first projected month {boundary}")
    missing = [c for c in s["required"] if c not in labels]
    if missing:
        raise DataError(f"{file}: required rows missing: {missing}")
    vint = pd.DataFrame(recs, columns=VINTAGE_COLUMNS)
    vint["value"] = vint["value"].astype("float64")
    return Release(file, release_month, release_date, boundary, d["last_historical"], markers, kis,
                   labels, vint, unused)


# ---------------------------------------------------------------- vintages

def first_published(vint: pd.DataFrame, as_of: date | None = None) -> pd.DataFrame:
    """Per (series, month): the value in the earliest release where the month is historical,
    using only releases published on or before as_of (no look-ahead)."""
    v = vint[vint["period_type"] == "historical"]
    if as_of is not None:
        v = v[v["release_date"] <= as_of]
    v = v.sort_values(["series_id", "month", "release_date"], kind="mergesort")
    out = v.groupby(["series_id", "month"], sort=True).head(1)
    return out[["series_id", "month", "release_month", "release_date", "value"]].reset_index(drop=True)


def revisions(vint: pd.DataFrame) -> pd.DataFrame:
    """Each change between consecutive releases in which a month is historical."""
    v = vint[vint["period_type"] == "historical"].sort_values(
        ["series_id", "month", "release_date"], kind="mergesort")
    rows = []
    for (sid, m), grp in v.groupby(["series_id", "month"], sort=True):
        g = grp.reset_index(drop=True)
        for k in range(1, len(g)):
            a, b = g.loc[k - 1], g.loc[k]
            rows.append((sid, m, a["release_month"], b["release_month"], a["value"], b["value"],
                         b["value"] - a["value"]))
    return pd.DataFrame(rows, columns=["series_id", "month", "release_from", "release_to",
                                       "value_from", "value_to", "revision"])


def identities(vint: pd.DataFrame, idents: list) -> list:
    """Report only: total minus sum of parts, per release and month where all exist."""
    out = []
    for i in idents:
        cols = [i["total"]] + i["parts"]
        w = (vint[vint["series_id"].isin(cols)]
             .pivot_table(index=["release_month", "month"], columns="series_id", values="value"))
        w = w.reindex(columns=cols).dropna()
        diff = w[i["total"]] - w[i["parts"]].sum(axis=1)
        out.append({"name": i["name"], "n_months": len(w),
                    "max_abs_diff": float(diff.abs().max()) if len(w) else None})
    return out


def inventory_rows_of(g: list, cfg: dict) -> list:
    """[(code, label, heading)]: coded rows whose label names inventories, or that sit under a
    label-only heading naming inventories in million barrels (report only)."""
    s = cfg["steo"]
    word, unit = s["inventory_word"].lower(), s["heading_unit"].lower()
    out, heading = [], ""
    for r in range(len(g)):
        code, label = _cell(g, r, 0).value, _cell(g, r, 1).value
        label = label.strip() if isinstance(label, str) else ""
        if code in (None, ""):
            if label:
                heading = label
            continue
        if code == s["toc_code"]:
            continue
        low = heading.lower()
        if word in label.lower() or (word in low and unit in low):
            out.append((code, label, heading))
    return out


def other_inventory_rows(path: Path, cfg: dict, release_month: str) -> list:
    """Report only: inventory rows of the other petroleum tables (3x, 4x)."""
    prefixes = tuple(cfg["steo"]["other_table_prefixes"])
    names = [n for n in sheet_names(path) if n.endswith("tab") and n.startswith(prefixes)
             and n not in cfg["steo"]["tables"]]
    grids = read_grids(path, names, cfg)
    return [(release_month, n, code, label, heading)
            for n in names for code, label, heading in inventory_rows_of(grids[n], cfg)]


# ---------------------------------------------------------------- run and report

@dataclass
class SteoResult:
    releases: list
    vintages: pd.DataFrame
    first_published: pd.DataFrame
    revisions: pd.DataFrame
    identities: list
    other_rows: list
    unused_release_dates: list = field(default_factory=list)


def run(cfg: dict | None = None, raw: Path | None = None) -> SteoResult:
    cfg = cfg or loader.load_config()
    s = cfg["steo"]
    raw = raw or paths.raw_dir(s["source_dir"])
    dates_path = raw / s["release_dates_file"]
    rd = read_release_dates(dates_path.read_text(encoding="utf-8")) if dates_path.is_file() else {}
    files = {}
    for p in sorted(raw.iterdir()):
        if p.name.startswith(".") or p.name == s["release_dates_file"]:
            continue
        try:
            rm = parse_name(p.name, cfg)
        except DataError:
            raise DataError(f"{p.name} in {raw} is not a STEO file named steo_YYYY-MM.xls or .xlsx") from None
        if rm in files:
            raise DataError(f"two STEO files for release {rm}: {files[rm].name} and {p.name}")
        files[rm] = p
    if not files:
        raise DataError(f"no STEO files in {raw}")
    releases, other = [], []
    for rm, p in sorted(files.items()):
        grids = read_grids(p, ["Dates"] + list(s["tables"]), cfg)
        releases.append(parse_release(p.name, rm, grids, cfg, rd.get(rm)))
        other += other_inventory_rows(p, cfg, rm)
    vint = pd.concat([r.vintages for r in releases], ignore_index=True)
    used = {r.release_month for r in releases}
    return SteoResult(releases, vint, first_published(vint), revisions(vint),
                      identities(vint, s.get("identity", [])), other,
                      sorted(m for m in rd if m not in used))


def format_report(r: SteoResult) -> str:
    L = ["EIA STEO validation (inventory I1.2), million barrels as published", "",
         "Releases (release date from steo_release_dates.csv; boundary from the file itself):"]
    for x in r.releases:
        L.append(f"  {x.release_month}: released {x.release_date}, first projected month {x.boundary}; "
                 f"Dates Last Historical Month {x.last_historical or 'not stated'}; markers "
                 f"{', '.join(f'{t} {m}' for t, m in x.markers.items())}; {len(x.labels)} inventory rows")
        L += [f"    known issue: {lab}" for _, lab in x.known_issues]
        L += [f"    configured note exception not needed (the note's marker is shown): {t}"
              for t in x.unused_exceptions]
    if r.unused_release_dates:
        L.append(f"  release dates with no file: {r.unused_release_dates}")
    L += ["", "Inventory rows (EIA code: label in each release):"]
    codes = sorted({c for x in r.releases for c in x.labels})
    for c in codes:
        L.append(f"  {c}: " + "; ".join(f"{x.release_month} {x.labels[c]!r}" for x in r.releases if c in x.labels))
    fp = r.first_published
    L += ["", f"First-published values: {len(fp)} series-months; from releases "
              f"{', '.join(f'{k} {v}' for k, v in fp['release_month'].value_counts().sort_index().items())}"]
    rv = r.revisions
    L.append(f"Revisions between historical vintages: {len(rv)} series-months, "
             f"{int((rv['revision'] != 0).sum())} revised")
    for sid, g in rv.groupby("series_id", sort=True):
        big = g.loc[g["revision"].abs().idxmax()]
        L.append(f"  {sid}: {int((g['revision'] != 0).sum())} of {len(g)} months revised "
                 f"({big['release_from']} to {big['release_to']}); largest {big['month']} "
                 f"{big['value_from']:.4f} -> {big['value_to']:.4f} ({big['revision']:+.4f})")
    L += ["", "Identities (report only; largest absolute difference, million barrels):"]
    for i in r.identities:
        L.append(f"  {i['name']}: {i['n_months']} release-months, largest {i['max_abs_diff']}")
    L += ["", "Inventory rows in the other tables (report only):"]
    L += [f"  {rm} {t} {c}: {lab}  [under {head!r}]" for rm, t, c, lab, head in r.other_rows]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    try:
        print(format_report(run()), end="")
    except DataError as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
