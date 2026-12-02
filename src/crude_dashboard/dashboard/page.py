"""Dashboard page v1, page logic: current or stale, the header and the "what changed" strip.

- freshness (P3, P3b, A115): "current" while today is at most stale_days calendar days after
  a card's available_from, else "stale"; a page field beside the file's status, which is
  shown unchanged. A today before any card's available_from stops the build (LookAheadError):
  a page dated before its own data would be look-ahead.
- previous readings (P5, A117): the latest reading before the card's as-of date in the
  indicator's own history file (futures: the M1-M6 rolling percentile in futures_extremity.csv
  and the assessments on that date; positioning: the level percentile of net % of OI in the
  Phase 3 table). The previous flag is the page's flag rule (P4, A116) applied to that
  percentile: a label, not a new number.
- the strip lists changes of state only, each with both dates: a flag that appeared, cleared
  or switched side (a previous reading with no percentile is not compared); the futures curve
  state reading; the dislocation count. Because the page keeps no saved state (P5), "became
  stale" and "became not available" are shown as the current state on every build: a stale
  card, and a card or previous reading that is not available (Claude's reading of the plan,
  for Max to confirm). No arrows, no numbers computed.
- flag consistency check (A116): the page rule applied to each headline percentile must give
  the file's own flag; otherwise the flag shows "not available" with the reason.
- contradictions panel (differences only, never a direction): which headlines are flagged
  and which are not; which readings share a source and so count once (a fixed table in
  config); which indicators are stale or not available and so are not compared.
No HTML here. Imports core and this package only.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from crude_dashboard.dashboard import model, notes
from crude_dashboard.dashboard.notes import day
from crude_dashboard.dashboard.model import NO_PERCENTILE, Problem, _date, _num, _read, _Unavailable, problem_values


class LookAheadError(Exception):
    """The page date is before an indicator's latest available_from."""


@dataclass(frozen=True)
class HeaderRow:
    name: str
    as_of_date: date | None
    available_from: date | None
    freshness: str | None
    status_text: str


@dataclass(frozen=True)
class Previous:
    date: date | None = None
    percentile: float | None = None
    flag: str | None = None
    curve_state: str | None = None
    dislocations: float | None = None
    problem: str | None = None


@dataclass(frozen=True)
class Change:
    key: str
    text: str
    slots: tuple = ()  # indicator-written values embedded in text (the word scan masks only these, P8)


@dataclass(frozen=True)
class Contradictions:
    flagged: tuple
    not_flagged: tuple
    flag_not_available: tuple
    shared: tuple
    not_compared: tuple
    all_current: str | None


@dataclass(frozen=True)
class Page:
    today: date
    cards: tuple
    header: tuple
    previous: dict
    changes: tuple
    contradictions: Contradictions


def freshness(available_from: date | None, today: date, stale_days: int) -> str | None:
    """'current' while today - available_from <= stale_days, else 'stale' (A115)."""
    if available_from is None:
        return None
    if today < available_from:
        raise LookAheadError(f"today {today} is before available_from {available_from}")
    return "current" if (today - available_from).days <= stale_days else "stale"


def flag_rule(percentile: float | None, cfg: dict) -> str:
    """The page's single flag rule (P4, A116), inclusive at both bounds."""
    if percentile is None:
        return NO_PERCENTILE
    if percentile >= cfg["page"]["flag_high"]:
        return "high"
    if percentile <= cfg["page"]["flag_low"]:
        return "low"
    return "none"


def _earlier(df, date_col: str, as_of: date, name: str):
    """Rows of the latest date strictly before as_of (never a later, not yet usable, date)."""
    dated = df[df[date_col] != ""]  # a blank date is never a reading
    earlier = dated[dated[date_col] < str(as_of)]
    if earlier.empty:
        raise _Unavailable(f"Not available: {name} has no reading before {as_of}.")
    d = earlier[date_col].max()
    return _date(d, name, date_col), earlier[earlier[date_col] == d]


def _one_percentile(rows, name: str) -> float | None:
    if len(rows) != 1:
        raise _Unavailable(f"Not available: {name} has {len(rows)} matching rows, expected 1.")
    return _num(rows.iloc[0]["percentile"], name, "percentile")


