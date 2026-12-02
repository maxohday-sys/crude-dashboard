"""Dashboard page v1, page logic: the detail views (D0 plan "Detail views", A114, A118).

Each card's detail is a list of sections from config [detail.<key>]. A section shows one
output file as the indicator wrote it, never recomputed: "record" (the as-of row's matching
columns, as name / value), "rows" (the rows of the card's as-of date, or the whole file,
matching columns and filters), "text" (the whole file, byte for byte), "link" (the file
name only; nothing read), "latest" (for each value of latest_by, the rows of its latest date
with a non-blank nonblank_column, never after the card's as-of date, and with usable_file only rows
whose (latest_by, date) row there has an available_from on or before the page date; inventory
JODI, A152) or
"not_built" (a fixed text for a step not built yet; no file). Every cell is the file's own text (read as strings, blanks kept
blank). Column specs are fnmatch patterns over the file's columns, kept in file order; a
plain name must exist, a pattern must match at least one column. A missing file or column
gives a fixed "not available" text on that section only. Each section carries the file's
modification time. data/processed/positioning_readout.md is never shown (A112).
No HTML here. Imports core and this package only.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime
from fnmatch import fnmatch
from pathlib import Path

from crude_dashboard.dashboard import model
from crude_dashboard.dashboard.model import Problem, _Unavailable
from crude_dashboard.dashboard.notes import day


@dataclass(frozen=True)
class Section:
    title: str
    kind: str
    file: str
    columns: tuple = ()
    rows: tuple = ()
    text: str | None = None
    caveat: str | None = None
    modified: str | None = None
    empty: str | None = None
    as_of: str | None = None  # the as-of date of the rows shown (date-filtered sections only)
    problem: str | None = None


def _columns(df_cols: list, specs: list, name: str) -> list:
    chosen = []
    for spec in specs:
        if any(ch in spec for ch in "*?["):
            hits = [c for c in df_cols if fnmatch(c, spec)]
            if not hits:
                raise _Unavailable(Problem(f"Not available: {name} has no column matching {spec}."))
        else:
            if spec not in df_cols:
                raise _Unavailable(Problem(f"Not available: {name} has no column {spec}."))
            hits = [spec]
        chosen += [c for c in hits if c not in chosen]
    return [c for c in df_cols if c in chosen]  # file order


def _modified(path: Path) -> str:
    return datetime.fromtimestamp(os.stat(path).st_mtime).strftime("%Y-%m-%d %H:%M")


def section(folder: Path, spec: dict, card) -> Section:
    kind = spec["kind"]
    if kind == "not_built":  # a step not built yet (inventory I3-I5, A152): its fixed text, no file
        return Section(title=spec["title"], kind=kind, file="", text=spec["text"], caveat=spec.get("caveat"))
    name = spec["file"]
    base = {"title": spec["title"], "kind": kind, "file": name, "caveat": spec.get("caveat")}
    path = Path(folder) / name
    if name == "positioning_readout.md":  # A112: never shown, even if configured
        return Section(**base, problem=Problem(f"Not available: {name} is not shown (A112)."))
    if not path.is_file():
        return Section(**base, problem=Problem(f"Not available: {name} not found."))
    base["modified"] = _modified(path)
    if kind == "link":
        return Section(**base)
    if kind == "text":
        try:
            return Section(**base, text=path.read_bytes().decode("utf-8"))
        except UnicodeDecodeError:
            return Section(**base, problem=Problem(f"Not available: {name} could not be read."))
    try:
        df = model.read_text_table(path)
        if df is None:
            raise _Unavailable(Problem(f"Not available: {name} could not be read."))
        date_col = spec.get("date_column") if kind != "latest" else None
        if date_col:
            if card is None or card.as_of_date is None:
                raise _Unavailable(Problem(f"Not available: the {spec['_key']} card has no as-of date."))
            if date_col not in df.columns:
                raise _Unavailable(Problem(f"Not available: {name} has no column {date_col}."))
            df = df[df[date_col] == str(card.as_of_date)]
            base["as_of"] = str(card.as_of_date)
        for col, allowed in spec.get("filters", {}).items():
            if col not in df.columns:
                raise _Unavailable(Problem(f"Not available: {name} has no column {col}."))
            df = df[df[col].isin(allowed)]
        if kind == "latest":  # each group's latest date with a non-blank figure, never later than the card's date
            by, dcol, vcol = spec["latest_by"], spec["date_column"], spec["nonblank_column"]
            for c in (by, dcol, vcol):
                if c not in df.columns:
                    raise _Unavailable(Problem(f"Not available: {name} has no column {c}."))
            if card is not None and card.as_of_date is not None:
                df = df[df[dcol] <= str(card.as_of_date)]
            have = df[df[vcol] != ""]
            if spec.get("usable_file"):  # only rows usable on the page date (inventory JODI, A128 item 7; J4 review)
                upath = Path(folder) / spec["usable_file"]
                u = model.read_text_table(upath) if upath.is_file() else None
                if u is None or not {by, dcol, "available_from"} <= set(u.columns):
                    raise _Unavailable(Problem(f"Not available: {spec['usable_file']} could not be read for the "
                                               f"usable-from dates."))
                today = str(spec.get("_today") or "")
                ok = {(a, b) for a, b, c in zip(u[by], u[dcol], u["available_from"]) if c and c <= today}
                before = len(have)
                have = have[[(a, b) in ok for a, b in zip(have[by], have[dcol])]]
                if before and have.empty:
                    base["empty"] = (f"No rows usable on {day(date.fromisoformat(today))}: {spec['usable_file']} gives "
                                     f"these rows a later usable-from date.")
            last = have.groupby(by)[dcol].max()
            df = df[[d == last.get(g) for g, d in zip(df[by], df[dcol])]]
        cols = _columns(list(df.columns), spec["columns"], name)
    except _Unavailable as e:
        return Section(**base, problem=e.args[0])
    if kind == "record":
        if len(df) != 1:
            where = f" for {card.as_of_date}" if spec.get("date_column") else ""
            return Section(**base, problem=Problem(f"Not available: {name} has {len(df)} rows{where}, expected 1."))
        row = df.iloc[0]
        return Section(**base, columns=("name", "value"), rows=tuple((c, row[c]) for c in cols))
    rows = tuple(tuple(r) for r in df[cols].itertuples(index=False))
    empty = base.pop("empty", None)
    if empty is None and not rows and spec.get("date_column") and kind != "latest":
        empty = f"No rows on {day(card.as_of_date)}."
    return Section(**base, columns=tuple(cols), rows=rows, empty=empty)


def build_details(folder: Path, cfg: dict, page) -> dict:
    """{card key: tuple of Section} for each built indicator with a detail view."""
    cards = {c.key: c for c in page.cards}
    return {key: tuple(section(folder, {**spec, "_key": key, "_today": page.today}, cards.get(key)) for spec in specs)
            for key, specs in cfg["detail"].items()}
