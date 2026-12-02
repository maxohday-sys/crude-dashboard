"""Details pages, page logic: the key tables and the top-or-bottom-tenth list (block h, A140).

build_summaries(folder, cfg, page) returns {card key: Summary} for futures and positioning,
read from the output files named in config [summary] on the card's as-of date. Nothing is
recomputed: every shown number is a cell of an existing file, formatted for display. The only
arithmetic is the A140 Q3 check that a positioning "weeks ago" value (read from the weekly row
of its base date) equals now minus its change column within [summary.positioning.key_table]
tolerance; a missing base row or a failed check shows "not available" with a problem line.
A missing file, row or cell shows "not available" in its cells and a problem line; nothing is
filled. The tenth list applies the page's 0.10 / 0.90 bounds ([page] flag_low, flag_high) to
rolling percentiles as a label, not a flag (A116 note, A140 Q2), groups measures by the fixed
table in config (each group one line, A140 Q4) and caps the lines at tenth_max_lines.
No HTML here (layout.py draws it). Imports core and this package only.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from fnmatch import fnmatch
from pathlib import Path

from crude_dashboard.dashboard import model
from crude_dashboard.dashboard.model import Problem
from crude_dashboard.dashboard.notes import day, fmt_change

NA = model.NOT_AVAILABLE


@dataclass(frozen=True)
class KeyTable:
    title: str
    header: tuple
    rows: tuple
    notes: tuple = ()
    problems: tuple = ()


@dataclass(frozen=True)
class TenthLine:
    text: str
    header: tuple
    rows: tuple


@dataclass(frozen=True)
class GroupCount:
    name: str
    k: int       # measures at a band
    count: int   # measures with a rolling percentile


@dataclass(frozen=True)
class TenthList:
    title: str
    intro: str | None
    lines: tuple
    more: str | None
    notes: tuple
    problems: tuple = ()
    counts: tuple = ()   # GroupCount for every group, in config order, the ungrouped last


@dataclass(frozen=True)
class Sentence:
    text: str
    sources: tuple   # the CSVs its values are read from
    values: tuple = ()   # indicator-written text in it (tickers, labels): the only parts the scan masks


@dataclass(frozen=True)
class Reading:
    title: str
    sentences: tuple
    problems: tuple = ()
    howto_title: str = ""
    howto: tuple = ()
    source_label: str = ""


@dataclass(frozen=True)
class Chart:
    title: str
    caption: str | None
    source: str
    points: tuple          # (date text, percentile or None for a blank), oldest first; () when not drawn
    today_label: str | None
    problems: tuple = ()
    notes: tuple = ()      # known-issue labels on drawn points, one line per label (indicator text masked)


@dataclass(frozen=True)
class Summary:
    key_table: KeyTable
    tenth: TenthList
    reading: Reading | None = None
    chart: Chart | None = None


def fmt_band(x: float, cfg: dict) -> str:
    """Two decimals; more when two would show a reading on 0.10 or 0.90 that is not exactly there,
    or on the other side of a band edge (A140 addition b): the shown value never sits at or across
    a band it is not at."""
    lo, hi = cfg["page"]["flag_low"], cfg["page"]["flag_high"]

    def side(y):
        return "low" if y <= lo else "high" if y >= hi else "none"

    for d in range(2, 11):
        s = f"{x:.{d}f}"
        v = float(s)
        if side(v) == side(x) and (v not in (lo, hi) or x in (lo, hi)):
            return s
    return repr(x)


def matches(name: str, patterns: list) -> bool:
    return any(fnmatch(name, p) for p in patterns)


class _Book:
    """Problems in first-seen order, without repeats."""

    def __init__(self):
        self.items = []

    def add(self, text, values=()):
        p = Problem(text, values)
        if p not in self.items:
            self.items.append(p)


def _table(folder: Path, name: str, book: _Book, columns: list):
    path = Path(folder) / name
    if not path.is_file():
        book.add(f"Not available: {name} not found.")
        return None
    df = model.read_text_table(path)
    if df is None:
        book.add(f"Not available: {name} could not be read.")
        return None
    for c in columns:
        if c not in df.columns:
            book.add(f"Not available: {name} has no column {c}.")
            return None
    return df


def _float(text: str):
    try:
        return float(text) if text != "" else None
    except ValueError:
        return None


def _cell(df, name, mask, column, what, as_of, book, fmt):
    """The one matching row's column, formatted; "not available" with a problem otherwise."""
    if df is None:
        return NA
    rows = df[mask]
    if len(rows) != 1:
        book.add(f"Not available: {name} has {'no row' if rows.empty else f'{len(rows)} rows'} for {what} on {as_of}.",
                 (what,))
        return NA
    x = _float(rows.iloc[0][column])
    if x is None or not math.isfinite(x):
        book.add(f"Not available: {name} {column} is blank or not a number for {what} on {as_of}.", (what,))
        return NA
    return fmt(x)


def _sci(x: float) -> str:
    """1e-09 written as 1e-9."""
    m, e = f"{x:.0e}".split("e")
    return f"{m}e{int(e)}"


def _no_date(key: str) -> tuple:
    return (Problem(f"Not available: the {key} card has no as-of date."),)


# --- futures key table ---------------------------------------------------------------

