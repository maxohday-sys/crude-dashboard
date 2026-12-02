"""Unit tests for the inventory WPSR readers, on SYNTHETIC data (conftest.py)."""
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import loader

from .conftest import (D, E, N, T, T4_ROWS, contents_rows, data_rows, fridays, index_block,
                       index_page, index_pair, table4_text, tiny_pdf, xl)

IDS = ["AAA", "BBB"]
NAMES = ["Weekly A  (Thousand Barrels)", "Weekly B  (Thousand Barrels)"]
WEEKS = fridays(date(2026, 10, 23), 4)


def test_config_loads():
    cfg = loader.load_config()
    assert cfg["wpsr"]["frequency"] == "weekly" and cfg["wpsr"]["stale_days"] == 9   # Max, I1.5 (A146)
    assert cfg["wpsr"]["table4"]["rows"] == T4_ROWS


# ---- Contents

def test_contents_reads_title_dates_count():
    assert loader.parse_contents(contents_rows()) == ("Test Stocks", date(2026, 11, 18),
                                                     date(2026, 11, 13), 2)


@pytest.mark.parametrize("cell, value", [((8, 1), (T, "Released:")), ((6, 4), (T, "Monthly")),
                                         ((8, 2), (T, "2026-11-18")), ((6, 3), (N, 2.5))])
def test_contents_layout_change_stops(cell, value):
    rows = contents_rows()
    rows[cell[0]][cell[1]] = value
    with pytest.raises(DataError):
        loader.parse_contents(rows)


# ---- Data 1

def _rows(values=None, weeks=WEEKS):
    values = values or [[100, 10], [101, None], [102, 12], [103, 13]]
    return data_rows("Test Stocks", IDS, NAMES, weeks, values)


def test_data_sheet_long_int64_blanks_skipped():
    df = loader.parse_data_sheet(_rows(), 0, "Test Stocks")
    assert str(df["value"].dtype) == "Int64"
    assert len(df) == 7  # one blank skipped, never filled
    b = df[df["series_id"] == "BBB"]
    assert b["date"].tolist() == [WEEKS[0], WEEKS[2], WEEKS[3]]
    assert b["value"].tolist() == [10, 12, 13]
    assert set(df["name"]) == set(NAMES)


@pytest.mark.parametrize("bad", [-1, 100.5])
def test_data_sheet_negative_or_fractional_stops(bad):
    with pytest.raises(DataError, match="non-negative whole"):
        loader.parse_data_sheet(_rows([[100, 10], [bad, 1], [1, 1], [1, 1]]), 0, "Test Stocks")


def test_data_sheet_text_value_stops():
    rows = _rows()
    rows[4][1] = (T, "W")
    with pytest.raises(DataError):
        loader.parse_data_sheet(rows, 0, "Test Stocks")


def test_data_sheet_dates_must_ascend():
    with pytest.raises(DataError, match="ascending"):
        loader.parse_data_sheet(_rows(weeks=[WEEKS[0], WEEKS[2], WEEKS[1], WEEKS[3]]), 0, "Test Stocks")


def test_data_sheet_duplicate_ids_and_title_checked():
    rows = _rows()
    rows[1][2] = (T, "AAA")
    with pytest.raises(DataError, match="duplicate"):
        loader.parse_data_sheet(rows, 0, "Test Stocks")
    with pytest.raises(DataError, match="title"):
        loader.parse_data_sheet(_rows(), 0, "Other Title")


def test_data_sheet_time_part_stops():
    rows = _rows()
    rows[3][0] = (D, xl(WEEKS[0]) + 0.5)
    with pytest.raises(DataError, match="whole Excel date"):
        loader.parse_data_sheet(rows, 0, "Test Stocks")


def _file(name, values):
    return loader.DnavFile(name, "t", date(2026, 11, 18), WEEKS[-1], 1, pd.DataFrame(
        {"series_id": ["AAA"] * len(values), "name": [NAMES[0]] * len(values),
         "date": pd.Series(WEEKS[:len(values)], dtype="object"),
         "value": pd.array(values, dtype="Int64")}))


