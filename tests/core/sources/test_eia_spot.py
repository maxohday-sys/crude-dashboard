"""Shared EIA Brent spot loader (core): fixed layout, checked cell by cell; any deviation fails.

The layout tests build the cell grid in memory (xlrd cannot write .xls files), using
xlrd's cell types: 1 text, 2 number, 3 date. Excel serial 46315 = 2026-10-20.
"""
from datetime import date

import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.sources import eia_spot

TEXT, NUMBER, DATE, EMPTY = 1, 2, 3, 0
TITLE = "Data 1: Europe Brent Spot Price FOB (Dollars per Barrel)"
HEADER = "Europe Brent Spot Price FOB (Dollars per Barrel)"
SHEETS = ["Contents", "Data 1"]


def grid(data=None):
    rows = [
        [(TEXT, "Back to Contents"), (TEXT, TITLE)],
        [(TEXT, "Sourcekey"), (TEXT, "RBRTE")],
        [(TEXT, "Date"), (TEXT, HEADER)],
    ]
    if data is None:  # Fri 2026-10-16, Mon 10-19, Tue 10-20
        data = [[(DATE, 46311.0), (NUMBER, 101.25)],   # SYNTHETIC prices (Max, E5, 2 Dec 2026)
                [(DATE, 46314.0), (NUMBER, 117.0)],
                [(DATE, 46315.0), (NUMBER, 99.75)]]
    return rows + data


def parse(rows, sheets=SHEETS):
    return eia_spot.parse_sheet(sheets, rows, 0)


def test_layout_constants():
    assert eia_spot.SHEET == "Data 1"
    assert eia_spot.REQUIRED_SHEETS == SHEETS
    assert eia_spot.TITLE_ROW == ["Back to Contents", TITLE]
    assert eia_spot.SOURCE_KEY_ROW == ["Sourcekey", "RBRTE"]
    assert eia_spot.HEADER_ROW == ["Date", HEADER]


def test_valid_grid():
    df = parse(grid())
    assert list(df.columns) == ["date", "price"]
    assert list(df["date"]) == [date(2026, 10, 16), date(2026, 10, 19), date(2026, 10, 20)]
    assert list(df["price"]) == [101.25, 117.0, 99.75]
    assert df["price"].dtype == "float64"


@pytest.mark.parametrize("sheets", [["Data 1"], ["Contents"], ["Contents", "Data 2"]])
def test_missing_sheet_fails(sheets):
    with pytest.raises(DataError, match="sheet"):
        parse(grid(), sheets)


@pytest.mark.parametrize("row, col, cell, match", [
    (0, 0, (TEXT, "Contents"), "title"),
    (0, 1, (TEXT, "Data 1: WTI Spot Price FOB (Dollars per Barrel)"), "title"),
    (1, 1, (TEXT, "RWTC"), "source key"),
    (1, 0, (TEXT, "Source key"), "source key"),
    (2, 0, (TEXT, "Day"), "header"),
    (2, 1, (TEXT, "Europe Brent Spot Price FOB"), "header"),
])
def test_layout_text_fails(row, col, cell, match):
    rows = grid()
    rows[row][col] = cell
    with pytest.raises(DataError, match=match):
        parse(rows)


def test_extra_column_fails():
    rows = grid()
    rows[4] = rows[4] + [(NUMBER, 1.0)]
    with pytest.raises(DataError, match="columns"):
        parse(rows)


def test_too_few_rows_fails():
    with pytest.raises(DataError, match="no data rows"):
        parse(grid(data=[]))


@pytest.mark.parametrize("cell", [(TEXT, "2026-10-16"), (NUMBER, 46311.0), (EMPTY, "")])
def test_date_not_a_date_cell_fails(cell):
    rows = grid()
    rows[3][0] = cell
    with pytest.raises(DataError, match="date"):
        parse(rows)


def test_date_with_time_fails():
    rows = grid()
    rows[3][0] = (DATE, 46311.5)
    with pytest.raises(DataError, match="time"):
        parse(rows)


@pytest.mark.parametrize("cell", [(TEXT, "101.25"), (EMPTY, ""), (TEXT, "NA"),
                                  (NUMBER, 0.0), (NUMBER, -1.0), (NUMBER, float("nan"))])