def futures_key_table(folder: Path, cfg: dict, card) -> KeyTable:
    k = cfg["summary"]["futures"]["key_table"]
    if card is None or card.as_of_date is None:
        return KeyTable(k["title"].format(date=NA), tuple(k["header"]), (), (), _no_date("futures"))
    as_of = str(card.as_of_date)
    book = _Book()
    signed = lambda x: f"{x:+.2f}"  # noqa: E731  (as the card's value_format)
    band = lambda x: fmt_band(x, cfg)  # noqa: E731
    cells = {p: [p] for p in k["pairs"]}
    # each file read just before its columns, so problems come in column order
    curve = _table(folder, k["curve_file"], book, ["date", "pair", "spread_usd_bbl", "spread_pct_m1"])
    for p in k["pairs"]:
        m = None if curve is None else (curve["date"] == as_of) & (curve["pair"] == p)
        cells[p] += [_cell(curve, k["curve_file"], m, c, p, as_of, book, signed)
                     for c in ("spread_usd_bbl", "spread_pct_m1")]
    ext = _table(folder, k["extremity_file"], book, ["date", "pair", "window", "percentile"])
    for p in k["pairs"]:
        m = None if ext is None else (ext["date"] == as_of) & (ext["pair"] == p) & (ext["window"] == "rolling")
        cells[p].append(_cell(ext, k["extremity_file"], m, "percentile", p, as_of, book, band))
    mom = _table(folder, k["momentum_file"], book, ["date", "pair", "horizon_days", "base_date", "chg_usd_bbl"])
    bases = {}
    for p in k["pairs"]:
        for h in k["horizons"]:
            m = None if mom is None else (mom["date"] == as_of) & (mom["pair"] == p) & (mom["horizon_days"] == h)
            what = f"{p} {k['horizon_word'].format(h=h)}"
            cells[p].append(_cell(mom, k["momentum_file"], m, "chg_usd_bbl", what, as_of, book, fmt_change))
            if mom is not None and m.sum() == 1:
                bases.setdefault(h, set()).add(mom[m].iloc[0]["base_date"])
    note = k["note_without_dates"]
    if mom is not None:
        for h in k["horizons"]:
            if len(bases.get(h, ())) > 1:
                book.add(f"Not available: {k['momentum_file']} base dates differ between spreads for the "
                         f"{k['horizon_word'].format(h=h)}.")
        if all(len(bases.get(h, ())) == 1 for h in k["horizons"]):
            try:
                dates = [day(date.fromisoformat(next(iter(bases[h])))) for h in k["horizons"]]
                note = k["note"].format(dates=", ".join(dates[:-1]) + " and " + dates[-1])
            except ValueError:
                book.add(f"Not available: {k['momentum_file']} has a base date that is not a date.")
    return KeyTable(k["title"].format(date=day(card.as_of_date)), tuple(k["header"]),
                    tuple(tuple(cells[p]) for p in k["pairs"]), (note,), tuple(book.items))


# --- positioning key table -----------------------------------------------------------

def positioning_key_table(folder: Path, cfg: dict, card) -> KeyTable:
    k = cfg["summary"]["positioning"]["key_table"]
    weeks, words = k["weeks"], k["week_words"]
    if card is None or card.as_of_date is None:
        header = [k["first_header"], k["now_header"].format(date=NA)] + [f"{words[w]} ({NA})" for w in weeks]
        return KeyTable(k["title"].format(date=NA), tuple(header + [k["last_header"]]), (), (), _no_date("positioning"))
    as_of = str(card.as_of_date)
    book = _Book()
    wname, pname = k["weekly_file"], k["percentiles_file"]
    cols = [r[1] for r in k["rows"]]
    need = ["as_of_date"] + cols + [f"base_date_{w}" for w in weeks] + [f"chg_{w}_{c}" for w in weeks for c in cols]
    weekly = _table(folder, wname, book, need)
    pct = _table(folder, pname, book, ["as_of_date", "measure", "horizon", "window", "percentile"])
    fmt = {"pct": lambda x: f"{x:.2f}", "contracts": lambda x: f"{x:,.0f}"}

    now = None
    if weekly is not None:
        hit = weekly[weekly["as_of_date"] == as_of]
        if len(hit) == 1:
            now = hit.iloc[0]
        else:
            book.add(f"Not available: {wname} has {'no row' if hit.empty else f'{len(hit)} rows'} for {as_of}.")
    base_rows, headers = {}, []
    for w in weeks:
        base = now[f"base_date_{w}"] if now is not None else ""
        if now is not None and base == "":
            book.add(f"Not available: {wname} base_date_{w} is blank on {as_of}.")
        label = NA
        if base:
            try:
                label = day(date.fromisoformat(base))
            except ValueError:
                book.add(f"Not available: {wname} base_date_{w} {base!r} is not a date.", (repr(base),))
                base = ""
        headers.append(f"{words[w]} ({label})")
        if base:
            hit = weekly[weekly["as_of_date"] == base]
            if len(hit) == 1:
                base_rows[w] = hit.iloc[0]
            else:
                book.add(f"Not available: {wname} has {'no row' if hit.empty else f'{len(hit)} rows'} for {base} "
                         f"(base_date_{w}, {words[w]}).")
    rows = []
    for label, col, kind in k["rows"]:
        f = fmt[kind]
        x_now = _float(now[col]) if now is not None else None
        if now is not None and x_now is None:
            book.add(f"Not available: {wname} {col} is blank or not a number on {as_of}.")
        cells = [label, f(x_now) if x_now is not None else NA]
        for w in weeks:
            b = base_rows.get(w)
            x_base = _float(b[col]) if b is not None else None
            chg = _float(now[f"chg_{w}_{col}"]) if now is not None else None
            if b is None:
                cells.append(NA)
            elif x_base is None or chg is None or x_now is None:
                book.add(f"Not available: {label} {words[w]}: {col} or chg_{w}_{col} is blank or not a number.")
                cells.append(NA)
            elif abs((x_now - chg) - x_base) > k["tolerance"]:
                book.add(f"Not available: {label} {words[w]}: the {day(date.fromisoformat(b['as_of_date']))} "
                         f"row ({b[col]}) does not equal now minus chg_{w}_{col} ({now[f'chg_{w}_{col}']}) "
                         f"within {_sci(k['tolerance'])}.", (b[col], now[f"chg_{w}_{col}"]))
                cells.append(NA)
            else:
                cells.append(f(x_base))  # the base row's own value (A140 Q3), not now minus change
        m = None if pct is None else ((pct["as_of_date"] == as_of) & (pct["measure"] == col) & (pct["horizon"] == "0")
                                      & (pct["window"] == k["percentiles_window"]))
        cells.append(_cell(pct, pname, m, "percentile", col, as_of, book, lambda x: fmt_band(x, cfg)))
        rows.append(tuple(cells))
    header = (k["first_header"], k["now_header"].format(date=day(card.as_of_date)), *headers, k["last_header"])
    columns = [f"base_date_{w}" for w in weeks]
    note = k["note"].format(columns=", ".join(columns[:-1]) + " and " + columns[-1], file=wname,
                            tolerance=_sci(k["tolerance"]))
    return KeyTable(k["title"].format(date=day(card.as_of_date)), header, tuple(rows), (note,), tuple(book.items))