def test_merge_dedupes_equal_and_stops_on_conflict():
    m = loader.merge_series([_file("a", [1, 2, 3]), _file("b", [1, 2, 3])])
    assert m["value"].tolist() == [1, 2, 3]
    with pytest.raises(DataError, match="different values"):
        loader.merge_series([_file("a", [1, 2]), _file("b", [1, 5])])
    with pytest.raises(DataError, match="which weeks"):  # a week blank in one file only
        loader.merge_series([_file("a", [1, 2]), _file("b", [1, 2, 3])])


# ---- issue index

def _page(**kw):
    b1 = index_block([2026, None], [
        ("January", [index_pair(date(2026, 1, 7), "2"), index_pair(None)]),
        ("", [index_pair(date(2026, 1, 14), "9"), index_pair(None)]),
    ])
    b2 = index_block([2022, 2023], [
        ("June", [index_pair(date(2022, 6, 2), "5/27"), index_pair(date(2023, 6, 1), "5/26")]),
        ("", [index_pair(date(2022, 6, 29), "17", data_folder=date(2022, 6, 17)),
              index_pair(date(2023, 6, 7), "2")]),
        ("", [index_pair(date(2022, 6, 29), "24"), index_pair(None)]),
    ], **kw)
    b3 = index_block([2012], [("January", [index_pair(date(2012, 1, 5), "12/30", ext="html")])])
    return index_page(b1, b2, b3)


def test_index_issues_weeks_and_irregular_folder():
    r = loader.parse_index(_page())
    got = {(i.release_date, i.data_week, i.irregular) for i in r.issues}
    assert got == {(date(2026, 1, 7), date(2026, 1, 2), False), (date(2026, 1, 14), date(2026, 1, 9), False),
                   (date(2022, 6, 2), date(2022, 5, 27), False), (date(2023, 6, 1), date(2023, 5, 26), False),
                   (date(2022, 6, 29), date(2022, 6, 17), True), (date(2023, 6, 7), date(2023, 6, 2), False),
                   (date(2022, 6, 29), date(2022, 6, 24), False),
                   (date(2012, 1, 5), date(2011, 12, 30), False)}  # M/D across the year end
    assert r.implicit_rows == 0
    assert [i.release_date for i in r.issues] == sorted(i.release_date for i in r.issues)


def test_index_row_without_opening_tag_is_read_and_counted():
    r = loader.parse_index(_page(drop_tr_on_row=1))
    assert r.implicit_rows == 1
    assert any(i.data_week == date(2022, 6, 17) for i in r.issues)
    assert len(r.issues) == 8


@pytest.mark.parametrize("bad_pair", [
    index_pair(date(2026, 1, 7), "2", data_folder=date(2026, 1, 3)),   # _data folder not the week
    index_pair(date(2026, 1, 7), "8"),                                  # week after release
    index_pair(date(2026, 1, 7), "2/30"),                               # not a date
])
def test_index_inconsistent_issue_stops(bad_pair):
    page = index_page(index_block([2026], [("January", [bad_pair])]))
    with pytest.raises(DataError):
        loader.parse_index(page)


def test_index_folder_not_release_date_stops():
    pair = index_pair(date(2026, 1, 7), "2").replace(">7</a>", ">8</a>")
    with pytest.raises(DataError, match="folder date"):
        loader.parse_index(index_page(index_block([2026], [("January", [pair])])))


def test_index_unknown_label_and_link_stop():
    with pytest.raises(DataError, match="not a month"):
        loader.parse_index(index_page(index_block([2026], [("Janvier", [index_pair(date(2026, 1, 7), "2")])])))
    pair = index_pair(date(2026, 1, 7), "2").replace("/weekly/archive/", "/weekly/other/")
    with pytest.raises(DataError, match="archive pattern"):
        loader.parse_index(index_page(index_block([2026], [("January", [pair])])))
    with pytest.raises(DataError, match="no issues"):
        loader.parse_index("<html><table class='contable'></table></html>")


