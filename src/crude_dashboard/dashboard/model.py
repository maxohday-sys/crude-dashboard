"""Dashboard page v1, page logic: the card model, filled only from output files (A114-A118).

The page reads the files the futures and positioning indicators already write in
data/processed/ and never recomputes an indicator's numbers. Every value on a card is a
value from a file (parsed, not changed); a missing file, a missing column, a "data
missing" row or an unreadable value becomes a fixed "not available" text on that card,
never a crash, so the rest of the page still builds (a config with more cards than slots
is a config error and raises ValueError). No HTML here; display comes in a later step (D6).
Imports core only, never an indicator package (tests/test_architecture.py).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from crude_dashboard.core.config import load_toml

CONFIG_PATH = Path(__file__).with_name("config.toml")
NOT_AVAILABLE = "not available"
NO_PERCENTILE = "not available (no percentile yet)"
FLAGS = ("high", "low")

FUTURES_COLUMNS = ["value", "percentile", "change_since_last_period", "flag", "as_of_date", "available_from",
                   "status", "percentile_window", "contracts_note"]
ASSESSMENT_COLUMNS = ["date", "assessment", "reading", "value", "percentile", "items", "status"]
POSITIONING_COLUMNS = ["value", "percentile", "change_since_last_period", "flag", "as_of_date", "available_from",
                       "status", "percentile_window", "flag_window", "change_unit", "prediction"]
INVENTORY_COLUMNS = ["value", "percentile", "change_since_last_period", "flag", "as_of_date", "available_from",
                     "status", "percentile_window", "flag_window", "change_unit", "evidence_status", "scope",
                     "n_prior_rolling", "n_prior_expanding", "percentile_expanding", "baseline_years", "value_unit"]
STATUSES = ("ok", "data missing")  # the IndicatorOutput statuses (core), shown unchanged (A115)


def load_config(path: Path = CONFIG_PATH) -> dict:
    return load_toml(path)


@dataclass(frozen=True)
class Secondary:
    """One secondary line of a card, from an assessment row (futures: curve state, relative value)."""
    label: str
    reading: str | None = None
    items: str | None = None
    value: float | None = None
    percentile: float | None = None
    status: str | None = None
    problem: str | None = None


@dataclass(frozen=True)
class Card:
    key: str
    name: str
    built: bool
    status_text: str  # the file's status ("ok", "data missing"), "not available" or "not built"
    sources: tuple = ()
    as_of_date: date | None = None
    available_from: date | None = None
    headline_label: str | None = None
    value: float | None = None
    value_unit: str | None = None
    percentile: float | None = None
    window: str | None = None
    window_label: str | None = None
    flag: str | None = None
    change: float | None = None
    change_unit: str | None = None
    change_note: str | None = None
    prediction: str | None = None
    secondary: tuple = ()
    problems: tuple = ()
    freshness: str | None = None  # "current" or "stale" (page field beside status_text, A115); set by page.py
    evidence: str | None = None   # evidence status, as the indicator wrote it (A118)
    note: str | None = None       # one-line note from fixed templates (notes.py); set by page.py
    scope: str | None = None      # inventory only (A152): "US only", as the file wrote it
    sample: str | None = None     # inventory only (A152): the short sample-size clause (A129 P4, A130)


class Problem(str):
    """A problem text the page writes, with the file values embedded in it (`values`, each as
    shown in the text). The word scan masks only those values (notes.py, A118 P7)."""

    def __new__(cls, text: str, values: tuple = ()):
        obj = super().__new__(cls, text)
        obj.values = tuple(values)
        return obj


def problem_values(text) -> tuple:
    return getattr(text, "values", ())


class _Unavailable(Exception):
    """A file problem that makes a card or line "not available"; args[0] is the Problem shown."""


def _read(folder: Path, name: str, columns: list) -> pd.DataFrame:
    path = Path(folder) / name
    if not path.is_file():
        raise _Unavailable(f"Not available: {name} not found.")
    df = read_text_table(path)
    if df is None:
        raise _Unavailable(f"Not available: {name} could not be read.")
    for c in columns:
        if c not in df.columns:
            raise _Unavailable(f"Not available: {name} has no column {c}.")
    return df


def read_text_table(path: Path) -> pd.DataFrame | None:
    """Every cell as the file's text (blanks kept blank), or None if the file cannot be read
    (empty, not UTF-8, or not a valid CSV): a malformed file is "not available", never a crash."""
    try:
        return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")
    except (UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError):
        return None


def _one_row(df: pd.DataFrame, name: str) -> pd.Series:
    if len(df) != 1:
        raise _Unavailable(f"Not available: {name} has {len(df)} rows, expected 1.")
    return df.iloc[0]


def _num(text: str, name: str, column: str) -> float | None:
    if text == "":
        return None
    try:
        return float(text)
    except ValueError:
        raise _Unavailable(Problem(f"Not available: {name} {column} {text!r} is not a number.", (repr(text),))) from None


def _date(text: str, name: str, column: str) -> date | None:
    if text == "":
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise _Unavailable(Problem(f"Not available: {name} {column} {text!r} is not a date.", (repr(text),))) from None


def _short(label: str) -> str:
    """The label before its first comma, semicolon or " (", for the data-missing text (so the
    futures label "M1-M6 spread (front month minus sixth month)", A123, still gives "M1-M6 spread")."""
    return label.split(",")[0].split(";")[0].split(" (")[0]


def flag_display(flag: str, percentile: float | None, name: str, problems: list) -> str:
    """'high' / 'low' as in the file; blank is 'none' only with a percentile (A116)."""
    if flag in FLAGS:
        return flag
    if flag == "":
        return "none" if percentile is not None else NO_PERCENTILE
    problems.append(Problem(f"Not available: {name} flag {flag!r} is not high, low or blank.", (repr(flag),)))
    return NOT_AVAILABLE


def _window_label(window: str, labels: dict, name: str, problems: list) -> str:
    if window in labels:
        return labels[window]
    problems.append(Problem(f"Not available: {name} window {window!r} is not one the page knows.", (repr(window),)))
    return NOT_AVAILABLE


def _status(status: str, has_value: bool, name: str, what: str) -> None:
    """The file's status must be one IndicatorOutput allows and agree with the value."""
    if status not in STATUSES:
        raise _Unavailable(Problem(f"Not available: {name} status {status!r} is not ok or data missing.",
                                   (repr(status),)))
    if status == "ok" and not has_value:
        raise _Unavailable(f"Not available: {name} has status ok but no {what}.")
    if status == "data missing" and has_value:
        raise _Unavailable(f"Not available: {name} has status data missing but a {what}.")