# --- the top or bottom tenth list ----------------------------------------------------

def _value(x: float, fmt: str | None = None) -> str:
    if not math.isfinite(x):
        return NA
    if fmt:  # a source's own display format (inventory: whole thousand barrels, A152 Q3)
        return _zero(fmt.format(x=x))
    return f"{x:,.0f}" if x == int(x) and abs(x) >= 1000 else fmt_change(x)


def _zero(text: str) -> str:
    """A whole-number text that rounds to zero ("-0", "+0") reads "0" (as the inventory card, J1)."""
    return "0" if text.lstrip("+-").replace(",", "") == "0" else text


def _horizon(src: dict, h: str, s: dict) -> str:
    """The measure's words: a source's horizon_words table (inventory), else level / horizon_word."""
    if src.get("horizon_words"):
        return src["horizon_words"].get(h, h)
    return s["level"] if h == "0" else src["horizon_word"].format(h=h)


def tenth_list(folder: Path, cfg: dict, key: str, card) -> TenthList:
    s, t = cfg["summary"], cfg["summary"][key]["tenth"]
    notes = (s["overlap_note"], *t["extra_notes"])
    if card is None or card.as_of_date is None:
        return TenthList(s["tenth_title"], None, (), None, notes, _no_date(key))
    as_of = str(card.as_of_date)
    lo, hi = cfg["page"]["flag_low"], cfg["page"]["flag_high"]
    book = _Book()
    groups, total = {}, 0  # group name -> [rows at a band, measures, top, bottom]; config order
    ungrouped = [[], 0, 0, 0]  # measures matching no group: their own line, last
    for src in t["sources"]:
        cols = [src["date_column"], src["label_column"], src["value_column"], src["n_column"], src["pct_column"]]
        cols += list(src.get("filters", {})) + ([src["horizon_column"]] if src.get("horizon_column") else [])
        df = _table(folder, src["file"], book, cols)
        for g in src["groups"]:
            groups.setdefault(g["name"], [[], 0, 0, 0])
        if df is None:
            continue
        df = df[df[src["date_column"]] == as_of]
        for col, allowed in src.get("filters", {}).items():
            df = df[df[col].isin(allowed)]
        keys = [src["label_column"]] + ([src["horizon_column"]] if src.get("horizon_column") else [])
        dup = df.duplicated(keys, keep=False)
        for _, d in df[dup].groupby(keys, sort=False):  # a repeated measure is reported, never counted
            r = d.iloc[0]
            h = r[src["horizon_column"]] if src.get("horizon_column") else "0"
            what = f"{r[src['label_column']]} {_horizon(src, h, s)}"
            book.add(f"Not available: {src['file']} has {len(d)} rows for {what} on {as_of}; not counted.", (what,))
        df = df[~dup]
        for _, r in df.iterrows():
            q = _float(r[src["pct_column"]])
            if q is None:
                continue  # no percentile yet: not counted
            total += 1
            name = next((g["name"] for g in src["groups"] if matches(r[src["label_column"]], g["match"])), None)
            g = groups[name] if name else ungrouped
            g[1] += 1
            if q <= lo or q >= hi:
                g[2 if q >= hi else 3] += 1
                h = r[src["horizon_column"]] if src.get("horizon_column") else "0"
                horizon = _horizon(src, h, s)
                v, n = _float(r[src["value_column"]]), _float(r[src["n_column"]])
                fmt = src.get("value_formats", {}).get(h, src.get("value_format"))
                g[0].append((r[src["label_column"]], horizon, _value(v, fmt) if v is not None else NA,
                             f"{n:,.0f}" if n is not None else NA, fmt_band(q, cfg)))
    shown = [(n, g) for n, g in [*groups.items(), (s["tenth_ungrouped"], ungrouped)] if g[0]]
    k_total = sum(len(g[0]) for _, g in shown)
    lines = tuple(TenthLine(s["tenth_line"].format(group=n, k=len(g[0]), m=g[1], h=g[2], l=g[3]),
                            tuple(s["tenth_header"]), tuple(g[0])) for n, g in shown[:s["tenth_max_lines"]])
    rest = shown[s["tenth_max_lines"]:]
    more = s["tenth_more"].format(k=sum(len(g[0]) for _, g in rest), g=len(rest)) if rest else None
    intro = s["tenth_intro"].format(k=k_total, n=total, date=day(card.as_of_date), lo=f"{lo:.2f}", hi=f"{hi:.2f}")
    counts = tuple(GroupCount(n, len(g[0]), g[1]) for n, g in [*groups.items(), (s["tenth_ungrouped"], ungrouped)])
    return TenthList(s["tenth_title"], intro, lines, more, notes, tuple(book.items), counts)


def inventory_key_table(folder: Path, cfg: dict, card) -> KeyTable:
    """US weekly series on the card's as-of date (A152): level, difference from the 5-year average
    and 1-week change, each read from inventory_extremity.csv with its rolling percentile and n."""
    k = cfg["summary"]["inventory"]["key_table"]
    if card is None or card.as_of_date is None:
        return KeyTable(k["title"].format(date=NA), tuple(k["header"]), (), (), _no_date("inventory"))
    as_of, book, name = str(card.as_of_date), _Book(), k["file"]
    df = _table(folder, name, book, ["series_id", "data_date", "measure", "window", "value", "percentile", "n_prior"])
    if df is not None:
        df = df[(df["data_date"] == as_of) & (df["window"] == k["window"])]

    def num(sid, measure, fmt):
        return _cell(df, name, (df["series_id"] == sid) & (df["measure"] == measure) if df is not None else None,
                     "value", f"{sid} {measure}", as_of, book, fmt)

    def pct(sid, measure):
        p = _cell(df, name, (df["series_id"] == sid) & (df["measure"] == measure) if df is not None else None,
                  "percentile", f"{sid} {measure} percentile", as_of, book, lambda x: fmt_band(x, cfg))
        n = _cell(df, name, (df["series_id"] == sid) & (df["measure"] == measure) if df is not None else None,
                  "n_prior", f"{sid} {measure} n_prior", as_of, book, lambda x: f"{x:,.0f}")
        return NA if NA in (p, n) else f"{p} ({n})"
    rows = []
    for label, sid in k["rows"]:
        rows.append((label, num(sid, "level", lambda x: _zero(f"{x:,.0f}")),
                     num(sid, "seasonal_dev", lambda x: _zero(f"{x:+,.0f}")), pct(sid, "seasonal_dev"),
                     num(sid, "change_1", lambda x: _zero(f"{x:+,.0f}")), pct(sid, "change_1")))
    return KeyTable(k["title"].format(date=day(card.as_of_date)), tuple(k["header"]), tuple(rows),
                    (k["note"].format(file=name),), tuple(book.items))


