"""Validation of the EIA weekly stocks files (inventory I1.1): checks, timing and labels.

Checks every configured series by EIA id and exact name, the weeks (Fridays, ascending,
gaps reported, never filled), the identities and PADD sums (reported with counts), the
revision check against each saved issue's Table 4 (A132 D1, D3), the availability of every
week from the issue index (A132 D2), the release-date guard, the known-issue labels
(A132 D1, D6, finding 3, the 2015-01-02 break), the two definition switches located between
consecutive issues (I1.1b, A141) and the notes quoted from wpsr_notes.pdf.
A blocking problem raises DataError; nothing is written. Run (prints the report):
    PYTHONPATH=src python -m crude_dashboard.indicators.inventory.validation
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import loader

FRIDAY = 4


@dataclass(frozen=True)
class SeriesInfo:
    series_id: str
    name: str
    first: date
    last: date
    n: int


@dataclass(frozen=True)
class IdentityResult:
    name: str
    n_weeks: int
    n_exact: int
    diff_counts: dict          # difference (total - sum of parts) -> number of weeks
    largest: list              # up to 5 (date, difference), largest absolute first


@dataclass(frozen=True)
class RevisionRow:
    file: str
    issue_date: date
    week: date
    row: str
    series_id: str
    as_published: int
    series_value: int
    status: str                # "match" or "explained: <known issue id>"


@dataclass(frozen=True)
class SwitchResult:
    known_issue: str
    row: str
    week: date                 # last week printed on the old definition as a latest week
    old_issue: date
    new_issue: date
    old_previous: int          # old issue, previous-week column (old definition)
    printed_old: int           # old issue, `week` (old definition)
    printed_new: int           # new issue, `week` in its previous-week column (restated)
    restatement: int           # printed_old - printed_new
    new_latest_week: date
    new_latest: int            # new issue, its own latest week (restated definition)


@dataclass
class WpsrResult:
    files: list
    series: list
    gaps: list
    identities: list
    revisions: list
    comparisons: list
    availability: pd.DataFrame
    timing_counts: dict
    long_gaps: list
    index: loader.IndexRead
    labels: pd.DataFrame
    notes: list
    derived: SeriesInfo
    guard: tuple
    extra: dict = field(default_factory=dict)
    switches: list = field(default_factory=list)


def check_series(long: pd.DataFrame, expected: dict) -> list[SeriesInfo]:
    """Each configured id present, with exactly the configured name."""
    out = []
    for sid, name in expected.items():
        rows = long[long["series_id"] == sid]
        if rows.empty:
            raise DataError(f"series {sid} ({name}) not found in the WPSR files")
        got = rows["name"].iloc[0]
        if got != name:
            raise DataError(f"series {sid}: name {got!r}, expected {name!r}")
        out.append(SeriesInfo(sid, name, min(rows["date"]), max(rows["date"]), len(rows)))
    return out


def check_weeks(weeks: list[date]) -> list[tuple]:
    """All Fridays, strictly ascending; returns every step longer than 7 days (never filled)."""
    bad = [d for d in weeks if d.weekday() != FRIDAY]
    if bad:
        raise DataError(f"weeks not ending on a Friday: {bad[:5]}")
    gaps = []
    for a, b in zip(weeks, weeks[1:]):
        step = (b - a).days
        if step <= 0:
            raise DataError(f"weeks not strictly ascending: {a} then {b}")
        if step != 7:
            gaps.append((a, b, step))
    return gaps


def to_wide(long: pd.DataFrame) -> pd.DataFrame:
    w = long.pivot(index="date", columns="series_id", values="value")
    return w.sort_index().astype("Int64")


def add_derived(wide: pd.DataFrame, d: dict) -> pd.DataFrame:
    """Total products (A132 D4): minuend - subtrahend; blank where either is blank."""
    out = wide.copy()
    out[d["id"]] = (wide[d["minuend"]] - wide[d["subtrahend"]]).astype("Int64")
    if (out[d["id"]].dropna() < 0).any():
        raise DataError(f"{d['id']} is negative on some week")
    return out


def identity_check(wide: pd.DataFrame, name: str, total: str, parts: list,
                   before: date | None = None) -> IdentityResult:
    cols = [total] + list(parts)
    sub = wide[cols].dropna()
    if before is not None:
        sub = sub[sub.index < before]
    diff = (sub[total] - sub[list(parts)].sum(axis=1)).astype("int64")
    counts = dict(sorted(Counter(diff.tolist()).items()))
    nz = diff[diff != 0]
    largest = sorted(((d, int(v)) for d, v in nz.items()), key=lambda x: (-abs(x[1]), x[0]))[:5]
    return IdentityResult(name, len(sub), int((diff == 0).sum()), counts, largest)


def availability(weeks: list[date], issues: list, before_label: str) -> pd.DataFrame:
    """available_from per week = release date of the issue carrying it (A132 D2, finding 6).

    Weeks from the index's first data week on must each have exactly one issue; earlier
    weeks get no date and before_label. An index week missing from the series stops.
    """
    by_week = {}
    for i in issues:
        if i.data_week in by_week:
            raise DataError(f"index: two issues carry week {i.data_week}")
        by_week[i.data_week] = i.release_date
    first = min(by_week)
    wset = set(weeks)
    missing = sorted(w for w in by_week if w not in wset)
    if missing:
        raise DataError(f"index weeks absent from the series files: {missing[:5]}")
    rows = []
    for w in weeks:
        if w < first:
            rows.append((w, None, before_label))
        elif w in by_week:
            rows.append((w, by_week[w], ""))
        else:
            raise DataError(f"week {w} has no issue in the index")
    return pd.DataFrame(rows, columns=["date", "available_from", "timing_label"])


def timing_distribution(av: pd.DataFrame):
    dated = av.dropna(subset=["available_from"])
    gaps = [((r.available_from - r.date).days, r.date, r.available_from) for r in dated.itertuples()]
    return dict(sorted(Counter(g for g, _, _ in gaps).items())), [g for g in gaps if g[0] > 6]


def check_guard(av: pd.DataFrame, files: list) -> tuple:
    """The latest week's available_from is on or before every file's Contents release date."""
    last = av.iloc[-1]
    if pd.isna(last["available_from"]):
        raise DataError(f"latest week {last['date']} has no issue date")
    release = min(f.release_date for f in files)
    if last["available_from"] > release:
        raise DataError(f"latest week {last['date']}: available_from {last['available_from']} "
                        f"after the files' release date {release}")
    return last["date"], last["available_from"], release


def revision_check(issues_t4: list, index: list, wide: pd.DataFrame, cfg: dict) -> list:
    """As-published values against the series (A132 D1, D3). Unexplained difference stops."""
    by_release = {}
    for i in index:
        by_release.setdefault(i.release_date, []).append(i.data_week)
    rows = []
    for t in issues_t4:
        weeks = by_release.get(t.issue_date)
        if not weeks:
            raise DataError(f"{t.file}: issue date {t.issue_date} is not in the index")
        if t.latest_week not in weeks:
            raise DataError(f"{t.file}: latest week {t.latest_week}, the index gives {weeks} "
                            f"for the {t.issue_date} issue")
        if t.latest_week not in wide.index:
            raise DataError(f"{t.file}: week {t.latest_week} not in the series files")
        for rc in cfg["wpsr"]["revision_check"]:
            pub = t.latest[rc["row"]]
            val = wide.at[t.latest_week, rc["series"]]
            if pub is None or pd.isna(val):
                raise DataError(f"{t.file}: {rc['row']} or {rc['series']} blank for {t.latest_week}")
            if pub == val:
                status = "match"
            elif "explained_by" in rc and t.latest_week <= rc["explained_until"]:
                alt = wide.at[t.latest_week, rc["explained_by"]]
                if pd.isna(alt):
                    raise DataError(f"{t.file}: {rc['explained_by']} blank for {t.latest_week}; "
                                    f"the {rc['row']} difference cannot be checked")
                if pub != alt:
                    raise DataError(f"{t.file}: {rc['row']} as published {pub} equals neither "
                                    f"{rc['series']} {int(val)} nor {rc['explained_by']} {int(alt)}, unexplained")
                status = f"explained: {rc['known_issue']}"
            else:
                raise DataError(f"{t.file}: {rc['row']} as published {pub} differs from "
                                f"{rc['series']} {int(val)} for {t.latest_week}, unexplained")
            rows.append(RevisionRow(t.file, t.issue_date, t.latest_week, rc["row"], rc["series"],
                                    int(pub), int(val), status))
    return rows


def _at(wide, week, sid, what):
    if week not in wide.index or pd.isna(wide.at[week, sid]):
        raise DataError(f"{what}: {sid} has no value for {week}")
    return int(wide.at[week, sid])


def switch_check(issues_t4: list, index: list, wide: pd.DataFrame, switches: list, ki: dict) -> list:
    """Locate each definition switch between two consecutive issues (I1.1b, A141). Stops on any mismatch."""
    by_issue = {t.issue_date: t for t in issues_t4}
    releases = sorted({i.release_date for i in index})
    out = []
    for s in switches:
        name, row, week = s["known_issue"], s["row"], s["week"]
        if name not in ki:
            raise DataError(f"switch {name}: unknown known issue (not in [wpsr.known_issues])")
        if week != ki[name]["until"]:
            raise DataError(f"switch {name}: week {week} is not the known issue's last labelled week {ki[name]['until']}")
        for d in (s["old_issue"], s["new_issue"]):
            if d not in by_issue:
                raise DataError(f"switch {name}: no issue file for {d}")
        if s["old_issue"] not in releases or s["new_issue"] not in releases:
            raise DataError(f"switch {name}: issue {s['old_issue']} or {s['new_issue']} not in the index")
        if releases.index(s["new_issue"]) - releases.index(s["old_issue"]) != 1:
            raise DataError(f"switch {name}: issues {s['old_issue']} and {s['new_issue']} are not consecutive in the index")
        old, new = by_issue[s["old_issue"]], by_issue[s["new_issue"]]
        if old.latest_week != week or new.previous_week != week:
            raise DataError(f"switch {name}: issue weeks {old.latest_week} and {new.previous_week}, expected {week}")
        later = wide[s["old_series"]].dropna()
        later = later[later.index > week]
        if not later.empty:
            raise DataError(f"switch {name}: {s['old_series']} does not end on {week}")
        o_prev = _at(wide, old.previous_week, s["old_series"], f"switch {name}")
        o_week = _at(wide, week, s["old_series"], f"switch {name}")
        n_week = _at(wide, week, s["new_series"], f"switch {name}")
        n_late = _at(wide, new.latest_week, s["new_series"], f"switch {name}")
        if (old.latest[row], old.previous[row]) != (o_week, o_prev):
            raise DataError(f"switch {name}: {old.file} prints {row} {old.latest[row]} ({week}) and "
                            f"{old.previous[row]} ({old.previous_week}); the old definition "
                            f"{s['old_series']} is {o_week} and {o_prev}")
        if (new.previous[row], new.latest[row]) != (n_week, n_late):
            raise DataError(f"switch {name}: {new.file} prints {row} {new.previous[row]} ({week}) and "
                            f"{new.latest[row]} ({new.latest_week}); the restated "
                            f"{s['new_series']} is {n_week} and {n_late}")
        if o_week == n_week:
            raise DataError(f"switch {name}: {s['old_series']} equals {s['new_series']} on {week}, no visible switch")
        out.append(SwitchResult(name, row, week, s["old_issue"], s["new_issue"], o_prev, o_week,
                                n_week, o_week - n_week, new.latest_week, n_late))
    return out


def comparisons(issues_t4: list, wide: pd.DataFrame, compare: dict) -> list:
    """Report only: every mapped Table 4 row against its series (difference, never a stop)."""
    out = []
    for t in issues_t4:
        for row, sid in compare.items():
            pub = t.latest[row]
            val = wide.at[t.latest_week, sid] if t.latest_week in wide.index else pd.NA
            diff = None if pub is None or pd.isna(val) else int(pub - val)
            out.append((t.file, t.latest_week, row, sid, pub, None if pd.isna(val) else int(val), diff))
    return out


def _label(kid: str, when: date, note: str, series: list) -> str:
    return f"{kid} ({when.isoformat()}): {note}; affects {', '.join(series)}"


def known_issue_labels(wide: pd.DataFrame, ki: dict) -> pd.DataFrame:
    """Rows (series_id, date, known_issue), each label's match with the data checked first."""
    recs = []
    lease = ki["lease_stocks"]
    ls = wide[lease["lease_series"]].dropna()
    if ls.empty or max(ls.index) != lease["until"]:
        raise DataError(f"lease_stocks: {lease['lease_series']} no longer ends on {lease['until']}")
    txt = _label("lease_stocks", lease["until"], lease["note"], lease["series"])
    for sid in lease["series"]:
        for d in wide.index[(wide.index <= lease["until"]) & wide[sid].notna().to_numpy()]:
            recs.append((sid, d, txt))

    pt = ki["propylene_terminals"]
    old = wide[pt["old_series"]].dropna()
    if old.empty or max(old.index) != pt["until"] or min(old.index) > pt["from"]:
        raise DataError(f"propylene_terminals: {pt['old_series']} no longer ends on {pt['until']}")
    txt = _label("propylene_terminals", pt["from"], pt["note"], pt["series"])
    for sid in pt["series"]:
        m = (wide.index >= pt["from"]) & (wide.index <= pt["until"]) & wide[sid].notna().to_numpy()
        for d in wide.index[m]:
            recs.append((sid, d, txt))

    b = ki["break_2015"]
    for when, part in ((max(d for d in wide.index if d < b["date"]), b["old_part"]),
                       (b["date"], b["new_part"])):
        cols = [b["total"]] + b["common_parts"] + [part]
        row = wide.loc[when, cols]
        if row.isna().any() or abs(int(row.iloc[0]) - int(row.iloc[1:].sum())) > b["sum_tolerance"]:
            raise DataError(f"break_2015: {b['total']} on {when} no longer equals its parts with {part}")
    txt = _label("break_2015", b["date"], b["note"], b["series"])
    for sid in b["series"]:
        for d in wide.index[(wide.index < b["date"]) & wide[sid].notna().to_numpy()]:
            recs.append((sid, d, txt))

    t = ki["totals_2016"]
    row = wide.loc[t["date"], [t["total"]] + t["parts"]]
    if row.isna().any() or int(row.iloc[1:].sum()) - int(row.iloc[0]) != t["gap"]:
        raise DataError(f"totals_2016: {t['total']} on {t['date']} is no longer {t['gap']} below its parts")
    txt = _label("totals_2016", t["date"], t["note"], t["series"])
    for sid in t["series"]:
        recs.append((sid, t["date"], txt))

    df = pd.DataFrame(recs, columns=["series_id", "date", "known_issue"])
    df = (df.groupby(["series_id", "date"], sort=True)["known_issue"]
          .agg(lambda s: " | ".join(sorted(s))).reset_index())
    return df


