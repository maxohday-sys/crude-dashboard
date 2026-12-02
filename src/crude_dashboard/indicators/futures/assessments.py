"""Phase 5 assessments (decisions E1-E7 by Max, A103): descriptive readings built only from
tables that already exist.

P5.1 curve state (E1, E2): each ICE trading day, the 20-day change in the rolled M1-M6
spread, near minus far, as % of the M1 price on the window's first day (spread momentum,
A84), against its rolling percentile (shared conventions): "tightening" at 0.90 or above,
"loosening" at 0.10 or below (both inclusive, the package's flag levels), "neutral" in
between; blank with status "data missing" when the change or the percentile is blank. A
state reading, not a forecast (H3 not supported in A100, A138). It shares the M1-M6 spread with
the headline (A80), so the two are not independent signals. A reading for day t uses only
the day-t row, so it is usable from that row's price_available_from (A57).

P5.2 relative-value dislocations (E3, E4, E5; A105): each day, every flagged item: the
relative-value pairs' dashboard flags (z beyond the flag level; the front pair has none,
A93) and the butterflies' dashboard curvature flags. For each leg contract: the day's
volume (PX_VOLUME, a proxy), the open interest of the previous ICE trading day (open
interest is public one ICE trading day after the price, A57, so that is the latest public
when the day's reading is) and the day's unchanged-settlement flag (A56), each in its own
column. Liquidity: "fails liquidity" when a leg's volume or open interest is below its
minimum (inclusive minimums, config min_leg_volume, min_leg_oi; not sourced, A103) or is
blank or not yet public (reason "data missing", as the plan Max accepted says); otherwise
"pass". "possibly stale" when any leg's settlement is unchanged. Items are flagged, never
dropped; a known issue on the source row is carried. fail_counts gives the counts at scaled
minimums by the same rule (sensitivity only, E3).

P5.3 directional (E7, A106): "no evidence" every day while no pre-registered Phase 4
hypothesis is supported, never "neutral". A supported verdict stops the build, so Max
designs the rule before any signal feeds it. Block (g) (A139): the verdicts are A100's, frozen
in config.toml [prereg_run], on every build; a --rerun-backtest build's own verdicts appear only
in the notes' labels (A138), never in the reading or the items, and never stop the build.

P5.4 (A107): summary gives one row per day and assessment (futures_assessments.csv);
format_report is the plain-English report, leading with the latest day's three readings;
notes names the Phase 4 tests of the same signals and their verdicts.
Built by the futures build: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
"""
from __future__ import annotations

import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.output import STATUS_MISSING, STATUS_OK
from crude_dashboard.indicators.futures import evaluation as ev
from crude_dashboard.indicators.futures import runs

TIGHTENING, NEUTRAL, LOOSENING = "tightening", "neutral", "loosening"
WINDOWS = ("expanding", "rolling")
CURVE_COLUMNS = ["date", "reading", "pair", "horizon_days", "base_date", "chg_usd_bbl", "chg_pct_m1", "window",
                 "percentile", "status", "price_available_from"]


def curve_reading(percentile, chg, low: float, high: float):
    """Tightening at or above high, loosening at or below low, else neutral; None if blank."""
    if percentile is None or chg is None or pd.isna(percentile) or pd.isna(chg):
        return None
    if percentile >= high:
        return TIGHTENING
    if percentile <= low:
        return LOOSENING
    return NEUTRAL


def curve_state(mom: pd.DataFrame, pair, horizon: int, window: str, low: float, high: float) -> pd.DataFrame:
    """The daily curve state from the spread momentum table (P3.3)."""
    if not low < high:
        raise DataError(f"curve state: low {low} must be below high {high}")
    if window not in WINDOWS:
        raise DataError(f"curve state: window {window!r} is not one of {WINDOWS}")
    name = f"M{pair[0]}-M{pair[1]}"
    g = mom[(mom["pair"] == name) & (mom["horizon_days"] == horizon)]
    if g.empty:
        raise DataError(f"curve state: no {horizon}-day spread momentum for {name}")
    if g["date"].duplicated().any():
        raise DataError(f"curve state: more than one row for a day ({name}, {horizon} days)")
    g = g.sort_values("date", kind="stable").reset_index(drop=True)
    pct = g[f"percentile_{window}"]
    reading = [curve_reading(p, c, low, high) for p, c in zip(pct, g["chg_pct_m1"])]
    out = pd.DataFrame({
        "date": g["date"], "reading": pd.Series(reading, dtype=object), "pair": name, "horizon_days": horizon,
        "base_date": g["base_date"], "chg_usd_bbl": g["chg_usd_bbl"], "chg_pct_m1": g["chg_pct_m1"],
        "window": window, "percentile": pct,
        "status": [STATUS_OK if r is not None else STATUS_MISSING for r in reading],
        "price_available_from": g["price_available_from"]})
    return out[CURVE_COLUMNS]