def _month(d: str) -> str:
    x = date.fromisoformat(d)
    return x.strftime("%B %Y")


def _size_side(x: float, r: dict):
    """(size, side) of a whole-number amount: None for the side when it rounds to zero."""
    shown = f"{x:,.0f}".lstrip("-")
    if shown.replace(",", "") == "0":
        return shown, None
    return shown, r["side_above"] if x > 0 else r["side_below"]


def inventory_reading(folder: Path, cfg: dict, card, key_table: KeyTable, tenth: TenthList,
                      today: date | None = None) -> Reading:
    """The inventory reading (I6.1 J4, A152): fixed templates filled from the files each sentence names; a
    percentile at or beyond a band carries "in the top tenth" or "in the bottom tenth" (Max, addition a)."""
    r = cfg["summary"]["inventory"]["reading"]
    hname, ename, lname = cfg["inventory"]["headline_file"], r["extremity_file"], r["levels_file"]
    src_h, src_e, src_r = (hname, ename), (ename,), (ename, lname)
    names = ["missing_headline", "missing_rolling", "missing_change", "missing_tenth"]
    if card is None or card.as_of_date is None:
        return _all_missing(cfg, "inventory", names, [src_h, (hname,), src_e, src_e])
    as_of, book, out = str(card.as_of_date), _Book(), []
    head = _table(folder, hname, book, ["value", "level", "percentile_rolling", "n_prior_rolling",
                                       "percentile_expanding", "n_prior_expanding", "known_issue"])
    ext = _table(folder, ename, book, ["series_id", "data_date", "measure", "window", "value", "percentile",
                                      "n_prior", "seasonal_baseline", "baseline_dates"])
    lev = _table(folder, lname, book, ["series_id", "data_date", "available_from", "value", "known_issue"])
    sid = r["series"]
    page_day = str(today or card.as_of_date)
    # JODI is usable only from its download date (inventory A128 item 7; J4 review): the (series, date) pairs
    # whose levels row has an available_from on or before the page date
    usable = set() if lev is None else {(a, b) for a, b, c in zip(lev["series_id"], lev["data_date"],
                                                                    lev["available_from"]) if c and c <= page_day}

    def head_row():
        if head is None:
            raise _Missing
        if len(head) != 1:
            book.add(f"Not available: {hname} has {len(head)} rows, expected 1.")
            raise _Missing
        return head.iloc[0]

    def ext_row(series, measure, d, window="rolling"):
        m = None if ext is None else ((ext["series_id"] == series) & (ext["measure"] == measure)
                                     & (ext["data_date"] == d) & (ext["window"] == window))
        return _row(ext, ename, m, f"{series} {measure} {window}", d, book)

    def band(p):
        return r["band_phrase"].format(phrase=_phrase(p, cfg)) if _at_band(p, cfg) else ""

    def headline():
        h = head_row()
        level, dev = _need(h, "level", hname, "the headline", as_of, book), _need(h, "value", hname, "the headline",
                                                                                  as_of, book)
        e = ext_row(sid, "seasonal_dev", as_of)
        base = _need(e, "seasonal_baseline", ename, f"{sid} seasonal_dev", as_of, book)
        years = sorted(d[:4] for d in e["baseline_dates"].split(";") if d)
        if not years:
            book.add(f"Not available: {ename} has no baseline_dates for {sid} seasonal_dev on {as_of}.")
            raise _Missing
        size, side = _size_side(dev, r)
        slots = dict(date=day(card.as_of_date), available=day(card.available_from), level=f"{level:,.0f}",
                     size=size, side=side, first_year=years[0], last_year=years[-1], baseline=f"{base:,.0f}")
        return (r["headline"] if side else r["headline_equal"]).format(**slots), ()
    _attempt(out, headline, r["missing_headline"], src_h)

    def rolling():
        h = head_row()
        p_r, n_r, p_e, n_e = (_need(h, c, hname, "the headline", as_of, book) for c in (
            "percentile_rolling", "n_prior_rolling", "percentile_expanding", "n_prior_expanding"))
        return r["rolling"].format(pct=fmt_band(p_r, cfg), n=f"{n_r:,.0f}", phrase=_phrase(p_r, cfg),
                                   ne=f"{n_e:,.0f}", pe=fmt_band(p_e, cfg),
                                   comparison=_comparison(r, cfg, p_r, p_e)), ()
    _attempt(out, rolling, r["missing_rolling"], (hname,))

    def change():
        c = ext_row(sid, "change_1", as_of)
        cs = ext_row(sid, "change_1_seasonal", as_of)
        c1, p1, n1 = (_need(c, k, ename, f"{sid} change_1", as_of, book) for k in ("value", "percentile", "n_prior"))
        v, mean, ps, ns = (_need(cs, k, ename, f"{sid} change_1_seasonal", as_of, book)
                           for k in ("value", "seasonal_baseline", "percentile", "n_prior"))
        size, side = _size_side(v, r)
        slots = dict(c1=_zero(f"{c1:+,.0f}"), p1=fmt_band(p1, cfg), n1=f"{n1:,.0f}", ph1=band(p1),
                     mean=_zero(f"{mean:+,.0f}"), size=size, more_less=r["more"] if side == r["side_above"] else r["less"],
                     ps=fmt_band(ps, cfg), ns=f"{ns:,.0f}", phs=band(ps))
        return (r["change"] if side else r["change_same"]).format(**slots), ()
    _attempt(out, change, r["missing_change"], src_e)

    def tenth_sentence():
        return _tenth_sentence(r, cfg, tenth, book, card, ""), ()
    _attempt(out, tenth_sentence, r["missing_tenth"], src_e)

    for region, rsid in r["regions"]:
        missing = r["missing_region"].format(region=region)

        def region_sentence(region=region, rsid=rsid):
            if ext is None or lev is None:
                raise _Missing
            have = ext[(ext["series_id"] == rsid) & (ext["measure"] == "level") & (ext["window"] == "rolling")
                       & (ext["value"] != "") & (ext["data_date"] <= as_of)]
            have = have[[(rsid, d) in usable for d in have["data_date"]]]
            if have.empty:
                book.add(f"Not available: {ename} has no {rsid} level on or before {as_of} that is usable on "
                         f"{page_day} ({lname} available_from).", (rsid,))
                raise _Missing
            d = have["data_date"].max()
            level = _need(have[have["data_date"] == d].iloc[0], "value", ename, f"{rsid} level", d, book)
            e = ext_row(rsid, "seasonal_dev", d)
            dev, p, n = (_need(e, k, ename, f"{rsid} seasonal_dev", d, book) for k in ("value", "percentile", "n_prior"))
            size, side = _size_side(dev, r)
            lrow = lev[(lev["series_id"] == rsid) & (lev["data_date"] == d)]
            prov = (r["provisional"].format(label=r["provisional_label"])
                    if len(lrow) == 1 and r["provisional_label"] in lrow.iloc[0]["known_issue"].split(" | ") else "")
            slots = dict(source=r["region_source"], region=region, level=f"{level:,.0f}", month=_month(d), prov=prov,
                         size=size, side=side, pct=fmt_band(p, cfg), n=f"{n:,.0f}", ph=band(p))
            return (r["region"] if side else r["region_equal"]).format(**slots), ()
        _attempt(out, region_sentence, missing, src_r)
        if lev is not None and ext is not None:  # a later month the region has no figure for: its label, as written
            have = ext[(ext["series_id"] == rsid) & (ext["measure"] == "level") & (ext["value"] != "")
                       & (ext["data_date"] <= as_of)]
            have = have[[(rsid, d) in usable for d in have["data_date"]]]
            after = lev[(lev["series_id"] == rsid) & (lev["value"] == "") & (lev["data_date"] <= as_of)
                        & (lev["data_date"] > (have["data_date"].max() if not have.empty else "9999"))]
            after = after[[(rsid, d) in usable for d in after["data_date"]]]
            if not after.empty:
                row = after.sort_values("data_date").iloc[-1]
                label = next((x for x in row["known_issue"].split(" | ") if x.startswith("blank:")), "")
                if label:
                    out.append(Sentence(r["region_blank"].format(region=region.split(" (")[0],
                                                                 month=_month(row["data_date"]), label=label),
                                        (lname,), (label,)))
    try:
        label = head_row()["known_issue"]
        if label:
            out.append(Sentence(r["known_note"].format(label=label), (hname,), (label,)))
    except _Missing:
        pass
    return _reading(cfg, out, book)


