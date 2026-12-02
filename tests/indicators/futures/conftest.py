"""Helpers for futures tests.

Everything built here is SYNTHETIC test data (made-up prices on real calendar dates),
never market data. The synthetic config uses three contracts, COF12 to COH12, with a
1-month window so each block is about 20 rows.
"""
import copy
import csv
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
import pytest

from crude_dashboard.core import paths
from crude_dashboard.indicators.futures import loader

RAW_BBG_DIR = paths.raw_dir("bloomberg")
REAL_PULL = RAW_BBG_DIR / "bloomberg_futures_asof_2026-11-27.xlsx"  # the current pull (re-pinned 1 Dec 2026; C2 pinned 2026-11-19)
OLD_PULL = RAW_BBG_DIR.parent / "bloomberg_archive" / "bloomberg_futures_asof_2026-10-28.xlsx"  # A123 answer 3

def old_pull_layout(root: Path) -> Path:
    """Copy the archived 28 Oct 2026 pull into the raw layout the loader needs, under root:
    root/bloomberg/<pull> with contract_tickers.csv beside it, and the identical archive copy
    in root/bloomberg_archive/. data/raw/ is only read. Returns the copied pull's path. Used
    by test_real_a100.py to pin A100 (PLAN L2, A138). It copies today's
    data/raw/bloomberg/contract_tickers.csv, which the loader requires to equal the archive
    pull's own contract_tickers sheet; it does today (both from 28 Oct 2026), and a later CSV
    that differs makes the A100 tests error with the loader's mismatch message."""
    pull = root / "bloomberg" / OLD_PULL.name
    for d in (pull.parent, root / "bloomberg_archive"):
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(OLD_PULL, d / OLD_PULL.name)
    shutil.copyfile(RAW_BBG_DIR / "contract_tickers.csv", pull.parent / "contract_tickers.csv")
    return pull


requires_pull = pytest.mark.skipif(
    not REAL_PULL.is_file(), reason=f"{REAL_PULL.name} not in data/raw/bloomberg/ (data/ is gitignored)")

NA = "#N/A N/A"

# Synthetic calendars: one exchange closure, a few London bank holidays.
SYN_CLOSURES = [date(2011, 12, 26), date(2012, 1, 2)]
SYN_BANK_HOLIDAYS = [date(2011, 12, 26), date(2011, 12, 27), date(2012, 1, 2)]
SYN_EXPIRY = {"COF12": date(2011, 12, 15), "COG12": date(2012, 1, 16), "COH12": date(2012, 2, 14)}
SYN_AS_OF = date(2012, 2, 14)


def syn_cfg(**over) -> dict:
    cfg = copy.deepcopy(loader.load_config())
    cfg.update(first_ticker="COF12", last_ticker="COH12", history_months=1,
               full_curve_start=date(2011, 11, 15), full_curve_months=1, known_issues=[])
    cfg["ice_calendar"] = {"coverage_start": date(2011, 1, 3), "coverage_end": date(2012, 12, 31),
                           "closed_no_rows": [], "closed_no_price": [date(2011, 12, 26)],
                           "closed_carried": [date(2012, 1, 2)], "confirmed_ice": [],
                           "provisional": []}
    cfg["london_holidays"] = {"coverage_start": date(2011, 1, 1), "coverage_end": date(2012, 12, 31),
                              "dates": list(SYN_BANK_HOLIDAYS)}
    cfg.update(over)
    return cfg


def weekdays(a: date, b: date):
    d = a
    while d <= b:
        if d.weekday() < 5:
            yield d
        d += timedelta(1)


def syn_blocks(as_of: date = SYN_AS_OF) -> dict:
    """ticker -> list of [date, px, vol, oi]; closure rows as Bloomberg delivered them:
    26 Dec 2011 with no price, 2 Jan 2012 with the previous price carried and no volume."""
    starts = {"COF12": date(2011, 11, 15), "COG12": date(2011, 12, 16), "COH12": date(2012, 1, 14)}
    blocks = {}
    for k, (t, e) in enumerate(SYN_EXPIRY.items()):
        rows, prev = [], None
        for i, d in enumerate(weekdays(starts[t], min(e, as_of))):
            if d == date(2011, 12, 26):
                rows.append([d, NA, NA, prev[3]])
            elif d == date(2012, 1, 2):
                rows.append([d, prev[1], NA, prev[3]])
            else:
                prev = [d, round(100 + 10 * k + 0.25 * i, 2), 1000 + i, 5000 + i]
                rows.append(list(prev))
        blocks[t] = rows
    return blocks


def write_pull(root: Path, blocks: dict | None = None, as_of: date = SYN_AS_OF,
               expiry: dict | None = None, edit=None, archive: bool = True) -> Path:
    """Write a synthetic pull to root/bloomberg/ (+ identical root/bloomberg_archive/ copy)."""
    blocks = syn_blocks(as_of) if blocks is None else blocks
    expiry = expiry or SYN_EXPIRY
    wb = openpyxl.Workbook()
    ct = wb.active
    ct.title = "contract_tickers"
    ct.append(["ticker", "delivery_month", "last_tradeable_dt", None, "pull_end_date",
               datetime(as_of.year, as_of.month, as_of.day)])
    months = {"F": 1, "G": 2, "H": 3}
    for t, e in expiry.items():
        ct.append([t, f"20{t[3:]}-{months[t[2]]:02d}", e.strftime("%d/%m/%Y")])
    pl = wb.create_sheet("Pull")
    for b, t in enumerate(expiry):
        c = 4 * b + 1
        for j, h in enumerate(["Date", "PX_LAST", "PX_VOLUME", "OPEN_INT"]):
            pl.cell(1, c + j, t)
            pl.cell(2, c + j, h)
        for i, row in enumerate(blocks.get(t, [])):
            for j, v in enumerate(row):
                if j == 0 and isinstance(v, date) and not isinstance(v, datetime):
                    v = datetime(v.year, v.month, v.day)
                pl.cell(3 + i, c + j, v)
    if edit:
        edit(wb)
    raw = root / "bloomberg"
    raw.mkdir(parents=True, exist_ok=True)
    path = raw / f"bloomberg_futures_asof_{as_of.isoformat()}.xlsx"
    wb.save(path)
    with open(raw / "contract_tickers.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ticker", "delivery_month"])
        for t in expiry:
            w.writerow([t, f"20{t[3:]}-{months[t[2]]:02d}"])
    if archive:
        (root / "bloomberg_archive").mkdir(exist_ok=True)
        shutil.copyfile(path, root / "bloomberg_archive" / path.name)
    return path