def _as_of(row: pd.Series, name: str, column: str) -> date:
    d = _date(row[column], name, column)
    if d is None:
        raise _Unavailable(f"Not available: {name} has no {column}.")
    return d


def _headline(row: pd.Series, name: str, label: str, window_col: str, labels: dict) -> dict:
    """Card fields common to both headline files; problems collected, values never filled."""
    problems = []
    as_of = _as_of(row, name, "as_of_date")
    value = _num(row["value"], name, "value")
    pct = _num(row["percentile"], name, "percentile")
    status = row["status"]
    _status(status, value is not None, name, "value")
    if status == "data missing":
        problems.append(f"{_short(label)}: data missing on {as_of} (status in {name}).")
    return {"as_of_date": as_of, "available_from": _as_of(row, name, "available_from"),
            "value": value, "percentile": pct, "change": _num(row["change_since_last_period"], name,
                                                              "change_since_last_period"),
            "window": row[window_col], "window_label": _window_label(row[window_col], labels, name, problems),
            "flag": flag_display(row["flag"], pct, name, problems), "status_text": status, "problems": problems}


def _secondary(folder: Path, fc: dict, as_of: date | None) -> tuple:
    name = fc["assessments_file"]
    try:
        df = _read(folder, name, ASSESSMENT_COLUMNS)
    except _Unavailable as e:
        return tuple(Secondary(label, problem=e.args[0]) for label in fc["secondary"])
    lines = []
    for label in fc["secondary"]:
        rows = df[(df["date"] == str(as_of)) & (df["assessment"] == label)]
        if len(rows) != 1:
            lines.append(Secondary(label, problem=f"Not available: {name} has no {label} row for {as_of}."
                                   if rows.empty else f"Not available: {name} has {len(rows)} {label} rows "
                                                      f"for {as_of}."))
            continue
        r = rows.iloc[0]
        try:
            value, pct = _num(r["value"], name, "value"), _num(r["percentile"], name, "percentile")
            _status(r["status"], r["reading"] != "", name, f"{label} reading")
        except _Unavailable as e:
            lines.append(Secondary(label, problem=e.args[0]))
            continue
        if r["status"] == "data missing":
            lines.append(Secondary(label, status="data missing",
                                   problem=f"{label}: data missing on {as_of} (status in {name})."))
            continue
        lines.append(Secondary(label, reading=r["reading"], items=r["items"], value=value, percentile=pct,
                               status=r["status"]))
    return tuple(lines)