def build_summaries(folder: Path, cfg: dict, page) -> dict:
    cards = {c.key: c for c in page.cards}
    out = {}
    for key, table, read in (("futures", futures_key_table, futures_reading),
                             ("positioning", positioning_key_table, positioning_reading),
                             ("inventory", inventory_key_table,
                              lambda f, c, cd, k, t: inventory_reading(f, c, cd, k, t, page.today))):   # A152
        card = cards.get(key)
        k, t = table(folder, cfg, card), tenth_list(folder, cfg, key, card)
        out[key] = Summary(k, t, read(folder, cfg, card, k, t) if read else None, chart(folder, cfg, key, card))
    return out


# --- the reading in plain English ----------------------------------------------------

class _Missing(Exception):
    """A value a sentence needs is missing: the sentence reads its missing_* text."""


def _row(df, name, mask, what, as_of, book):
    if df is None:
        raise _Missing
    rows = df[mask]
    if len(rows) != 1:
        book.add(f"Not available: {name} has {'no row' if rows.empty else f'{len(rows)} rows'} for {what} on {as_of}.",
                 (what,))
        raise _Missing
    return rows.iloc[0]


def _need(row, column, name, what, as_of, book) -> float:
    x = _float(row[column])
    if x is None or not math.isfinite(x):
        book.add(f"Not available: {name} {column} is blank or not a number for {what} on {as_of}.", (what,))
        raise _Missing
    return x


def _phrase(x: float, cfg: dict) -> str:
    lo, hi = cfg["page"]["flag_low"], cfg["page"]["flag_high"]
    n = cfg["notes"]
    return n["phrase_high"] if x >= hi else n["phrase_low"] if x <= lo else n["phrase_none"]


def _at_band(x: float, cfg: dict) -> bool:
    return x <= cfg["page"]["flag_low"] or x >= cfg["page"]["flag_high"]


def _comparison(r: dict, cfg: dict, rolling: float, expanding: float) -> str:
    same = _phrase(rolling, cfg) == _phrase(expanding, cfg)
    return r["agree" if same else "disagree"].format(phrase=_phrase(expanding, cfg))


def _since(cfg: dict, df, date_col: str, as_of: str, n: float) -> str:
    """" since <first date>" only when n equals the rows before as_of, so the first date is exact."""
    earlier = df[df[date_col] < as_of]
    if earlier.empty or len(earlier) != n:
        return ""
    try:
        return cfg["summary"]["since"].format(date=day(date.fromisoformat(earlier[date_col].min())))
    except ValueError:
        return ""  # a first date that is not a date: the clause is left out, never guessed


def _join(items: list) -> str:
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _attempt(sentences: list, make, missing: str, sources: tuple):
    try:
        text, values = make()
        sentences.append(Sentence(text, sources, tuple(values)))
    except _Missing:
        sentences.append(Sentence(missing, sources))


