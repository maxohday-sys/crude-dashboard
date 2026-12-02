"""Refresh check: compare a new Bloomberg pull with the previous archived pull.

Run: PYTHONPATH=src python -m crude_dashboard.indicators.futures.compare_pulls OLD_FILE NEW_FILE
OLD_FILE is the previous pull's copy in data/raw/bloomberg_archive/, NEW_FILE the new
pull in data/raw/bloomberg/ (spec pull procedure step 6). Both are read with the
futures loader's layout and value rules (loader.read_workbook), so "#N/A N/A" is blank
and any layout problem stops the check. Read-only: no file is written.

Compared, for every contract in both ticker tables:
- the expiry (last_tradeable_dt); a change is an error;
- PX_LAST, PX_VOLUME and OPEN_INT on every (ticker, date) row present in both pulls.
  A value that changed or became blank is a revision (error). A blank that became a
  value is listed but is not an error (for example late open interest filling in;
  decided by Max, 2026-11-17).
Rows only in the new pull are added (no error). Rows of the old pull missing from the
new one, including every row of a contract missing from the new table, are an error.
Rows dropped by the build on closures are compared too: this checks the raw pull.
Exit code: 0 no revisions, 1 a value or expiry changed or an old row is missing,
2 a file could not be read (layout problem, missing or corrupt file) or the old
pull's date is after the new pull's.
"""
from __future__ import annotations

import argparse
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import loader
from crude_dashboard.indicators.futures.loader import FIELDS

_ATTR = {"PX_LAST": "px", "PX_VOLUME": "vol", "OPEN_INT": "oi"}


@dataclass(frozen=True)
class Change:
    ticker: str
    date: date
    field: str
    old: float | int | None
    new: float | int | None


@dataclass
class Result:
    old_file: str
    new_file: str
    contracts_compared: int = 0
    rows_compared: int = 0
    contracts_added: list = field(default_factory=list)    # tickers only in the new table
    contracts_missing: list = field(default_factory=list)  # tickers only in the old table
    added: list = field(default_factory=list)              # (ticker, date) only in the new pull
    missing: list = field(default_factory=list)            # (ticker, date) only in the old pull
    changes: list = field(default_factory=list)            # revisions: old value changed or blanked
    filled: list = field(default_factory=list)             # old blank, new value (not an error)
    expiry_changes: list = field(default_factory=list)     # (ticker, old, new)

    @property
    def ok(self) -> bool:
        return not (self.changes or self.missing or self.expiry_changes or self.contracts_missing)


def _label(path) -> str:
    """Parent folder and file name: the archive copy and the current pull share a name."""
    path = Path(path)
    return f"{path.parent.name}/{path.name}"


def compare(old_file: Path, new_file: Path, cfg: dict | None = None) -> Result:
    cfg = cfg or loader.load_config()
    old = loader.read_workbook(old_file, cfg)
    new = loader.read_workbook(new_file, cfg)
    if old.as_of > new.as_of:
        raise DataError(f"old pull {old.as_of} is after the new pull {new.as_of}: arguments swapped?")
    res = Result(_label(old_file), _label(new_file))
    old_exp = {c.ticker: c.expiry_bbg for c in old.contracts}
    new_exp = {c.ticker: c.expiry_bbg for c in new.contracts}
    both = [t for t in old_exp if t in new_exp]
    res.contracts_compared = len(both)
    res.contracts_added = [t for t in new_exp if t not in old_exp]
    res.contracts_missing = [t for t in old_exp if t not in new_exp]
    for t in res.contracts_missing:
        res.missing += [(t, r.date) for r in old.blocks[t]]
    for t in res.contracts_added:
        res.added += [(t, r.date) for r in new.blocks[t]]
    for t in both:
        if old_exp[t] != new_exp[t]:
            res.expiry_changes.append((t, old_exp[t], new_exp[t]))
        a = {r.date: r for r in old.blocks[t]}
        b = {r.date: r for r in new.blocks[t]}
        res.added += [(t, d) for d in sorted(set(b) - set(a))]
        res.missing += [(t, d) for d in sorted(set(a) - set(b))]
        for d in sorted(set(a) & set(b)):
            res.rows_compared += 1
            for f in FIELDS:
                x, y = getattr(a[d], _ATTR[f]), getattr(b[d], _ATTR[f])
                if x == y:
                    continue
                (res.filled if x is None else res.changes).append(Change(t, d, f, x, y))
    return res


def _v(x) -> str:
    return "blank" if x is None else str(x)


def format_result(res: Result) -> str:
    lines = [f"Pull comparison: {res.old_file} (old) vs {res.new_file} (new)",
             "PX_LAST, PX_VOLUME, OPEN_INT on rows in both pulls; expiries of contracts in both tables",
             f"contracts compared: {res.contracts_compared}",
             f"contracts added: {len(res.contracts_added)} ({', '.join(res.contracts_added) or 'none'})",
             f"contracts missing: {len(res.contracts_missing)} ({', '.join(res.contracts_missing) or 'none'})",
             f"rows compared: {res.rows_compared}",
             f"rows added: {len(res.added)}"]
    if res.added:
        ds = sorted(d for _, d in res.added)
        lines.append(f"  dates {ds[0]} to {ds[-1]}")
    lines.append(f"old rows missing: {len(res.missing)}")
    lines += [f"  {t}  {d}" for t, d in res.missing]
    lines.append(f"expiry changes: {len(res.expiry_changes)}")
    lines += [f"  {t}  last_tradeable_dt  old {o}  new {n}" for t, o, n in res.expiry_changes]
    lines.append(f"changed values: {len(res.changes)}")
    lines += [f"  {c.ticker}  {c.date}  {c.field}  old {_v(c.old)}  new {_v(c.new)}" for c in res.changes]
    lines.append(f"blanks filled (not an error): {len(res.filled)}")
    lines += [f"  {c.ticker}  {c.date}  {c.field}  old blank  new {c.new}" for c in res.filled]
    if res.ok:
        lines.append("RESULT: NO REVISIONS (no changed values or expiries, no missing old rows)")
    else:
        what = [x for x, bad in (("REVISIONS FOUND", res.changes or res.expiry_changes),
                                 ("OLD ROWS MISSING", res.missing),
                                 ("CONTRACTS MISSING", res.contracts_missing)) if bad]
        lines.append("RESULT: " + " and ".join(what))
    return "\n".join(lines)


def main(argv=None, cfg: dict | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("old_file", type=Path)
    parser.add_argument("new_file", type=Path)
    args = parser.parse_args(argv)
    try:
        res = compare(args.old_file, args.new_file, cfg)
    except (DataError, OSError, zipfile.BadZipFile) as e:
        print(f"CHECK FAILED: {e}", file=sys.stderr)
        return 2
    print(format_result(res))
    return 0 if res.ok else 1


if __name__ == "__main__":
    sys.exit(main())
