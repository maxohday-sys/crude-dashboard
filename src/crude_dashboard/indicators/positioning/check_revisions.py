"""Weekly refresh: compare an archived COT file with a new download and report revisions.

Run: PYTHONPATH=src python -m crude_dashboard.indicators.positioning.check_revisions OLD_FILE NEW_FILE
Both files are read with the loader's layout, column and row rules (loader.load_file),
so renamed columns (A2, A13) and the MM/DD/YYYY padding (A29) are not revisions.
Brent FutOnly and Combined rows are compared on every mapped position field, for
weeks present in both files. Weeks only in the new file are added, not compared.
A week in the old file but not in the new one is reported as missing. Read-only.
Exit code: 0 no revisions, 1 a value changed or an old week is missing, 2 a file
could not be read.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.positioning import loader
from crude_dashboard.indicators.positioning.loader import POSITION_FIELDS

SERIES = (("FutOnly", "futonly"), ("Combined", "combined"))


@dataclass(frozen=True)
class Change:
    series: str
    week: date
    field: str
    column: str  # column name in the new file
    old: int
    new: int


@dataclass
class Result:
    old_file: str
    new_file: str
    compared: dict = field(default_factory=dict)  # series -> weeks in both files
    added: dict = field(default_factory=dict)  # series -> weeks only in the new file
    missing: dict = field(default_factory=dict)  # series -> weeks only in the old file
    changes: list = field(default_factory=list)
    warnings: list = field(default_factory=list)  # loader warnings (excluded Combined rows)

    @property
    def ok(self) -> bool:
        return not self.changes and not any(self.missing.values())


def _by_week(df, what):
    if df["as_of_date"].duplicated().any():
        raise DataError(f"{what}: more than one row for an as-of date")
    return {r["as_of_date"]: r for _, r in df.iterrows()}


def compare(old_file: Path, new_file: Path, cfg: dict | None = None, ref_dir: Path | None = None) -> Result:
    cfg = cfg or loader.load_config()
    old = loader.load_file(old_file, cfg, ref_dir)
    new = loader.load_file(new_file, cfg, ref_dir)
    columns = new.files[0].matched
    res = Result(Path(old_file).name, Path(new_file).name, warnings=old.warnings + new.warnings)
    for label, attr in SERIES:
        a = _by_week(getattr(old, attr), f"{res.old_file} {label}")
        b = _by_week(getattr(new, attr), f"{res.new_file} {label}")
        both = sorted(set(a) & set(b))
        res.compared[label] = len(both)
        res.added[label] = sorted(set(b) - set(a))
        res.missing[label] = sorted(set(a) - set(b))
        for d in both:
            for f in POSITION_FIELDS:
                if a[d][f] != b[d][f]:
                    res.changes.append(Change(label, d, f, columns[f], int(a[d][f]), int(b[d][f])))
    return res


def _dates(ds):
    return ", ".join(str(d) for d in ds) if ds else "none"


def format_result(res: Result) -> str:
    lines = [f"Revision check: {res.old_file} (old) vs {res.new_file} (new)",
             "Brent FutOnly and Combined, every mapped position field, weeks in both files"]
    for label, _ in SERIES:
        lines += [f"{label}:",
                  f"  weeks compared: {res.compared[label]}",
                  f"  weeks added: {len(res.added[label])} ({_dates(res.added[label])})",
                  f"  old weeks missing: {len(res.missing[label])} ({_dates(res.missing[label])})"]
    lines.append(f"changed values: {len(res.changes)}")
    for c in res.changes:
        lines.append(f"  {c.series}  {c.week}  {c.field} ({c.column})  old {c.old}  new {c.new}")
    for w in res.warnings:
        lines.append(f"loader warning: {w}")
    if res.ok:
        lines.append("RESULT: NO REVISIONS (no changed values, no missing old weeks)")
    else:
        what = [x for x, bad in (("REVISIONS FOUND", res.changes), ("OLD WEEKS MISSING", any(res.missing.values())))
                if bad]
        lines.append("RESULT: " + " and ".join(what))
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("old_file", type=Path)
    parser.add_argument("new_file", type=Path)
    parser.add_argument("--ref-dir", type=Path, default=None,
                        help="folder holding the reference header file (default data/raw/ice_cot/)")
    args = parser.parse_args(argv)
    try:
        res = compare(args.old_file, args.new_file, ref_dir=args.ref_dir)
    except (DataError, OSError) as e:
        print(f"CHECK FAILED: {e}", file=sys.stderr)
        return 2
    print(format_result(res))
    return 0 if res.ok else 1


if __name__ == "__main__":
    sys.exit(main())