def _tenth_sentence(r: dict, cfg: dict, t: TenthList, book: _Book, card, groups: str):
    if t.problems or t.intro is None:
        for pr in t.problems:
            book.add(pr, model.problem_values(pr))
        raise _Missing
    n = sum(x.count for x in t.counts)
    k = sum(x.k for x in t.counts)
    lo, hi = cfg["page"]["flag_low"], cfg["page"]["flag_high"]
    slots = dict(k=k, n=n, date=day(card.as_of_date), lo=f"{lo:.2f}", hi=f"{hi:.2f}", groups=groups)
    return (r["tenth"] if k else r["tenth_none"]).format(**slots)


def _reading(cfg: dict, sentences: list, book: _Book) -> Reading:
    s = cfg["summary"]
    return Reading(s["reading_title"], tuple(sentences), tuple(book.items), s["howto_title"], tuple(s["howto"]),
                   s["source_label"])


def _all_missing(cfg: dict, key: str, names: list, sources: list) -> Reading:
    r = cfg["summary"][key]["reading"]
    book = _Book()
    book.add(_no_date(key)[0])
    return _reading(cfg, [Sentence(r[n], src) for n, src in zip(names, sources)], book)


F_SOURCES = {"headline": ("futures_headline.csv", "futures_curve_shape.csv"), "rolling": ("futures_extremity.csv",),
             "expanding": ("futures_extremity.csv",), "changes": ("futures_spread_momentum.csv",)}


def futures_reading(folder: Path, cfg: dict, card, key_table: KeyTable, tenth: TenthList) -> Reading:
    r, k = cfg["summary"]["futures"]["reading"], cfg["summary"]["futures"]["key_table"]
    pair = cfg["futures"]["extremity_pair"]
    tenth_files = tuple(src["file"] for src in cfg["summary"]["futures"]["tenth"]["sources"])
    names = ["missing_headline", "missing_rolling", "missing_expanding", "missing_changes", "missing_tenth"]
    if card is None or card.as_of_date is None:
        return _all_missing(cfg, "futures", names, [*F_SOURCES.values(), tenth_files])
    as_of, book, out = str(card.as_of_date), _Book(), []
    hname, cname, ename, mname = cfg["futures"]["headline_file"], k["curve_file"], k["extremity_file"], k["momentum_file"]
    head = _table(folder, hname, book, ["value", "as_of_date", "status", "rank_near", "rank_far", "rolled_near",
                                       "rolled_far"])
    curve = _table(folder, cname, book, ["date", "pair", "ticker_near", "ticker_far", "px_m1", "spread_pct_m1",
                                        "known_issue"])

    def head_row():
        if head is None:
            raise _Missing
        if len(head) != 1:
            book.add(f"Not available: {hname} has {len(head)} rows, expected 1.")
            raise _Missing
        return head.iloc[0]

    def curve_row():
        return _row(curve, cname, None if curve is None else (curve["date"] == as_of) & (curve["pair"] == pair),
                    pair, as_of, book)

    def headline():
        h, c = head_row(), curve_row()
        value = _need(h, "value", hname, pair, as_of, book)
        pct_m1, px = (_need(c, col, cname, pair, as_of, book) for col in ("spread_pct_m1", "px_m1"))
        near, far = c["ticker_near"], c["ticker_far"]
        return r["headline"].format(date=day(card.as_of_date), near=near, far=far,
                                    value=cfg["futures"]["value_format"].format(value=value), pct_m1=f"{pct_m1:.2f}",
                                    px=f"{px:.2f}"), (near, far)
    _attempt(out, headline, r["missing_headline"], F_SOURCES["headline"])

    ext = _table(folder, ename, book, ["date", "pair", "window", "n_prior", "percentile"])

    def ext_row(window):
        m = None if ext is None else (ext["date"] == as_of) & (ext["pair"] == pair) & (ext["window"] == window)
        return _row(ext, ename, m, f"{pair} {window}", as_of, book)
    rolled = {}

    def rolling():
        row = ext_row("rolling")
        rolled["pct"] = _need(row, "percentile", ename, f"{pair} rolling", as_of, book)
        n = _need(row, "n_prior", ename, f"{pair} rolling", as_of, book)
        return r["rolling"].format(pct=fmt_band(rolled["pct"], cfg), n=f"{n:,.0f}",
                                   phrase=_phrase(rolled["pct"], cfg)), ()
    _attempt(out, rolling, r["missing_rolling"], F_SOURCES["rolling"])

    def expanding():
        if "pct" not in rolled:
            raise _Missing
        row = ext_row("expanding")
        pct = _need(row, "percentile", ename, f"{pair} expanding", as_of, book)
        n = _need(row, "n_prior", ename, f"{pair} expanding", as_of, book)
        rows = ext[(ext["pair"] == pair) & (ext["window"] == "expanding")]
        return r["expanding"].format(n=f"{n:,.0f}", since=_since(cfg, rows, "date", as_of, n), pct=fmt_band(pct, cfg),
                                     comparison=_comparison(r, cfg, rolled["pct"], pct)), ()
    _attempt(out, expanding, r["missing_expanding"], F_SOURCES["expanding"])

    mom = _table(folder, mname, book, ["date", "pair", "horizon_days", "base_date", "chg_usd_bbl",
                                      "percentile_rolling"])

    def changes():
        slots = {}
        for h in k["horizons"]:
            m = None if mom is None else (mom["date"] == as_of) & (mom["pair"] == pair) & (mom["horizon_days"] == h)
            what = f"{pair} {k['horizon_word'].format(h=h)}"
            row = _row(mom, mname, m, what, as_of, book)
            slots[f"c{h}"] = fmt_change(_need(row, "chg_usd_bbl", mname, what, as_of, book))
            slots[f"p{h}"] = fmt_band(_need(row, "percentile_rolling", mname, what, as_of, book), cfg)
            try:
                slots[f"d{h}"] = day(date.fromisoformat(row["base_date"]))
            except ValueError:
                book.add(f"Not available: {mname} base_date {row['base_date']!r} is not a date for {what}.",
                         (repr(row["base_date"]),))
                raise _Missing from None
        return r["changes"].format(**slots), ()
    _attempt(out, changes, r["missing_changes"], F_SOURCES["changes"])

    def tenth_sentence():
        short = r["group_short"]
        groups = _join([r["group_item"].format(name=short.get(x.name, x.name), k=x.k, m=x.count)
                        for x in tenth.counts if x.k])
        return _tenth_sentence(r, cfg, tenth, book, card, groups), ()
    _attempt(out, tenth_sentence, r["missing_tenth"], tenth_files)

    items, values = [], []  # the conditional note (A140 item 1, "anything unusual"); never a guess
    try:
        h = head_row()
        if h["status"] != "ok":
            items.append(r["status_item"].format(status=h["status"]))
            values.append(h["status"])
        if (h["rank_near"], h["rank_far"]) != (h["rolled_near"], h["rolled_far"]):
            items.append(r["roll_item"].format(rank_near=h["rank_near"], rank_far=h["rank_far"],
                                               rolled_near=h["rolled_near"], rolled_far=h["rolled_far"]))
            values += [h["rank_near"], h["rank_far"], h["rolled_near"], h["rolled_far"]]
        c = curve_row()
        if c["known_issue"]:
            items.append(r["known_item"].format(label=c["known_issue"]))
            values.append(c["known_issue"])
    except _Missing:
        pass  # already reported by the sentences above
    if items:
        out.append(Sentence(r["note"].format(items="; ".join(items)), F_SOURCES["headline"], tuple(values)))
    return _reading(cfg, out, book)


