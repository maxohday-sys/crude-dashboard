import copy
import csv
from pathlib import Path

import pytest

from crude_dashboard.core import paths
from crude_dashboard.indicators.positioning import loader, price

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "ice_cot"
RAW_COT_DIR = paths.raw_dir("ice_cot")

requires_raw = pytest.mark.skipif(
    not (RAW_COT_DIR / "COTHist2011.csv").is_file(),
    reason="data/raw/ice_cot/ not present (data/ is gitignored)",
)

# EIA price file marker, moved here from test_real_price.py (public export X3, A122)
PRICE_FILE = price.price_path(loader.load_config()["price"])

requires_price = pytest.mark.skipif(not PRICE_FILE.is_file(),
                                    reason="data/raw/price/rbrted.xls not present (data/ is gitignored)")


def read_fixture():
    """(header, futonly_row, combined_row) from the committed SYNTHETIC 2011-09-06 fixture (A155)."""
    with open(FIXTURE_DIR / "COTHist2011.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    header, data = rows[0], rows[1:]
    kind = header.index("FutOnly_or_Combined")
    fut = next(r for r in data if r[kind] == "FutOnly")
    comb = next(r for r in data if r[kind] == "Combined")
    return header, fut, comb


def write_csv(path: Path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([header, *rows])


def with_date(header, row, d, market=None, kind=None):
    """Copy of row with both date columns (and optionally market/kind) set."""
    r = list(row)
    r[header.index("As_of_Date_In_Form_YYMMDD")] = d.strftime("%y%m%d")
    r[header.index("As_of_Date_Form_MM/DD/YYYY")] = f"{d.month}/{d.day:02d}/{d.year}"
    if market is not None:
        r[header.index("Market_and_Exchange_Names")] = market
    if kind is not None:
        r[header.index("FutOnly_or_Combined")] = kind
    return r


@pytest.fixture
def cfg():
    return copy.deepcopy(loader.load_config())


@pytest.fixture
def fixture_rows():
    return read_fixture()