def test_bad_price_fails(cell):
    rows = grid()
    rows[4][1] = cell
    with pytest.raises(DataError, match="price"):
        parse(rows)


def test_duplicate_date_fails():
    rows = grid()
    rows[4][0] = (DATE, 46311.0)
    with pytest.raises(DataError, match="ascending"):
        parse(rows)


def test_descending_dates_fail():
    rows = grid()
    rows[3], rows[4] = rows[4], rows[3]
    with pytest.raises(DataError, match="ascending"):
        parse(rows)


@pytest.mark.parametrize("serial", [46312.0, 46313.0])  # Sat 10-17, Sun 10-18
def test_weekend_fails(serial):
    rows = grid()
    rows[4][0] = (DATE, serial)
    with pytest.raises(DataError, match="weekend"):
        parse(rows)


def test_missing_file_fails_without_falling_back(tmp_path):
    archive = tmp_path / "price_archive"
    archive.mkdir()
    (archive / "rbrted_asof_2026-10-27.xls").write_bytes(b"not an xls")
    (tmp_path / "price").mkdir()
    with pytest.raises(DataError, match="not found"):
        eia_spot.load_prices(tmp_path / "price" / "rbrted.xls")


def test_unreadable_file_fails(tmp_path):
    p = tmp_path / "rbrted.xls"
    p.write_bytes(b"not an xls")
    with pytest.raises(DataError, match="cannot read"):
        eia_spot.load_prices(p)


# --- Contents sheet: release date and latest data date (fixed cells) ----------------

def contents(latest="10/27/2026", release="10/28/2026"):
    blank = [(EMPTY, "")] * 6
    rows = [list(blank) for _ in range(10)]
    rows[5] = [(EMPTY, ""), (TEXT, "Worksheet Name"), (TEXT, "Description"), (TEXT, "# Of Series"),
               (TEXT, "Frequency"), (TEXT, "Latest Data for")]
    rows[6] = [(EMPTY, ""), (TEXT, "Data 1"), (TEXT, HEADER), (NUMBER, 1.0), (TEXT, "Daily"), (TEXT, latest)]
    rows[8] = [(EMPTY, ""), (TEXT, "Release Date:"), (TEXT, release)] + [(EMPTY, "")] * 3
    return rows


def test_contents_parsed():
    info = eia_spot.parse_contents(contents())
    assert info.latest_data == date(2026, 10, 27)
    assert info.release_date == date(2026, 10, 28)


def test_contents_unpadded_dates():
    info = eia_spot.parse_contents(contents(latest="1/5/2026", release="1/7/2026"))
    assert info.latest_data == date(2026, 1, 5) and info.release_date == date(2026, 1, 7)


@pytest.mark.parametrize("row, col, cell", [
    (5, 5, (TEXT, "Latest data")), (6, 1, (TEXT, "Data 2")), (8, 1, (TEXT, "Release date")),
])
def test_contents_labels_checked(row, col, cell):
    rows = contents()
    rows[row][col] = cell
    with pytest.raises(DataError, match="Contents"):
        eia_spot.parse_contents(rows)


@pytest.mark.parametrize("latest, release", [("2026-10-27", "10/28/2026"), ("10/27/2026", ""),
                                             ("13/01/2026", "10/28/2026")])
def test_contents_bad_dates_fail(latest, release):
    with pytest.raises(DataError, match="Contents"):
        eia_spot.parse_contents(contents(latest, release))


def test_contents_too_short_fails():
    with pytest.raises(DataError, match="Contents"):
        eia_spot.parse_contents(contents()[:7])


def test_latest_data_must_equal_last_row():
    prices = eia_spot.parse_sheet(SHEETS, grid(), 0)  # last row 2026-10-20
    eia_spot.check_latest(prices, eia_spot.ReleaseInfo(date(2026, 10, 21), date(2026, 10, 20)))
    with pytest.raises(DataError, match="Latest Data for"):
        eia_spot.check_latest(prices, eia_spot.ReleaseInfo(date(2026, 10, 21), date(2026, 10, 19)))