def positioning_reading(folder: Path, cfg: dict, card, key_table: KeyTable, tenth: TenthList) -> Reading:
    r, k = cfg["summary"]["positioning"]["reading"], cfg["summary"]["positioning"]["key_table"]
    hname, wname, pname = cfg["positioning"]["headline_file"], k["weekly_file"], k["percentiles_file"]
    src2, src3 = (hname, wname), (wname, pname)
    names = ["missing_headline", "missing_rolling", "missing_change", "missing_oi", "missing_others", "missing_tenth"]
    if card is None or card.as_of_date is None:
        return _all_missing(cfg, "positioning", names, [src2, src2, src3, src3, src3, (pname,)])
    as_of, book, out = str(card.as_of_date), _Book(), []
    col = cfg["positioning"]["percentiles_measure"]
    head = _table(folder, hname, book, ["value", "percentile_rolling260", "n_prior_rolling260", "percentile_expanding",
                                       "n_prior_expanding", "known_issue"])
    weekly = _table(folder, wname, book, ["as_of_date", "open_interest", "m_money_net", "chg_1w_open_interest",
                                         "chg_4w_open_interest", f"chg_1w_{col}", f"chg_26w_{col}"])
    pct = _table(folder, pname, book, ["as_of_date", "measure", "horizon", "window", "percentile"])

    def head_row():
        if head is None:
            raise _Missing
        if len(head) != 1:
            book.add(f"Not available: {hname} has {len(head)} rows, expected 1.")
            raise _Missing
        return head.iloc[0]

    def now_row():
        return _row(weekly, wname, None if weekly is None else weekly["as_of_date"] == as_of, "the as-of week", as_of,
                    book)

    def pct_of(measure, h):
        m = None if pct is None else ((pct["as_of_date"] == as_of) & (pct["measure"] == measure) & (pct["horizon"] == h)
                                      & (pct["window"] == k["percentiles_window"]))
        what = f"{measure} horizon {h}"
        return _need(_row(pct, pname, m, what, as_of, book), "percentile", pname, what, as_of, book)

    def headline():
        h, w = head_row(), now_row()
        value = _need(h, "value", hname, "the headline", as_of, book)
        net, oi = (_need(w, c, wname, "the as-of week", as_of, book) for c in ("m_money_net", "open_interest"))
        return r["headline"].format(date=day(card.as_of_date), available=day(card.available_from),
                                    value=cfg["positioning"]["value_format"].format(value=value), net=f"{net:,.0f}",
                                    oi=f"{oi:,.0f}"), ()
    _attempt(out, headline, r["missing_headline"], src2)

    def rolling():
        h = head_row()
        p_r, n_r, p_e, n_e = (_need(h, c, hname, "the headline", as_of, book) for c in (
            "percentile_rolling260", "n_prior_rolling260", "percentile_expanding", "n_prior_expanding"))
        since = _since(cfg, weekly, "as_of_date", as_of, n_e) if weekly is not None else ""
        return r["rolling"].format(pct=fmt_band(p_r, cfg), n=f"{n_r:,.0f}", phrase=_phrase(p_r, cfg),
                                   ne=f"{n_e:,.0f}", since=since, pe=fmt_band(p_e, cfg),
                                   comparison=_comparison(r, cfg, p_r, p_e)), ()
    _attempt(out, rolling, r["missing_rolling"], src2)

    rows = {row[0]: row for row in key_table.rows}
    mm = next((row for label, c, _ in k["rows"] if c == col for row in [rows.get(label)]), None)
    weeks = k["weeks"]

    def change():
        w = now_row()
        if mm is None or NA in (mm[2 + weeks.index("1w")], mm[2 + weeks.index("26w")]):
            label = next(label for label, c, _ in k["rows"] if c == col)
            for pr in key_table.problems:
                if pr.startswith(f"Not available: {label} ") or "base_date_" in pr or f"{wname} has" in pr:
                    book.add(pr, model.problem_values(pr))
            raise _Missing
        slots = {}
        for n, tag in (("1w", "1"), ("26w", "26")):
            slots[f"c{tag}"] = fmt_change(_need(w, f"chg_{n}_{col}", wname, "the as-of week", as_of, book))
            p = pct_of(col, n[:-1])
            slots[f"p{tag}"] = fmt_band(p, cfg)
            slots[f"ph{tag}"] = r["band_phrase"].format(phrase=_phrase(p, cfg)) if _at_band(p, cfg) else ""
            slots[f"v{tag}"] = mm[2 + weeks.index(n)]
            slots[f"d{tag}"] = day(date.fromisoformat(w[f"base_date_{n}"]))
        return r["change"].format(**slots), ()
    _attempt(out, change, r["missing_change"], src3)

    def oi():
        w = now_row()
        c1, c4, level = (_need(w, c, wname, "the as-of week", as_of, book)
                         for c in ("chg_1w_open_interest", "chg_4w_open_interest", "open_interest"))
        p1, p4 = pct_of("open_interest", "1"), pct_of("open_interest", "4")
        moved = _at_band(p1, cfg) or _at_band(p4, cfg)
        return r["oi_moved" if moved else "oi_usual"].format(c1=f"{c1:+,.0f}", c4=f"{c4:+,.0f}", p1=fmt_band(p1, cfg),
                                                              p4=fmt_band(p4, cfg), oi=f"{level:,.0f}"), ()
    _attempt(out, oi, r["missing_oi"], src3)

    def others():
        hits = []
        for label, name in r["others"]:
            row = rows.get(label)
            if row is None or NA in (row[1], row[-1]):
                column = next(c for lab, c, _ in k["rows"] if lab == label)
                for pr in key_table.problems:  # this row's problems and the file-level ones only
                    own = pr.startswith(f"Not available: {label} ") or f" for {column} on " in pr
                    file_level = (pr.endswith(" not found.") or pr.endswith(" could not be read.")
                                  or " has no column " in pr or pr.startswith(f"Not available: {wname} has")
                                  or "base_date_" in pr)
                    if own or file_level:
                        book.add(pr, model.problem_values(pr))
                raise _Missing
            if _at_band(float(row[-1]), cfg):  # fmt_band keeps the shown value on its true side
                hits.append((name, row[1], row[-1]))
        if not hits:
            return r["others_none"], ()
        items = [r["first_item" if i == 0 else "next_item"].format(name=n, value=v, pct=q)
                 for i, (n, v, q) in enumerate(hits)]
        if len(hits) == 1:
            return r["others_one"].format(items=items[0]), ()
        return r["others_many"].format(count=r["count_words"][str(len(hits))], items=_join(items)), ()
    _attempt(out, others, r["missing_others"], src3)

    def tenth_with_k1():
        first = cfg["summary"]["positioning"]["tenth"]["sources"][0]["groups"][0]["name"]
        k1 = next((x.k for x in tenth.counts if x.name == first), 0)
        r2 = {**r, "tenth": r["tenth"].replace("{k1}", str(k1))}
        return _tenth_sentence(r2, cfg, tenth, book, card, ""), ()
    _attempt(out, tenth_with_k1, r["missing_tenth"], (pname,))
    try:  # a known issue on the headline row: a 7th "Note:" sentence (Max, 21 Nov 2026)
        label = head_row()["known_issue"]
        if label:
            out.append(Sentence(r["known_note"].format(label=label), (hname,), (label,)))
    except _Missing:
        pass  # already reported by the sentences above
    return _reading(cfg, out, book)