def _evidence(folder: Path, fc: dict, as_of: date | None) -> tuple:
    """(evidence text, problem): the directional assessment's reading and items on the as-of date."""
    name, label = fc["assessments_file"], fc["evidence"]
    try:
        df = _read(folder, name, ASSESSMENT_COLUMNS)
    except _Unavailable as e:
        return NOT_AVAILABLE, e.args[0]
    rows = df[(df["date"] == str(as_of)) & (df["assessment"] == label)]
    if len(rows) != 1 or rows.iloc[0]["status"] != "ok" or rows.iloc[0]["reading"] == "":
        what = f"no {label} row" if rows.empty else f"no usable {label} row"
        return NOT_AVAILABLE, f"Not available: {name} has {what} for {as_of}."
    r = rows.iloc[0]
    return (f"{r['reading']}: {r['items']}" if r["items"] else r["reading"]), None


def futures_card(folder: Path, cfg: dict) -> Card:
    fc = cfg["futures"]
    name = fc["headline_file"]
    base = {"key": "futures", "name": fc["name"], "built": True, "sources": (name, fc["assessments_file"]),
            "headline_label": fc["headline_label"], "value_unit": fc["value_unit"], "change_unit": fc["change_unit"]}
    try:
        row = _one_row(_read(folder, name, FUTURES_COLUMNS), name)
        f = _headline(row, name, fc["headline_label"], "percentile_window", fc["window_labels"])
    except _Unavailable as e:
        return Card(**base, status_text=NOT_AVAILABLE, problems=(e.args[0],))
    problems = tuple(f.pop("problems"))
    evidence, ev_problem = _evidence(folder, fc, f["as_of_date"])
    if ev_problem:
        problems += (ev_problem,)
    return Card(**base, **f, change_note=row["contracts_note"] or None, problems=problems,
                secondary=_secondary(folder, fc, f["as_of_date"]), evidence=evidence)


def positioning_card(folder: Path, cfg: dict) -> Card:
    pc = cfg["positioning"]
    name = pc["headline_file"]
    base = {"key": "positioning", "name": pc["name"], "built": True, "sources": (name,),
            "headline_label": pc["headline_label"], "value_unit": pc["value_unit"]}
    try:
        row = _one_row(_read(folder, name, POSITIONING_COLUMNS), name)
        if row["percentile_window"] != row["flag_window"]:
            raise _Unavailable(Problem(f"Not available: {name} percentile_window {row['percentile_window']!r} "
                                       f"differs from flag_window {row['flag_window']!r}.",
                                       (repr(row["percentile_window"]), repr(row["flag_window"]))))
        f = _headline(row, name, pc["headline_label"], "flag_window", pc["window_labels"])
    except _Unavailable as e:
        return Card(**base, status_text=NOT_AVAILABLE, problems=(e.args[0],))
    problems = list(f.pop("problems"))
    change_unit = row["change_unit"]
    if change_unit != pc["expected_change_unit"]:
        problems.append(Problem(f"Not available: {name} change_unit {change_unit!r} is not the unit the page "
                                f"expects ({pc['expected_change_unit']!r}).", (repr(change_unit),)))
        f["change"], change_unit = None, NOT_AVAILABLE
    if not row["prediction"]:
        problems.append(f"Not available: {name} has no prediction.")
    return Card(**base, **f, change_unit=change_unit, prediction=row["prediction"] or None,
                problems=tuple(problems), evidence=row["prediction"] or NOT_AVAILABLE)