RV_LEG_COLS = ("ticker_near", "ticker_mid", "ticker_far")
FLY_LEG_COLS = ("ticker_a", "ticker_b", "ticker_c")
PASS, FAILS = "pass", "fails liquidity"
LEG_COLUMNS = [f"{c}_{k}" for k in (1, 2, 3) for c in ("ticker", "volume", "oi", "unchanged")]
DIS_COLUMNS = (["date", "item", "kind", "side", "measure", "value", "tickers"] + LEG_COLUMNS
               + ["volume_min", "oi_min", "oi_date", "liquidity", "liquidity_reason", "leg_data_missing",
                  "possibly_stale", "unchanged_tickers", "known_issue", "price_available_from"])


def _flagged(rv: pd.DataFrame, cv: pd.DataFrame, window: str) -> pd.DataFrame:
    a = rv[rv["dashboard_flag"].notna()]
    a = pd.DataFrame({"date": a["date"], "item": a["pair"], "kind": "relative value", "side": a["dashboard_flag"],
                      "measure": "zscore", "value": a["zscore"],
                      "legs": list(zip(*[a[c] for c in RV_LEG_COLS])) if len(a) else [],
                      "known_issue": a["known_issue"], "price_available_from": a["price_available_from"], "_o": 0})
    b = cv[cv["dashboard_flag"].notna()]
    b = pd.DataFrame({"date": b["date"], "item": b["butterfly"], "kind": "butterfly", "side": b["dashboard_flag"],
                      "measure": f"percentile_{window}", "value": b[f"percentile_{window}"],
                      "legs": list(zip(*[b[c] for c in FLY_LEG_COLS])) if len(b) else [],
                      "known_issue": b["known_issue"], "price_available_from": b["price_available_from"], "_o": 1})
    parts = [x for x in (a, b) if len(x)] or [a]  # no empty part in the concat (pandas FutureWarning)
    return pd.concat(parts, ignore_index=True).sort_values(["date", "_o"], kind="stable").reset_index(drop=True)


def _blank(x) -> bool:
    return x is None or pd.isna(x)


def liquidity(legs, vols, ois, min_volume: float, min_oi: float) -> tuple:
    """(result, reason) for one item: "fails liquidity" when a leg's volume or open interest
    is below its minimum (inclusive minimums) or blank (reason "data missing", PLAN Phase 5
    item 2, A103); otherwise "pass". The one rule used by dislocations and fail_counts."""
    parts = []
    for t, v, o in zip(legs, vols, ois):
        parts += ([f"data missing: volume blank on {t}"] if _blank(v) else
                  [f"volume {v:,.0f} on {t}"] if v < min_volume else [])
        parts += ([f"data missing: no open interest public yet on {t}"] if _blank(o) else
                  [f"open interest {o:,.0f} on {t}"] if o < min_oi else [])
    parts = list(dict.fromkeys(parts))  # a contract used twice is named once
    return (FAILS, "; ".join(parts)) if parts else (PASS, None)