def check_notes(text: str, quotes: list) -> list:
    flat = loader.squash(text)
    for q in quotes:
        if loader.squash(q) not in flat:
            raise DataError(f"notes PDF: quoted note not found: {q!r}")
    return list(quotes)


def run(cfg: dict | None = None, raw=None, checks=None) -> WpsrResult:
    cfg = cfg or loader.load_config()
    w = cfg["wpsr"]
    raw = raw or paths.raw_dir(w["source_dir"])
    checks = checks or paths.raw_dir(w["checks_dir"])
    files, long = loader.load_series(cfg, raw)
    series = check_series(long, w["series"])
    check_only = check_series(long, {k: x["name"] for k, x in w["check_series"].items()})
    roles = {k: x["role"] for k, x in w["check_series"].items()}
    weeks = sorted(set(long["date"]))
    gaps = check_weeks(weeks)
    wide = add_derived(to_wide(long), w["derived"])
    d = wide[w["derived"]["id"]].dropna()
    derived = SeriesInfo(w["derived"]["id"], w["derived"]["name"], min(d.index), max(d.index), len(d))
    idents = [identity_check(wide, i["name"], i["total"], i["parts"], i.get("before"))
              for i in w["identity"]]
    index = loader.read_index(checks / w["index_file"])
    first_release = min(i.release_date for i in index.issues)
    if first_release != w["first_output_date"]:
        raise DataError(f"index starts {first_release}, config first_output_date {w['first_output_date']}")
    av = availability(weeks, index.issues, f"before the issue index ({first_release.isoformat()})")
    counts, long_gaps = timing_distribution(av)
    guard = check_guard(av, files)
    t4s = loader.load_issues(cfg, checks)
    revs = revision_check(t4s, index.issues, wide, cfg)
    comps = comparisons(t4s, wide, w["table4"]["compare"])
    labels = known_issue_labels(wide, w["known_issues"])
    switches = switch_check(t4s, index.issues, wide, w["switch"], w["known_issues"])
    notes = check_notes(loader.pdf_text((raw / w["notes_file"]).read_bytes()), w["notes"]["quotes"])
    return WpsrResult(files, series, gaps, idents, revs, comps, av, counts, long_gaps, index,
                      labels, notes, derived, guard,
                      extra={"check_only": check_only, "roles": roles, "wide": wide}, switches=switches)


