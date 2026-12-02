"""Loader and validation on the committed fixture and on small synthetic files."""
from datetime import date

import pytest

from crude_dashboard.indicators.positioning import loader, validation
from crude_dashboard.indicators.positioning.loader import DataError

from .conftest import FIXTURE_DIR, with_date, write_csv

FUT = "ICE Brent Crude Futures - ICE Futures Europe"
FO = "ICE Brent Crude Futures and Options - ICE Futures Europe"

# The committed fixture is SYNTHETIC (A155, X3b): ICE's real 2011 header and layout fields, invented
# position figures. The check against ICE's PDF on the real file is in test_real_data.py.
SYNTHETIC_FUTONLY_2011_09_06 = {  # SYNTHETIC
    "open_interest": 800000,
    "prod_merc_long": 296000, "prod_merc_short": 420000,
    "swap_long": 124000, "swap_short": 70000, "swap_spread": 100000,
    "m_money_long": 110000, "m_money_short": 50000, "m_money_spread": 60000,
    "other_rept_long": 10000, "other_rept_short": 20000, "other_rept_spread": 40000,
    "nonrept_long": 60000, "nonrept_short": 40000,
}
SYNTHETIC_COMBINED_2011_09_06 = {  # SYNTHETIC
    "open_interest": 900000,
    "prod_merc_long": 310000, "prod_merc_short": 430000,
    "swap_long": 110000, "swap_short": 60000, "swap_spread": 150000,
    "m_money_long": 100000, "m_money_short": 40000, "m_money_spread": 80000,
    "other_rept_long": 20000, "other_rept_short": 20000, "other_rept_spread": 70000,
    "nonrept_long": 60000, "nonrept_short": 50001,
}


def test_fixture_is_the_synthetic_row():
    """SYNTHETIC: FutOnly exact on both sides; Combined long exact, short off by 1 (as the real row, A4)."""
    res = loader.load(FIXTURE_DIR)
    for df, want in ((res.futonly, SYNTHETIC_FUTONLY_2011_09_06), (res.combined, SYNTHETIC_COMBINED_2011_09_06)):
        row = df.loc[df["as_of_date"] == date(2011, 9, 6)]
        assert len(row) == 1
        for field, value in want.items():
            assert int(row.iloc[0][field]) == value, field


def test_fixture_load_shape_and_lag():
    res = loader.load(FIXTURE_DIR)
    assert len(res.futonly) == 1 and len(res.combined) == 1
    fut = res.futonly.iloc[0]
    assert fut["as_of_date"] == date(2011, 9, 6)
    assert fut["available_from"] == date(2011, 9, 12)
    assert fut["source_file"] == "COTHist2011.csv"
    assert res.warnings == []


def test_fixture_validates():
    rep = validation.validate(FIXTURE_DIR)
    assert rep.futonly_year_counts == {2011: 1}
    assert rep.combined_identity_dist["long"] == {0: 1}
    assert rep.combined_identity_dist["short"] == {1: 1}
    assert rep.warnings == []
    text = validation.format_report(rep)
    assert "COTHist2011.csv" in text


def test_extra_lag_from_config(cfg):
    cfg["lag"]["extra_lag_days"] = 7
    res = loader.load(FIXTURE_DIR, cfg)
    assert res.futonly.iloc[0]["available_from"] == date(2011, 9, 19)


def test_market_counts_reported():
    res = loader.load(FIXTURE_DIR)
    assert res.files[0].market_counts == {(FUT, "FutOnly"): 1, (FUT, "Combined"): 1}


# synthetic directories ----------------------------------------------------

def build_dir(tmp_path, fixture_rows, files):
    """files: {year: [(date, kind, market), ...]}; COTHist2011.csv always written first."""
    header, fut, comb = fixture_rows
    files = {2011: [], **files}
    for year, specs in files.items():
        rows = []
        for d, kind, market in specs:
            base = fut if kind == "FutOnly" else comb
            rows.append(with_date(header, base, d, market=market, kind=kind))
        write_csv(tmp_path / f"COTHist{year}.csv", header, rows)
    return tmp_path


def weekly(start, n):
    return [date.fromordinal(start.toordinal() + 7 * i) for i in range(n)]


def test_combined_splice(tmp_path, fixture_rows):
    ds = weekly(date(2013, 2, 26), 4)  # 02-26, 03-05 | 03-12, 03-19
    specs = [(d, "FutOnly", FUT) for d in ds]
    specs += [(d, "Combined", FUT if d <= date(2013, 3, 5) else FO) for d in ds]
    build_dir(tmp_path, fixture_rows, {2013: specs})
    res = loader.load(tmp_path)
    assert list(res.combined["as_of_date"]) == ds
    assert list(res.combined["market"]) == [FUT, FUT, FO, FO]
    assert res.warnings == []


def test_combined_outside_segment_warns_not_fails(tmp_path, fixture_rows):
    d = date(2013, 3, 12)
    specs = [(d, "FutOnly", FUT), (d, "Combined", FUT), (d, "Combined", FO)]
    build_dir(tmp_path, fixture_rows, {2013: specs})
    res = loader.load(tmp_path)
    assert len(res.futonly) == 1
    assert list(res.combined["market"]) == [FO]
    assert any("outside" in w for w in res.warnings)


def test_duplicate_futonly_date_fails(tmp_path, fixture_rows):
    d = date(2012, 1, 3)
    build_dir(tmp_path, fixture_rows, {2012: [(d, "FutOnly", FUT), (d, "FutOnly", FUT)]})
    with pytest.raises(DataError, match="duplicate"):
        validation.validate(tmp_path)