def dislocations(rv: pd.DataFrame, cv: pd.DataFrame, daily: pd.DataFrame, days: list, min_volume: float,
                 min_oi: float, window: str) -> pd.DataFrame:
    """One row per (day, flagged item), date-major, relative-value pairs before butterflies."""
    if window not in WINDOWS:
        raise DataError(f"dislocations: window {window!r} is not one of {WINDOWS}")
    if daily[["ticker", "date"]].duplicated().any():
        raise DataError("dislocations: more than one daily row for a contract and day")
    pos = {d: i for i, d in enumerate(days)}
    rec = {(t, d): (v, o, u) for t, d, v, o, u in zip(daily["ticker"], daily["date"], daily["px_volume"],
                                                       daily["open_int"], daily["px_unchanged"])}
    rows = []
    for r in _flagged(rv, cv, window).itertuples(index=False):
        if r.date not in pos:
            raise DataError(f"dislocations: {r.date} is not an ICE trading day")
        i = pos[r.date]
        prev = days[i - 1] if i > 0 else None  # open interest is public one ICE day after the price (A57)
        legs = list(r.legs)
        for t in legs:
            if (t, r.date) not in rec:
                raise DataError(f"dislocations {r.item}: no daily row for {t} on {r.date}")
        # nullable counts (pd.NA) become None, others float, so the output columns are float64
        vols = [None if _blank(rec[(t, r.date)][0]) else float(rec[(t, r.date)][0]) for t in legs]
        ois = [None if prev is None or (t, prev) not in rec or _blank(rec[(t, prev)][1]) else float(rec[(t, prev)][1])
               for t in legs]
        unch = [bool(rec[(t, r.date)][2]) for t in legs]
        liq, reason = liquidity(legs, vols, ois, min_volume, min_oi)
        kv, ko = [v for v in vols if not _blank(v)], [o for o in ois if not _blank(o)]
        row = {"date": r.date, "item": r.item, "kind": r.kind, "side": r.side, "measure": r.measure,
               "value": r.value, "tickers": "/".join(legs)}
        for k, (t, v, o, u) in enumerate(zip(legs, vols, ois, unch), start=1):
            row.update({f"ticker_{k}": t, f"volume_{k}": v, f"oi_{k}": o, f"unchanged_{k}": u})
        stale = list(dict.fromkeys(t for t, u in zip(legs, unch) if u))
        row.update({"volume_min": min(kv) if kv else float("nan"), "oi_min": min(ko) if ko else float("nan"),
                    "oi_date": prev, "liquidity": liq, "liquidity_reason": reason,
                    "leg_data_missing": len(kv) < len(legs) or len(ko) < len(legs), "possibly_stale": bool(stale),
                    "unchanged_tickers": "/".join(stale) or None,
                    "known_issue": None if _blank(r.known_issue) else r.known_issue,
                    "price_available_from": r.price_available_from})
        rows.append(row)
    out = pd.DataFrame(rows, columns=DIS_COLUMNS)
    for c in ["value", "volume_min", "oi_min"] + [f"{c}_{k}" for k in (1, 2, 3) for c in ("volume", "oi")]:
        out[c] = out[c].astype("float64")
    return out


def fail_counts(dis: pd.DataFrame, min_volume: float, min_oi: float, factors) -> dict:
    """factor -> {item: (failing, flagged, failing for data missing)} with both minimums
    scaled by factor, by the same liquidity rule. Sensitivity only (E3): never used to choose."""
    out = {}
    for k in factors:
        res = [liquidity([r[f"ticker_{j}"] for j in (1, 2, 3)], [r[f"volume_{j}"] for j in (1, 2, 3)],
                         [r[f"oi_{j}"] for j in (1, 2, 3)], k * min_volume, k * min_oi)
               for _, r in dis.iterrows()]
        fail = pd.Series([x[0] == FAILS for x in res], index=dis.index)
        miss = pd.Series([x[1] is not None and "data missing" in x[1] for x in res], index=dis.index)
        out[k] = {item: (int(fail[g.index].sum()), len(g), int(miss[g.index].sum()))
                  for item, g in dis.groupby("item", sort=False)}
    return out


NO_EVIDENCE = "no evidence"
NOT_SHOWN = "bullish, neutral and bearish are not shown"


def directional_note(run: runs.RunLabel) -> str:
    """The directional note, naming the run its verdicts come from (PLAN L3, A138): A100's recorded
    verdicts first, then this build's rerun when it is an extended-sample check or differs; on an
    ordinary build (no rerun, A139) that the verdicts are as recorded in config.toml."""
    rec = [h for h, v in run.prereg_verdicts.items() if v == ev.SUPPORTED]
    s = (f"{'no futures signal' if not rec else ', '.join(rec)} passed the pre-registered Phase 4 backtest (A100, "
         f"pull ending {_d(run.prereg_end)})")
    if run.kind == runs.FROZEN:
        s += "; not rerun on this build, verdicts as recorded in config.toml (A139)"
    elif run.kind == runs.SPEC_DIFFERS:
        s += (f"; the exploratory run on the pull ending {_d(run.pull_end)} has a specification that differs from the "
              f"pre-registration, so its verdicts are not evidence either way, {runs.EXPLORATORY}")
    elif not run.same_ids:
        s += (f"; {runs.where_differs(run)} tests {', '.join(run.verdicts) or 'no hypothesis'}, not A100's "
              f"{', '.join(run.prereg_verdicts)}, {runs.EXPLORATORY}")
    elif run.differs:
        s += (f"; {runs.where_differs(run)} gives a different verdict for "
              + ", ".join(f"{h} ({run.verdicts[h]})" for h in run.differs) + f", {runs.EXPLORATORY}")
    elif run.kind == runs.EXTENDED:
        s += (f"; the extended-sample check on the pull ending {_d(run.pull_end)} (same specification, nothing tuned, "
              "not new confirmation, A138) gives the same verdicts")
    return f"{s}; {NOT_SHOWN}"