# --- the chart -------------------------------------------------------------------------

def chart(folder: Path, cfg: dict, key: str, card) -> Chart:
    """The headline's rolling percentile, the last `points` dates up to the as-of date (A140 Q1)."""
    c = cfg["summary"][key]["chart"]
    what = ", ".join(f"{k} {v}" for k, v in c["filters"].items())
    source = c["source"].format(file=c["file"], what=what)
    if card is None or card.as_of_date is None:
        return Chart(c["title"], None, source, (), None, _no_date(key))
    as_of, book = str(card.as_of_date), _Book()
    date_col, col = c["date_column"], c["value_column"]
    df = _table(folder, c["file"], book, [date_col, col, *c["filters"]])

    def fail():
        return Chart(c["title"], None, source, (), None, tuple(book.items))
    if df is None:
        return fail()
    for k, v in c["filters"].items():
        df = df[df[k] == v]
    df = df[df[date_col] <= as_of]  # never a later row (no look-ahead)
    dates = sorted(set(df[date_col]))[-c["points"]:]
    if not dates or dates[-1] != as_of:
        book.add(f"Not available: {c['file']} has no row for {what} on {as_of}, so the chart is not drawn.")
        return fail()
    df = df[df[date_col].isin(dates)]
    counts = df[date_col].value_counts()
    if (counts > 1).any():
        d = min(counts[counts > 1].index)
        book.add(f"Not available: {c['file']} has {counts[d]} rows for {what} on {d}, so the chart is not drawn.")
        return fail()
    points = []
    for _, r in df.sort_values(date_col).iterrows():
        text = r[col]
        if text == "":
            points.append((r[date_col], None))  # a gap, never filled
            continue
        x = _float(text)
        if x is None or not math.isfinite(x) or not 0 <= x <= 1:
            book.add(f"Not available: {c['file']} {col} {text!r} is not a number from 0 to 1 on {r[date_col]}.",
                     (repr(text),))
            return fail()
        points.append((r[date_col], x))
    if points[-1][1] is None:
        book.add(f"Not available: {c['file']} has no {col} for {what} on {as_of}, so the chart is not drawn.")
        return fail()
    n = sum(1 for _, x in points if x is not None)
    if n < c["min_points"]:
        book.add(f"Not available: the chart needs at least {c['min_points']} points from {c['file']} ({what}); "
                 f"it has {n}.")
        return fail()
    lo, hi = cfg["page"]["flag_low"], cfg["page"]["flag_high"]
    try:
        first, last = (day(date.fromisoformat(points[i][0])) for i in (0, -1))
    except ValueError:
        book.add(f"Not available: {c['file']} has a {date_col} that is not a date, so the chart is not drawn.")
        return fail()
    caption = c["caption"].format(n=f"{len(points):,}", first=first, last=last, lo=f"{lo:.2f}", hi=f"{hi:.2f}")
    label = c["today_label"].format(date=last, pct=fmt_band(points[-1][1], cfg))
    notes = []
    if "known_issue" in df.columns:  # known issues stay labelled (CLAUDE.md): one line per label, in date order
        drawn = df[df["known_issue"] != ""].sort_values(date_col)
        for text in dict.fromkeys(drawn["known_issue"]):
            d = drawn[drawn["known_issue"] == text][date_col]
            span = [day(date.fromisoformat(x)) for x in (d.iloc[0], d.iloc[-1])]
            tmpl = "chart_known_note_one" if len(d) == 1 else "chart_known_note"  # Max, H5: one-point wording
            notes.append(Problem(cfg["summary"][tmpl].format(n=len(d), first=span[0], last=span[1],
                                                                           label=text), (text,)))
    return Chart(c["title"], caption, source, tuple(points), label, (), tuple(notes))