def _count_text(text: str, name: str, column: str) -> str:
    """A whole count from the file, shown with thousands separators; anything else is a problem."""
    try:
        return f"{int(text):,}"
    except ValueError:
        raise _Unavailable(Problem(f"Not available: {name} {column} {text!r} is not a whole number.",
                                   (repr(text),))) from None


def inventory_card(folder: Path, cfg: dict) -> Card:
    ic = cfg["inventory"]
    name = ic["headline_file"]
    base = {"key": "inventory", "name": ic["name"], "built": True, "sources": (name,),
            "headline_label": ic["headline_label"], "value_unit": ic["value_unit"]}
    try:
        row = _one_row(_read(folder, name, INVENTORY_COLUMNS), name)
        if row["percentile_window"] != row["flag_window"]:
            raise _Unavailable(Problem(f"Not available: {name} percentile_window {row['percentile_window']!r} "
                                       f"differs from flag_window {row['flag_window']!r}.",
                                       (repr(row["percentile_window"]), repr(row["flag_window"]))))
        if row["value_unit"] != ic["value_unit"]:   # the card prints config's unit (J1 review)
            raise _Unavailable(Problem(f"Not available: {name} value_unit {row['value_unit']!r} is not the unit "
                                       f"the page expects ({ic['value_unit']!r}).", (repr(row["value_unit"]),)))
        f = _headline(row, name, ic["headline_label"], "flag_window", ic["window_labels"])
    except _Unavailable as e:
        return Card(**base, status_text=NOT_AVAILABLE, problems=(e.args[0],))
    problems = list(f.pop("problems"))
    change_unit = row["change_unit"]
    if change_unit != ic["expected_change_unit"]:
        problems.append(Problem(f"Not available: {name} change_unit {change_unit!r} is not the unit the page "
                                f"expects ({ic['expected_change_unit']!r}).", (repr(change_unit),)))
        f["change"], change_unit = None, NOT_AVAILABLE
    sample = None
    try:
        pe = _num(row["percentile_expanding"], name, "percentile_expanding")
        sample = ic["sample"].format(n_rolling=_count_text(row["n_prior_rolling"], name, "n_prior_rolling"),
                                     n_expanding=_count_text(row["n_prior_expanding"], name, "n_prior_expanding"),
                                     pct_expanding="not available" if pe is None else f"{pe:.2f}",
                                     years=_count_text(row["baseline_years"], name, "baseline_years"))
    except _Unavailable as e:
        if f["value"] is not None:
            problems.append(e.args[0])
    if not row["evidence_status"]:
        problems.append(f"Not available: {name} has no evidence_status.")
    return Card(**base, **f, change_unit=change_unit, prediction=row["evidence_status"] or None,
                problems=tuple(problems), evidence=row["evidence_status"] or NOT_AVAILABLE,
                scope=row["scope"] or None, sample=sample)


def _key(name: str) -> str:
    return name.lower().replace(" ", "_")


def placeholder(name: str, cfg: dict) -> Card:
    return Card(key=_key(name), name=name, built=False, status_text=cfg["page"]["not_built"])


def build_cards(folder: Path, cfg: dict | None = None) -> list:
    """The page's cards in grid order: futures, positioning, inventory (I6.1), then the placeholders."""
    cfg = cfg or load_config()
    cards = [futures_card(folder, cfg), positioning_card(folder, cfg), inventory_card(folder, cfg)]
    cards += [placeholder(n, cfg) for n in cfg["page"]["placeholders"]]
    if len(cards) > cfg["page"]["slots"]:
        raise ValueError(f"{len(cards)} cards do not fit the {cfg['page']['slots']} slots")
    return cards