DIRECTIONAL_COLUMNS = ["date", "reading", "verdicts", "status", "note", "available_from"]


def directional(verdicts: dict, expected_ids, dates, available_from, *, run: runs.RunLabel) -> pd.DataFrame:
    """P5.3 (PLAN Phase 5 item 3, E7, A106): "no evidence" every day while no pre-registered
    hypothesis is supported; never "neutral". A supported verdict stops the build, so Max
    designs the directional rule first. Any other verdict (not supported, opposite to
    prediction, insufficient evidence) is not validated. verdicts are A100's recorded ones (A139):
    they must equal the run label's prereg_verdicts; the label says whether a rerun stands beside them."""
    if list(verdicts) != list(expected_ids):
        raise DataError(f"directional: verdicts for {list(verdicts)}, expected {list(expected_ids)}")
    known = {ev.SUPPORTED, ev.NOT_SUPPORTED, ev.OPPOSITE, ev.INSUFFICIENT}
    bad = {h: v for h, v in verdicts.items() if v not in known}
    if bad:
        raise DataError(f"directional: unknown verdicts {bad}")
    sup = [h for h, v in verdicts.items() if v == ev.SUPPORTED]
    if sup:
        raise DataError(f"directional: {', '.join(sup)} supported; the directional rule needs Max's design "
                        "(PLAN Phase 5 item 3, A106)")
    dates, available_from = list(dates), list(available_from)
    if len(dates) != len(available_from):
        raise DataError("directional: dates and available_from differ in length")
    if dict(verdicts) != run.prereg_verdicts:
        raise DataError(f"directional: the verdicts {dict(verdicts)} are not A100's recorded verdicts "
                        f"{run.prereg_verdicts} (A139)")
    return pd.DataFrame({"date": dates, "reading": NO_EVIDENCE,
                         "verdicts": "; ".join(f"{h} {v}" for h, v in verdicts.items()), "status": STATUS_OK,
                         "note": directional_note(run), "available_from": available_from}, columns=DIRECTIONAL_COLUMNS)


# P5.4: the assessments table and the plain-English report (A107)
ASSESSMENTS = ("curve state", "relative value", "directional")
ASSESS_COLUMNS = ["date", "assessment", "reading", "value", "percentile", "items", "status", "note",
                  "available_from"]
DISLOCATIONS, NONE = "dislocations", "none"
PARTIAL = "not every item has its measure yet, so the count covers only the items measured"
MEASURE_WORDS = {"zscore": "z-score", "percentile_rolling": "rolling percentile",
                 "percentile_expanding": "expanding percentile"}


def _measures_defined(rv: pd.DataFrame, cv: pd.DataFrame, exclude, window: str) -> dict:
    """day -> True when every dashboard item (relative-value pairs not excluded, every
    butterfly) has its measure that day, so "no dislocation" can be said."""
    r = rv[~rv["pair"].isin(exclude)].groupby("date")["zscore"].apply(lambda z: bool(z.notna().all()))
    c = cv.groupby("date")[f"percentile_{window}"].apply(lambda p: bool(p.notna().all()))
    return {d: bool(r.get(d, False)) and bool(c.get(d, False)) for d in set(r.index) | set(c.index)}