def test_futonly_gap_fails(tmp_path, fixture_rows):
    specs = [(date(2012, 1, 3), "FutOnly", FUT), (date(2012, 1, 17), "FutOnly", FUT)]
    build_dir(tmp_path, fixture_rows, {2012: specs})
    with pytest.raises(DataError, match="missing"):
        validation.validate(tmp_path)


def test_combined_gap_warns(tmp_path, fixture_rows):
    ds = weekly(date(2012, 1, 3), 3)
    specs = [(d, "FutOnly", FUT) for d in ds] + [(ds[0], "Combined", FUT), (ds[2], "Combined", FUT)]
    build_dir(tmp_path, fixture_rows, {2012: specs})
    rep = validation.validate(tmp_path)
    assert any("Combined" in w and "missing" in w for w in rep.warnings)


def test_date_columns_disagree_fails(tmp_path, fixture_rows):
    header, fut, _ = fixture_rows
    r = with_date(header, fut, date(2011, 9, 6))
    r[header.index("As_of_Date_Form_MM/DD/YYYY")] = "06/09/2011"  # day-first: wrong
    write_csv(tmp_path / "COTHist2011.csv", header, [r])
    with pytest.raises(DataError, match="disagree"):
        loader.load(tmp_path)


def test_file_year_mismatch_fails(tmp_path, fixture_rows):
    build_dir(tmp_path, fixture_rows, {2012: [(date(2011, 9, 6), "FutOnly", FUT)]})
    with pytest.raises(DataError, match="year"):
        loader.load(tmp_path)


def test_futonly_blank_value_fails(tmp_path, fixture_rows):
    header, fut, _ = fixture_rows
    r = list(fut)
    r[header.index("M_Money_Positions_Long_All")] = " "
    write_csv(tmp_path / "COTHist2011.csv", header, [r])
    with pytest.raises(DataError, match="m_money_long"):
        loader.load(tmp_path)


def test_combined_blank_value_warns_and_drops_row(tmp_path, fixture_rows):
    header, fut, comb = fixture_rows
    r = list(comb)
    r[header.index("Open_Interest_All")] = ""
    write_csv(tmp_path / "COTHist2011.csv", header, [fut, r])
    res = loader.load(tmp_path)
    assert len(res.futonly) == 1 and len(res.combined) == 0
    assert any("open_interest" in w for w in res.warnings)


def test_futonly_identity_off_by_one_fails(tmp_path, fixture_rows):
    header, fut, comb = fixture_rows
    r = list(fut)
    i = header.index("NonRept_Positions_Long_All")
    r[i] = str(int(r[i]) + 1)
    write_csv(tmp_path / "COTHist2011.csv", header, [r, comb])
    with pytest.raises(DataError, match="identity"):
        validation.validate(tmp_path)


@pytest.mark.parametrize("target,warns", [(3, False), (-3, False), (4, True), (-4, True)])
def test_combined_identity_tolerance(tmp_path, fixture_rows, target, warns):
    header, fut, comb = fixture_rows
    r = list(comb)
    i = header.index("NonRept_Positions_Short_All")
    r[i] = str(int(r[i]) + target - 1)  # fixture short-side deviation is +1
    write_csv(tmp_path / "COTHist2011.csv", header, [fut, r])
    rep = validation.validate(tmp_path)
    assert rep.combined_identity_dist["short"] == {target: 1}
    assert any("identity" in w for w in rep.warnings) is warns


def test_2021_rename_and_trailing_column(tmp_path, fixture_rows):
    header, fut, comb = fixture_rows
    write_csv(tmp_path / "COTHist2011.csv", header, [fut, comb])
    h21 = [h.replace("Swap__", "Swap_") for h in header] + [""]
    rows = [with_date(header, fut, date(2021, 1, 5)) + ["Y"]]
    write_csv(tmp_path / "COTHist2021.csv", h21, rows)
    res = loader.load(tmp_path)
    f21 = next(f for f in res.files if f.name == "COTHist2021.csv")
    assert f21.trailing_unnamed is True
    assert f21.renamed == {"swap_short": "Swap_Positions_Short_All",
                           "swap_spread": "Swap_Positions_Spread_All"}
    assert int(res.futonly.iloc[-1]["swap_short"]) == int(fut[header.index("Swap__Positions_Short_All")])


def test_layout_checked_before_any_rows(tmp_path, fixture_rows):
    header, fut, _ = fixture_rows
    write_csv(tmp_path / "COTHist2011.csv", header, [fut])
    write_csv(tmp_path / "COTHist2012.csv", header[:-1], [])
    with pytest.raises(DataError, match="COTHist2012"):
        loader.load(tmp_path)


def test_missing_reference_file_fails(tmp_path, fixture_rows):
    header, fut, _ = fixture_rows
    write_csv(tmp_path / "COTHist2012.csv", header, [])
    with pytest.raises(DataError, match="COTHist2011"):
        loader.load(tmp_path)


def test_mm_net_change_correlation_informational(tmp_path, fixture_rows):
    header, fut, comb = fixture_rows
    ds = weekly(date(2012, 1, 3), 4)
    rows = []
    bumped = [header.index(c) for c in
              ("M_Money_Positions_Long_All", "NonRept_Positions_Short_All", "Open_Interest_All")]
    for k, d in enumerate(ds):
        for base, kind in ((fut, "FutOnly"), (comb, "Combined")):
            r = with_date(header, base, d, kind=kind)
            for i in bumped:  # +x on one long, one short and OI keeps both identities
                r[i] = str(int(r[i]) + 10 * k * k)
            rows.append(r)
    build_dir(tmp_path, fixture_rows, {})
    write_csv(tmp_path / "COTHist2012.csv", header, rows)
    rep = validation.validate(tmp_path)
    assert rep.mm_net_change_corr["n"] == 3
    assert rep.mm_net_change_corr["corr"] == pytest.approx(1.0)
