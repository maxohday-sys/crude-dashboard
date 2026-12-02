import pytest

from crude_dashboard.indicators.positioning import loader
from crude_dashboard.indicators.positioning.loader import DataError

from .conftest import write_csv


def renamed_2021(header):
    return [h.replace("Swap__", "Swap_") for h in header]


def test_identical_header_ok(fixture_rows):
    header, _, _ = fixture_rows
    info = loader.check_layout(header, header)
    assert info.trailing_unnamed is False
    assert info.name_diffs == []


def test_one_trailing_unnamed_column_allowed(fixture_rows):
    header, _, _ = fixture_rows
    info = loader.check_layout(header + [""], header)
    assert info.trailing_unnamed is True


def test_two_extra_columns_fail(fixture_rows):
    header, _, _ = fixture_rows
    with pytest.raises(DataError):
        loader.check_layout(header + ["", ""], header)


def test_named_extra_column_fails(fixture_rows):
    header, _, _ = fixture_rows
    with pytest.raises(DataError):
        loader.check_layout(header + ["Something"], header)


def test_missing_column_fails(fixture_rows):
    header, _, _ = fixture_rows
    with pytest.raises(DataError):
        loader.check_layout(header[:-1], header)


def test_name_diffs_reported_not_failed(fixture_rows):
    header, _, _ = fixture_rows
    info = loader.check_layout(renamed_2021(header), header)
    diffs = {ref: got for _, ref, got in info.name_diffs}
    assert diffs["Swap__Positions_Short_All"] == "Swap_Positions_Short_All"
    assert diffs["Swap__Positions_Short_Old"] == "Swap_Positions_Short_Old"
    assert len(info.name_diffs) == 6


def test_resolve_reference(fixture_rows, cfg):
    header, _, _ = fixture_rows
    matched = loader.resolve_columns(header, header, cfg["columns"])
    assert matched["swap_short"] == "Swap__Positions_Short_All"
    assert matched["open_interest"] == "Open_Interest_All"


def test_resolve_renamed(fixture_rows, cfg):
    header, _, _ = fixture_rows
    matched = loader.resolve_columns(renamed_2021(header), header, cfg["columns"])
    assert matched["swap_short"] == "Swap_Positions_Short_All"
    assert matched["swap_spread"] == "Swap_Positions_Spread_All"


def test_resolve_fails_when_no_candidate(fixture_rows, cfg):
    header, _, _ = fixture_rows
    h = [("XX" if x == "M_Money_Positions_Long_All" else x) for x in header]
    with pytest.raises(DataError, match="m_money_long"):
        loader.resolve_columns(h, header, cfg["columns"])


def test_resolve_fails_when_two_candidates(fixture_rows, cfg):
    header, _, _ = fixture_rows
    h = list(header)
    h[h.index("Swap__Positions_Short_Old")] = "Swap_Positions_Short_All"
    with pytest.raises(DataError, match="swap_short"):
        loader.resolve_columns(h, header, cfg["columns"])


def test_resolve_fails_when_index_moved(fixture_rows, cfg):
    header, _, _ = fixture_rows
    h = list(header)
    i, j = h.index("M_Money_Positions_Long_All"), h.index("M_Money_Positions_Short_All")
    h[i], h[j] = h[j], h[i]
    with pytest.raises(DataError, match="index"):
        loader.resolve_columns(h, header, cfg["columns"])


def test_resolve_fails_on_duplicate_name(fixture_rows, cfg):
    header, _, _ = fixture_rows
    h = list(header)
    h[h.index("Open_Interest_Old")] = "Open_Interest_All"
    with pytest.raises(DataError, match="open_interest"):
        loader.resolve_columns(h, header, cfg["columns"])


def test_ragged_row_fails(tmp_path, fixture_rows):
    header, fut, _ = fixture_rows
    p = tmp_path / "COTHist2011.csv"
    write_csv(p, header, [fut[:-1]])
    with pytest.raises(DataError, match="fields"):
        loader.read_csv_strict(p)