def futures_previous(folder: Path, cfg: dict, card) -> Previous:
    fc = cfg["futures"]
    name = fc["extremity_file"]
    try:
        df = _read(folder, name, ["date", "pair", "window", "percentile"])
        df = df[(df["pair"] == fc["extremity_pair"]) & (df["window"] == fc["extremity_window"])]
        d, rows = _earlier(df, "date", card.as_of_date, name)
        pct = _one_percentile(rows, name)
    except _Unavailable as e:
        return Previous(problem=e.args[0])
    curve = count = None
    try:  # the assessments on the previous date; a missing line only leaves that item uncompared
        a = _read(folder, fc["assessments_file"], model.ASSESSMENT_COLUMNS)
        a = a[(a["date"] == str(d)) & (a["status"] == "ok")]
        cs = a[a["assessment"] == "curve state"]
        rv = a[a["assessment"] == "relative value"]
        curve = cs.iloc[0]["reading"] if len(cs) == 1 and cs.iloc[0]["reading"] else None
        count = _num(rv.iloc[0]["value"], fc["assessments_file"], "value") if len(rv) == 1 else None
    except _Unavailable:
        pass
    return Previous(date=d, percentile=pct, flag=flag_rule(pct, cfg), curve_state=curve, dislocations=count)


def positioning_previous(folder: Path, cfg: dict, card) -> Previous:
    pc = cfg["positioning"]
    name = pc["percentiles_file"]
    try:
        df = _read(folder, name, ["as_of_date", "measure", "horizon", "window", "percentile"])
        df = df[(df["measure"] == pc["percentiles_measure"]) & (df["horizon"] == pc["percentiles_horizon"])
                & (df["window"] == pc["percentiles_window"])]
        d, rows = _earlier(df, "as_of_date", card.as_of_date, name)
        pct = _one_percentile(rows, name)
    except _Unavailable as e:
        return Previous(problem=e.args[0])
    return Previous(date=d, percentile=pct, flag=flag_rule(pct, cfg))


def inventory_previous(folder: Path, cfg: dict, card) -> Previous:
    ic = cfg["inventory"]
    name = ic["extremity_file"]
    try:
        df = _read(folder, name, ["series_id", "data_date", "measure", "window", "percentile"])
        df = df[(df["series_id"] == ic["extremity_series"]) & (df["measure"] == ic["extremity_measure"])
                & (df["window"] == ic["extremity_window"])]
        d, rows = _earlier(df, "data_date", card.as_of_date, name)
        pct = _one_percentile(rows, name)
    except _Unavailable as e:
        return Previous(problem=e.args[0])
    return Previous(date=d, percentile=pct, flag=flag_rule(pct, cfg))


PREVIOUS = {"futures": futures_previous, "positioning": positioning_previous, "inventory": inventory_previous}


def check_flag(card, cfg: dict):
    """The file's flag must equal the page rule on the file's percentile (A116)."""
    if not card.built or card.flag not in ("high", "low", "none", NO_PERCENTILE):
        return card
    if card.window != cfg[card.key]["flag_window"]:
        msg = Problem(f"Not available: {card.sources[0]} flag window {card.window!r} is not the rolling window "
                      f"the page rule uses ({cfg[card.key]['flag_window']}).", (repr(card.window),))
        return replace(card, flag=model.NOT_AVAILABLE, problems=card.problems + (msg,))
    rule = flag_rule(card.percentile, cfg)
    if rule == card.flag:
        return card
    shown = "blank" if card.percentile is None else repr(card.percentile)
    msg = (f"Not available: {card.sources[0]} flag {card.flag} does not match the page rule for percentile "
           f"{shown}; the rule gives: {rule}.")
    return replace(card, flag=model.NOT_AVAILABLE, problems=card.problems + (msg,))