def summary(curve: pd.DataFrame, dis: pd.DataFrame, dirn: pd.DataFrame, rv: pd.DataFrame, cv: pd.DataFrame,
            exclude, window: str, notes: dict) -> pd.DataFrame:
    """One row per day and assessment, date-major: curve state, relative value, directional."""
    days = list(curve["date"])
    if list(dirn["date"]) != days:
        raise DataError("assessments: the directional days differ from the curve state days")
    if not set(dis["date"]) <= set(days):
        raise DataError("assessments: dislocation days that are not curve state days")
    defined = _measures_defined(rv, cv, exclude, window)
    by_day = {d: g for d, g in dis.groupby("date", sort=False)}
    rows = []
    for c, dr in zip(curve.itertuples(index=False), dirn.itertuples(index=False)):
        d = c.date
        rows.append({"date": d, "assessment": "curve state", "reading": c.reading, "value": c.chg_pct_m1,
                     "percentile": c.percentile,
                     "items": (f"{c.pair}, {c.horizon_days}-day change {c.chg_usd_bbl:+.2f} $/bbl since {c.base_date}"
                               if c.reading is not None else None),
                     "status": c.status, "note": notes["curve state"], "available_from": c.price_available_from})
        g = by_day.get(d)
        if g is not None:
            reading, n = DISLOCATIONS, len(g)
            items = "; ".join(f"{r.item} {r.side} ({r.liquidity}{', possibly stale' if r.possibly_stale else ''})"
                              for r in g.itertuples(index=False))
            if not defined.get(d, False):  # a count over the items measured so far only (A107)
                items += f"; {PARTIAL}"
        elif defined.get(d, False):
            reading, n, items = NONE, 0, None
        else:
            reading, n, items = None, float("nan"), None
        rows.append({"date": d, "assessment": "relative value", "reading": reading, "value": n,
                     "percentile": float("nan"), "items": items,
                     "status": STATUS_OK if reading is not None else STATUS_MISSING, "note": notes["relative value"],
                     "available_from": c.price_available_from})
        rows.append({"date": d, "assessment": "directional", "reading": dr.reading, "value": float("nan"),
                     "percentile": float("nan"), "items": dr.verdicts, "status": dr.status, "note": dr.note,
                     "available_from": dr.available_from})
    out = pd.DataFrame(rows, columns=ASSESS_COLUMNS)
    out["value"] = out["value"].astype("float64")
    out["percentile"] = out["percentile"].astype("float64")
    return out


def _d(x) -> str:
    return "blank" if x is None or pd.isna(x) else f"{pd.Timestamp(x):%d %b %Y}"


def _dislocation_text(r) -> str:
    t = f"{r.item} {r.side} ({MEASURE_WORDS.get(r.measure, r.measure)} {r.value:.4f}); "
    if r.liquidity == PASS:
        t += (f"pass (lowest leg volume {r.volume_min:,.0f} lots, lowest open interest {r.oi_min:,.0f} lots on "
              f"{_d(r.oi_date)})")
    else:
        t += f"fails liquidity ({r.liquidity_reason})"
    if r.possibly_stale:
        t += f"; possibly stale (unchanged settlement on {r.unchanged_tickers})"
    return t