# ---- Table 4

def test_table4_scaled_exactly_and_dash_is_blank():
    t = loader.parse_table4(table4_text(date(2026, 11, 13), {"SPR": 276361, "Crude Oil": 1025640},
                                        dash_rows=["Fuel Ethanol"]),
                            T4_ROWS, 1000, "–", "f.csv", date(2026, 11, 18))
    assert (t.latest_week, t.previous_week) == (date(2026, 11, 13), date(2026, 11, 6))
    assert t.latest["SPR"] == 276361 and t.latest["Crude Oil"] == 1025640
    assert t.latest["Fuel Ethanol"] is None
    assert t.latest["Other Oils"] == 1000 + T4_ROWS.index("Other Oils")  # trailing space stripped


def test_table4_previous_week_column_read_with_the_same_rules():
    # I1.1b (A141): the previous-week column is read too, scaled exactly
    t = loader.parse_table4(table4_text(date(2016, 10, 7), {"Commercial (Excluding SPR)": 473958},
                                        prev_values={"Commercial (Excluding SPR)": 469108}),
                            T4_ROWS, 1000, "–", "f.csv", date(2016, 10, 13))
    assert t.previous["Commercial (Excluding SPR)"] == 469108
    assert t.previous["SPR"] == 1000 and set(t.previous) == set(T4_ROWS)
    bad = table4_text(date(2016, 10, 7)).replace('"Cushing","1.004","1.000"', '"Cushing","1.004","1.0000"')
    with pytest.raises(DataError, match="previous"):
        loader.parse_table4(bad, T4_ROWS, 1000, "–", "f.csv", date(2016, 10, 13))
    dash = table4_text(date(2016, 10, 7)).replace('"Cushing","1.004","1.000"', '"Cushing","1.004","–"')
    assert loader.parse_table4(dash, T4_ROWS, 1000, "–", "f.csv", date(2016, 10, 13)).previous["Cushing"] is None


@pytest.mark.parametrize("mutate", [
    lambda s: s.replace('"Difference"', '"Diff"'),
    lambda s: s.replace('"SPR"', '"Strategic"'),
    lambda s: s.replace('"1.009"', '"1.0090"', 1),
    lambda s: s.replace('"11/6/26"', '"10/30/26"'),
])
def test_table4_layout_changes_stop(mutate):
    text = mutate(table4_text(date(2026, 11, 13)))
    with pytest.raises(DataError):
        loader.parse_table4(text, T4_ROWS, 1000, "–", "f.csv", date(2026, 11, 18))


def test_read_table4_cp1252_and_file_name(tmp_path):
    cfg = loader.load_config()
    p = tmp_path / "wpsr_issue_2012-01-05_table4.csv"
    p.write_bytes(table4_text(date(2011, 12, 30), dash_rows=["Alaska In-Transit"]).encode("cp1252"))
    assert b"\x96" in p.read_bytes()
    t = loader.read_table4(p, cfg)
    assert t.issue_date == date(2012, 1, 5) and t.latest["Alaska In-Transit"] is None
    q = tmp_path / "issue_2012-01-05.csv"
    q.write_bytes(p.read_bytes())
    with pytest.raises(DataError, match="not named"):
        loader.read_table4(q, cfg)


# ---- notes PDF

def test_pdf_text_one_and_two_byte_fonts():
    text = loader.pdf_text(tiny_pdf("Lease tanks.", "Data 5.5"))
    assert text == "Lease tanks.Data 5.5"


def test_pdf_text_unmapped_code_and_non_pdf_stop():
    with pytest.raises(DataError, match="no Unicode mapping"):
        loader.pdf_text(tiny_pdf("ab", "c", missing_code=True))
    with pytest.raises(DataError, match="not a PDF"):
        loader.pdf_text(b"hello")


def test_squash_ignores_whitespace_and_fullwidth_digits():
    assert loader.squash("5.5 barrels\n per ton") == loader.squash("５.５barrels per ton")