def contradictions(cards, cfg: dict) -> Contradictions:
    built = [c for c in cards if c.built]
    usable = [c for c in built if c.status_text != model.NOT_AVAILABLE]
    short = {c.key: cfg[c.key]["short"] for c in built}
    def when(c):  # each flag line carries its data date and freshness, so a stale flag never reads as current
        return f"{c.window_label}; data from {day(c.as_of_date)}, {c.freshness}"
    flagged = tuple(f"{short[c.key]}: {c.flag} ({when(c)})." for c in usable if c.flag in ("high", "low"))
    not_flagged = tuple(f"{short[c.key]}: none ({when(c)})." for c in usable if c.flag == "none")
    flag_na = tuple(f"{short[c.key]}: data missing on {day(c.as_of_date)}." if c.status_text == "data missing"
                    else f"{short[c.key]}: {c.flag}." for c in usable if c.flag not in ("high", "low", "none"))
    shared = tuple(f"{' and '.join(s['readings'])} count once: {s['source']}."
                   for s in cfg.get("contradictions", {}).get("shared", []))
    current = [c for c in usable if c.freshness == "current"]
    others = "; ".join(f"{short[c.key]} (data from {day(c.as_of_date)})" for c in current) or "none"
    not_compared = [f"{short[c.key]} is stale (data from {day(c.as_of_date)}, usable from {day(c.available_from)}) "
                    f"and is not compared with the current indicators: {others}."
                    for c in usable if c.freshness == "stale"]
    not_compared += [f"{short[c.key]} is not available and is not compared." for c in built if c not in usable]
    all_current = None
    if not not_compared:
        all_current = "Every built indicator is current: " + "; ".join(
            f"{short[c.key]} data from {day(c.as_of_date)}" for c in usable) + "."
    return Contradictions(flagged, not_flagged, flag_na, shared, tuple(not_compared), all_current)


def _count(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def changes_for(card, prev: Previous | None, cfg: dict, today: date) -> list:
    short = cfg[card.key]["short"]
    if card.status_text == model.NOT_AVAILABLE:
        return [Change(card.key, f"{short}: not available. {card.problems[0]}", problem_values(card.problems[0]))]
    out = []
    if card.freshness == "stale":
        out.append(Change(card.key, f"{short} is stale: latest data {day(card.as_of_date)}, usable from "
                                    f"{day(card.available_from)}, more than {cfg[card.key]['stale_days']} days "
                                    f"before {day(today)}."))
    if prev is None or prev.problem:
        out.append(Change(card.key, f"{short}: previous reading not available. {prev.problem if prev else ''}".strip(),
                          problem_values(prev.problem) if prev else ()))
        return out
    d0, d1 = day(prev.date), day(card.as_of_date)
    state = []
    # a previous reading with no percentile is not comparable: no flag item
    if card.flag in ("high", "low", "none") and prev.flag in ("high", "low", "none") and prev.flag != card.flag:
        state.append(f"{short} flag: {prev.flag} on {d0}, {card.flag} on {d1}.")
    if card.key == "futures":
        cs = next((s for s in card.secondary if s.label == "curve state"), None)
        rv = next((s for s in card.secondary if s.label == "relative value"), None)
        if cs and cs.reading and prev.curve_state and cs.reading != prev.curve_state:
            state.append((f"{short} curve state: {prev.curve_state} on {d0}, {cs.reading} on {d1}.",
                          (prev.curve_state, cs.reading)))
        if rv and rv.value is not None and prev.dislocations is not None and rv.value != prev.dislocations:
            state.append(f"{short} dislocations: {_count(prev.dislocations)} on {d0}, {_count(rv.value)} on {d1}.")
    out += [Change(card.key, *t) if isinstance(t, tuple) else Change(card.key, t) for t in state]
    if not state:
        out.append(Change(card.key, f"{short}: no change of state from {d0} to {d1}."))
    return out


def build_page(folder: Path, cfg: dict | None = None, today: date | None = None) -> Page:
    cfg = cfg or model.load_config()
    today = today or date.today()
    cards = []
    for c in model.build_cards(folder, cfg):
        if c.built and c.available_from is not None:
            try:
                c = replace(c, freshness=freshness(c.available_from, today, cfg[c.key]["stale_days"]))
            except LookAheadError as e:
                raise LookAheadError(f"{c.key}: {e}") from None
        c = check_flag(c, cfg)
        cards.append(replace(c, note=notes.note_for(c, cfg)) if c.built else c)
    header = tuple(HeaderRow(c.name, c.as_of_date, c.available_from, c.freshness, c.status_text)
                   for c in cards if c.built)
    previous = {c.key: PREVIOUS[c.key](folder, cfg, c) for c in cards
                if c.built and c.status_text != model.NOT_AVAILABLE}
    changes = [ch for c in cards if c.built for ch in changes_for(c, previous.get(c.key), cfg, today)]
    return Page(today=today, cards=tuple(cards), header=header, previous=previous, changes=tuple(changes),
                contradictions=contradictions(cards, cfg))