def format_report(r: WpsrResult) -> str:
    L = ["EIA WPSR validation (inventory I1.1)", ""]
    L.append("Files (Contents release date, latest data, series):")
    for f in r.files:
        L.append(f"  {f.path}: released {f.release_date}, latest {f.latest_data}, {f.n_series} series")
    L += ["", "Series used (EIA id: first week, last week, weeks with a value):"]
    for s in r.series + [r.derived]:
        L.append(f"  {s.series_id}: {s.first} to {s.last}, {s.n}  [{s.name}]")
    L += ["", "Series read for checks only, never used or shown:"]
    for s in r.extra.get("check_only", []):
        L.append(f"  {s.series_id}: {s.first} to {s.last}, {s.n}: {r.extra['roles'][s.series_id]}")
    L += ["", f"Week gaps longer than 7 days (never filled): {len(r.gaps)}"]
    L += [f"  {a} to {b}: {n} days" for a, b, n in r.gaps]
    L += ["", "Identities (difference = total - sum of parts, thousand barrels):"]
    for i in r.identities:
        L.append(f"  {i.name}: {i.n_weeks} weeks, {i.n_exact} exact, differences {i.diff_counts if len(i.diff_counts) <= 12 else str(len(i.diff_counts)) + ' distinct values'}")
        if i.largest:
            L.append("    largest: " + ", ".join(f"{d} {v:+d}" for d, v in i.largest))
    L += ["", "Revision check (as published in each issue's Table 4, latest week):"]
    for v in r.revisions:
        L.append(f"  {v.issue_date} (week {v.week}) {v.row} = {v.as_published:,}; "
                 f"{v.series_id} {v.series_value:,}: {v.status}")
    L += ["", "Other Table 4 rows against the series (report only):"]
    for f, wk, row, sid, pub, val, diff in r.comparisons:
        if diff:
            L.append(f"  {wk} {row}: published {pub:,}, {sid} {val:,}, difference {diff:+,}")
    n_eq = sum(1 for c in r.comparisons if c[6] == 0)
    L.append(f"  equal: {n_eq} of {len(r.comparisons)}; blank on either side: "
             f"{sum(1 for c in r.comparisons if c[6] is None)}")
    L += ["", "Definition switches, located between consecutive issues (I1.1b, A141; thousand barrels):"]
    for s in r.switches:
        L.append(f"  {s.known_issue}: week {s.week} printed {s.printed_old:,} in the {s.old_issue} issue, "
                 f"{s.printed_new:,} in the {s.new_issue} issue (restated by {s.restatement:+,}); "
                 f"{s.row}: old basis {s.old_previous:,} the week before, restated {s.new_latest:,} "
                 f"for {s.new_latest_week}")
    iss = r.index.issues
    irr = [i for i in iss if i.irregular]
    L += ["", f"Issue index: {len(iss)} issues, {iss[0].release_date} to {iss[-1].release_date}; "
              f"{len(irr)} irregular (_data) folders; {r.index.implicit_rows} rows without an opening row tag"]
    L += [f"  week {i.data_week} released {i.release_date} ({i.href})" for i in irr]
    av = r.availability
    L.append(f"  weeks with available_from: {av['available_from'].notna().sum()}; without "
             f"(before the index): {av['available_from'].isna().sum()}")
    L.append("  week end to release, days: " + ", ".join(f"+{k}: {v}" for k, v in r.timing_counts.items()))
    L += [f"  over 6 days: week {w} released {rel} (+{g})" for g, w, rel in r.long_gaps]
    L.append(f"  guard: latest week {r.guard[0]} available {r.guard[1]}, files released {r.guard[2]}")
    L += ["", "Known issues (A22 format; series x weeks labelled):"]
    for lab, n in r.labels["known_issue"].str.split(" \\| ").explode().value_counts().sort_index().items():
        L.append(f"  {lab}  [{n} rows]")
    L += ["", "Notes quoted from wpsr_notes.pdf:"] + [f"  \"{q}\"" for q in r.notes]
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