def format_report(curve: pd.DataFrame, dis: pd.DataFrame, dirn: pd.DataFrame, counts: dict, acfg: dict,
                  headline: dict | None, notes: dict, rv_latest: str | None) -> str:
    """The plain-English Phase 5 report (A107): the three readings on the latest day first.
    rv_latest is the latest day's relative-value reading from summary (None: data missing)."""
    c, dr = curve.iloc[-1], dirn.iloc[-1]
    day = c["date"]
    L = ["Brent futures Phase 5 assessments in plain English (A103-A107)", "=" * 62, "",
         f"Readings on {_d(day)} (usable from {_d(c['price_available_from'])}):"]
    if c["reading"] is None:
        L.append("- Curve state: data missing (no rolling percentile on this day).")
    else:
        L.append(f"- Curve state: {c['reading'].upper()}. Over {acfg['curve_horizon']} ICE trading days since "
                 f"{_d(c['base_date'])}, the rolled {c['pair']} spread changed {c['chg_usd_bbl']:+.2f} $/bbl "
                 f"({c['chg_pct_m1']:+.2f}% of the M1 price); that change is at the {c['percentile']:.4f} rolling "
                 f"percentile (tightening at {acfg['curve_high']:.2f} or above, loosening at {acfg['curve_low']:.2f} "
                 "or below).")
    today = dis[dis["date"] == day]
    if len(today):
        L.append(f"- Relative value: {len(today)} dislocation{'s' if len(today) > 1 else ''}: "
                 + "; and ".join(_dislocation_text(r) for r in today.itertuples(index=False)) + ".")
    elif rv_latest is None:
        L.append("- Relative value: data missing (not every item has its measure on this day).")
    else:
        L.append("- Relative value: no dislocation.")
    L.append(f"- Directional: {dr['reading'].upper()}. {dr['note'][0].upper() + dr['note'][1:]}.")
    hl = ("headline disabled" if headline is None else
          f"headline on {_d(headline['as_of_date'])}: M1-M6 {headline['value']:.2f} $/bbl, rolling percentile "
          f"{headline['percentile']:.4f}, flag {'none' if _blank(headline['flag']) else headline['flag']}")
    L += ["", "The curve state and the headline both derive from the M1-M6 spread, so they should not be counted as "
          f"two independent signals ({hl}).", "",
          "What the readings are",
          f"- Curve state: {notes['curve state']}.",
          f"- Relative value: {notes['relative value']}.",
          "- Directional: only a hypothesis supported by the pre-registered Phase 4 backtest may feed it; while none "
          "is, it says \"no evidence\", never \"neutral\" (E7, A106).", "",
          f"History, {_d(curve['date'].iloc[0])} to {_d(day)}"]
    vc = curve["reading"].value_counts()
    first = curve.loc[curve["reading"].notna(), "date"]
    L.append(f"- Curve state days: tightening {vc.get(TIGHTENING, 0):,}, neutral {vc.get(NEUTRAL, 0):,}, loosening "
             f"{vc.get(LOOSENING, 0):,}, data missing {int(curve['reading'].isna().sum()):,} "
             f"(first reading {_d(first.iloc[0]) if len(first) else 'none'}).")
    lo, hi = acfg["liquidity_sensitivity"]
    L += ["- Dislocations by item: days flagged; days failing liquidity at the minimums (of which for missing "
          f"data); days failing at {lo:g} and at {hi:g} times the minimums (sensitivity only); days possibly stale.",
          f"{'item':<18s}{'days':>5s}{'fail (missing data)':>21s}{'half':>9s}{'double':>9s}{'stale':>9s}"]
    stale = dis.groupby("item", sort=False)["possibly_stale"].sum()
    for item, (f, n, m) in counts[1.0].items():
        L.append(f"{item:<18s}{n:>5d}{f'{f} ({m})':>21s}{counts[lo][item][0]:>9d}{counts[hi][item][0]:>9d}"
                 f"{int(stale.get(item, 0)):>9d}")
    mv, mo = acfg["min_leg_volume"], acfg["min_leg_oi"]
    L.append(f"- Liquidity minimums: {mv:,} lots of volume and {mo:,} lots of open interest per leg. Not sourced: "
             "Claude's proposals from the data and the contract size, accepted by Max (A103). "
             f"Half ({lo * mv:,.0f} / {lo * mo:,.0f}) and double ({hi * mv:,.0f} / {hi * mo:,.0f}) are sensitivity "
             "only, never used to choose.")
    return "\n".join(L)


def notes(bt: dict, verdicts: dict, acfg: dict, *, run: runs.RunLabel) -> dict:
    """The plain-English note of each descriptive reading, naming the Phase 4 tests of the
    same signals and their verdicts, each with the run it comes from (A100 or an extended-sample
    check, PLAN L3, A138). verdicts are A100's recorded ones (A139), as for directional."""
    if dict(verdicts) != run.prereg_verdicts:
        raise DataError(f"notes: the verdicts {dict(verdicts)} are not A100's recorded verdicts "
                        f"{run.prereg_verdicts} (A139)")

    def tests(*sig):
        hs = [h["id"] for h in bt["hypotheses"] if h["signal"] in sig]
        return "; ".join(f"{h}: {runs.verdict_phrase(run, h)}" for h in hs)

    def tested(*sig):  # G2 (A139): short tags, the runs defined once in the note
        hs = [h for h in bt["hypotheses"] if h["signal"] in sig]
        return " and ".join(f"{h['series']} ({h['id']}: {runs.tagged_phrase(run, h['id'])})" for h in hs)
    return {"curve state": (f"a state reading of the last {acfg['curve_horizon']} ICE trading days, descriptive and "
                            f"not a forecast (the Phase 4 test of spread momentum, {tests('spread_momentum')})"),
            "relative value": ("flagged spreads and butterflies, called dislocations, not opportunities. "
                               f"{runs.runs_defined(run)} The Phase 4 "
                               f"tests covered only {tested('curvature', 'relative_value')}, and the other "
                               f"items were not tested; every leg needs {acfg['min_leg_volume']:,} lots of volume "
                               f"and {acfg['min_leg_oi']:,} lots of open interest as public at the time, a blank or "
                               "not-yet-public value fails as data missing, and no item is dropped (A103, A105)")}
