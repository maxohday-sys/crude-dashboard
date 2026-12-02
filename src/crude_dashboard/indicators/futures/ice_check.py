"""P2.1 external check: rank-based M1 and M2 against ICE's daily market report PDFs.

Run: PYTHONPATH=src python -m crude_dashboard.indicators.futures.ice_check
Validates the current Bloomberg pull, builds the rank series in memory (nothing is
written), reads every ICE "Futures Daily Market Report for ICE Brent Futures" PDF in
data/raw/ice/ (read-only) and compares settlement prices. The gate (A71): M1 and M2 equal
ICE's settlement on at least `min_dates` dates, with no mismatch. Exit code: 0 pass,
1 a mismatch or too few dates, 2 a file or the pull could not be read.

PDF reading uses the standard library only (zlib). The layout is checked, not guessed:
- the report title and exactly one report date (dd-Mon-yyyy), equal to the date in the
  file name (B_YYYY_MM_DD...);
- contract rows start with commodity "B" and a month such as "Dec26", and have 15 cells
  (open, high, low, close present) or 11 (no trades: those four blank);
- the settlement price is the ninth cell from the end, and must lie between the CLOSE#
  and CHANGE column headers of its page, as text with two decimals.
Anything else stops the check.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import contracts, curve, loader, validation

TITLE = "Futures Daily Market Report for ICE Brent Futures"
FILE_GLOB = "B_*.pdf"
_ITEM = re.compile(rb"/(F\d+)\s+[\d.]+\s+Tf\s+1 0 0 1 (-?[\d.]+) (-?[\d.]+) Tm\s*\((.*?)\)Tj", re.S)
_DATE = re.compile(r"^\d{2}-[A-Z][a-z]{2}-\d{4}$")
_FILE_DATE = re.compile(r"^B_(\d{4})_(\d{2})_(\d{2})")
_MONTH = re.compile(r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(\d{2})$")
_PRICE = re.compile(r"^\d+\.\d{2}$")
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
CELLS_TRADED, CELLS_UNTRADED, SETTLE_FROM_END = 15, 11, 9


@dataclass(frozen=True)
class IcePdf:
    path: Path
    sha256: str
    date: date
    settle: dict  # ticker -> settlement price


def _streams(data: bytes) -> list:
    out = []
    for m in re.finditer(rb"stream\r?\n", data):
        end = data.find(b"endstream", m.end())
        try:
            out.append(zlib.decompress(data[m.end():end]))
        except zlib.error:
            continue  # not a text stream
    return out


def _ticker(month: str) -> str:
    m = _MONTH.match(month)
    return contracts.ticker(2000 + int(m[2]), _MONTHS.index(m[1]) + 1)


def read_pdf(path: Path) -> IcePdf:
    path = Path(path)
    data = path.read_bytes()
    pages = [[(f.decode(), float(x), float(y), t.decode("latin-1")) for f, x, y, t in _ITEM.findall(s)]
             for s in _streams(data)]
    labels = [t for p in pages for f, x, y, t in p if f == "F1"]
    if TITLE not in labels:
        raise DataError(f"{path.name}: title {TITLE!r} not found")
    days = {t for t in labels if _DATE.match(t)}
    if len(days) != 1:
        raise DataError(f"{path.name}: expected one report date, found {sorted(days)}")
    day = datetime.strptime(days.pop(), "%d-%b-%Y").date()
    fm = _FILE_DATE.match(path.name)
    if not fm or date(int(fm[1]), int(fm[2]), int(fm[3])) != day:
        raise DataError(f"{path.name}: file name date does not match the report date {day}")
    settle = {}
    for p in pages:
        rows = {}
        for f, x, y, t in p:
            if f == "F2":
                rows.setdefault(y, []).append((x, t))
        rows = [sorted(r) for _, r in sorted(rows.items(), reverse=True)]
        rows = [r for r in rows if r[0][1] == "B"]
        if not rows:
            continue
        heads = {}
        for f, x, y, t in p:
            if f == "F1" and t in ("CLOSE#", "CHANGE"):
                heads[t] = min(x, heads.get(t, x))
        if set(heads) != {"CLOSE#", "CHANGE"}:
            raise DataError(f"{path.name}: page with contract rows has no CLOSE#/CHANGE headers")
        for r in rows:
            month = r[1][1] if len(r) > 1 else ""
            if not _MONTH.match(month):
                raise DataError(f"{path.name}: contract row with month {month!r}")
            if len(r) not in (CELLS_TRADED, CELLS_UNTRADED):
                raise DataError(f"{path.name}: {month} row has {len(r)} cells, expected "
                                f"{CELLS_TRADED} or {CELLS_UNTRADED}")
            x, text = r[-SETTLE_FROM_END]
            if not heads["CLOSE#"] < x < heads["CHANGE"]:
                raise DataError(f"{path.name}: {month} settle cell at x={x} is outside the settle column "
                                f"({heads['CLOSE#']} to {heads['CHANGE']})")
            if not _PRICE.match(text):
                raise DataError(f"{path.name}: {month} settle {text!r} is not a price with two decimals")
            t = _ticker(month)
            if t in settle:
                raise DataError(f"{path.name}: {month} listed twice")
            settle[t] = float(text)
    if not settle:
        raise DataError(f"{path.name}: no contract rows found")
    return IcePdf(path, hashlib.sha256(data).hexdigest(), day, settle)


@dataclass(frozen=True)
class Check:
    date: date
    rank: int
    ticker: str
    ours: float
    ice: float | None
    match: bool


@dataclass
class Result:
    files: list = field(default_factory=list)          # IcePdf, by date
    checks: list = field(default_factory=list)
    dates_matched: list = field(default_factory=list)  # every check that day matches
    dates_not_in_series: list = field(default_factory=list)
    min_dates: int = 3

    @property
    def ok(self) -> bool:
        return (all(c.match for c in self.checks) and not self.dates_not_in_series
                and len(self.dates_matched) >= self.min_dates)


def compare(ranks: pd.DataFrame, pdf_dir: Path, ranks_checked=(1, 2), min_dates: int = 3,
            file_glob: str = FILE_GLOB) -> Result:
    files = sorted(Path(pdf_dir).glob(file_glob))
    if not files:
        raise DataError(f"no ICE report PDFs ({file_glob}) in {pdf_dir}")
    pdfs = sorted((read_pdf(f) for f in files), key=lambda p: p.date)
    seen = [p.date for p in pdfs]
    if len(seen) != len(set(seen)):
        raise DataError(f"two ICE reports for the same date in {pdf_dir}")
    res = Result(files=pdfs, min_dates=min_dates)
    for p in pdfs:
        day = ranks[(ranks["date"] == p.date) & ranks["rank"].isin(ranks_checked)].sort_values("rank")
        if day.empty:
            res.dates_not_in_series.append(p.date)
            continue
        checks = [Check(p.date, int(k), t, float(px), p.settle.get(t), p.settle.get(t) == px)
                  for k, t, px in zip(day["rank"], day["ticker"], day["px_last"])]
        res.checks += checks
        if all(c.match for c in checks):
            res.dates_matched.append(p.date)
    return res


def format_result(res: Result) -> str:
    L = ["ICE daily report PDFs vs rank-based series (A69; gate A71)",
         "file                          SHA-256 (first 12)  report date"]
    L += [f"{p.path.name:30s}{p.sha256[:12]}        {p.date}" for p in res.files]
    L += ["", "date        rank  ticker  ours     ICE      match"]
    L += [f"{c.date}  M{c.rank:<3d} {c.ticker}   {c.ours:<8.2f} "
          f"{'missing' if c.ice is None else f'{c.ice:.2f}':8s} {'yes' if c.match else 'NO'}" for c in res.checks]
    L += ["", f"dates with every rank matching: {len(res.dates_matched)} (need {res.min_dates})",
          f"report dates not in the series: {', '.join(map(str, res.dates_not_in_series)) or 'none'}",
          "RESULT: " + ("PASS" if res.ok else "FAIL")]
    return "\n".join(L)


def main(argv=None, cfg: dict | None = None, ranks: pd.DataFrame | None = None,
         pdf_dir: Path | None = None, min_dates: int | None = None) -> int:
    """cfg, ranks, pdf_dir and min_dates default to the config, the current pull's rank
    series and data/raw/ice/ (tests pass SYNTHETIC ones)."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ranks", type=int, default=2, help="check M1..M<ranks> (default 2, the gate)")
    args = ap.parse_args(argv)
    try:
        cfg = cfg or loader.load_config()
        ic = cfg["ice_pdf"]
        if ranks is None:
            res = validation.validate(loader.find_current_pull(paths.raw_dir(cfg["source_dir"]), cfg), cfg)
            ranks = curve.from_validation(res, cfg)
        out = compare(ranks, pdf_dir or paths.raw_dir(ic["dir"]), tuple(range(1, args.ranks + 1)),
                      ic["min_dates"] if min_dates is None else min_dates, ic["file_glob"])
    except (DataError, OSError) as e:
        print(f"CHECK FAILED: {e}", file=sys.stderr)
        return 2
    print(format_result(out))
    return 0 if out.ok else 1


if __name__ == "__main__":
    sys.exit(main())
