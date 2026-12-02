"""Unit tests for the inventory STEO reader (I1.2), on SYNTHETIC grids in EIA's layout.

Every workbook here is made up: cell values, labels and styles copy the layout Claude read from
the STEO monthly data tables (A142), never EIA's numbers.
"""
import copy
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import loader, steo

CFG = loader.load_config()
assert CFG["steo"]["months_per_table"] == 72      # the real files' layout
CFG["steo"]["months_per_table"] = 24             # SYNTHETIC grids hold two years
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ITALIC_NOTE = ("Notes: The approximate break between historical and forecast values is shown with "
               "historical data printed in bold; estimates and forecasts in italics.")
SHADE_NOTE = ("The approximate break between historical and forecast values is shown with "
              "historical data with no shading; estimates and forecasts are shaded gray.")


def C(v=None, italic=False, fill="none"):
    return steo.Cell(v, italic, fill)


def months(y0, n_years=2):
    return [f"{y0 + k // 12}-{k % 12 + 1:02d}" for k in range(12 * n_years)]


def table(title, section, rows, y0, n_hist, marker, note, n_years=2, subheader=None):
    """SYNTHETIC table: rows = [(code, label, [values])]; the first n_hist months historical."""
    n = 12 * n_years
    g = [[C("Table of Contents"), C(title)], [C(None), C("STEO - synthetic")],
         [C("Forecast date:"), C(None)] + [C(y0 + k // 12) if k % 12 == 0 else C(None) for k in range(n)],
         [C("Thursday"), C(None)] + [C(MON[k % 12]) for k in range(n)],
         [C(None), C("Supply (million barrels per day)")], [C("X1"), C("not inventory")] + [C(1.0)] * n,
         [C(None), C(section)]]
    if subheader:
        g.append([C(None), C(subheader)])
    for code, label, vals in rows:
        cells = []
        for k, v in enumerate(vals):
            proj = k >= n_hist
            if marker == "italic":
                cells.append(C(v, italic=proj))
            else:
                cells.append(C(v, fill="gray" if proj else "white"))
        g.append([C(code), C(label)] + cells)
    g += [[C(None), C(None)], [C(None), C("(a) a footnote.")], [C(None), C(note)]]
    return g


def dates(forecast_month, y0, last_hist=None, completion=None):
    rows = [[C("Forecast Month -"), C(None), C(None), C(forecast_month)]]
    if completion:
        rows.append([C("Modeling and analysis completion - "), C(None), C(None), C(completion)])
    rows.append([C("Table Beginning Year--- "), C(None), C(None), C(y0)])
    if last_hist:
        rows.append([C("Last Historical Month--- "), C(None), C(None), C(last_hist)])
    return rows


def vals(base, n=24):
    return [base + k for k in range(n)]


def grids(marker="italic", n_hist=12, y0=2025, forecast="January 2026", last_hist=None,
          note3=None, note4=None, extra4=(), completion=None):
    """SYNTHETIC release: Table 3a (US, OECD) and Table 4a (required US rows)."""
    n3 = note3 or (ITALIC_NOTE if marker == "italic" else SHADE_NOTE)
    n4 = note4 or (ITALIC_NOTE if marker == "italic" else SHADE_NOTE)
    t3 = table("Table 3a.  World", "End-of-period Inventories (million barrels)",
               [("pasc_us", "U.S. Commercial Inventory", vals(1000)),
                ("pasc_oecd_t3", "OECD Commercial Inventory", vals(2600))], y0, n_hist, marker, n3)
    rows4 = [("COSXPUS", "Crude Oil (excluding SPR)", vals(400)),
             ("MGTSPUS", "Total Motor Gasoline", vals(200)),
             ("DFPSPUS", "Distillate Fuel Oil", vals(100)),
             ("PASXPUS", "Total Commercial Inventory", vals(1000)),
             ("COSQPUS", "Crude Oil in SPR", vals(600))] + list(extra4)
    t4 = table("Table 4a.  U.S.", "End-of-period Inventories (million barrels)", rows4, y0, n_hist,
               marker, n4, subheader="Commercial Inventory")
    return {"Dates": dates(forecast, y0, last_hist, completion), "3atab": t3, "4atab": t4}


def parse(g, rm="2026-01", rd=date(2026, 1, 13), cfg=CFG):
    return steo.parse_release(f"steo_{rm}.xlsx", rm, g, cfg, rd)


# ---- happy paths

def test_italic_release_boundary_and_vintages():
    r = parse(grids())
    assert r.boundary == "2026-01" and r.last_historical is None
    assert r.markers == {"3atab": "italic", "4atab": "italic"} and r.known_issues == []
    v = r.vintages
    assert len(v) == 7 * 24 and set(v["period_type"]) == {"historical", "projected"}
    assert list(v.columns) == ["release_month", "release_date", "series_id", "table", "label",
                               "month", "value", "period_type"]
    cr = v[v["series_id"] == "COSXPUS"].set_index("month")
    assert cr.loc["2025-12", "value"] == 411.0 and cr.loc["2025-12", "period_type"] == "historical"
    assert cr.loc["2026-01", "period_type"] == "projected"
    assert r.labels["pasc_oecd_t3"] == "OECD Commercial Inventory"


def test_shading_release_with_dates_boundary():
    r = parse(grids(marker="shading", last_hist=202512, completion=date(2026, 1, 8)))
    assert r.boundary == "2026-01" and r.last_historical == "2025-12"
    assert r.markers == {"3atab": "shading", "4atab": "shading"}


def test_values_kept_as_published_and_no_data_dash_blank():
    g = grids()
    g["4atab"][-4][2 + 3] = C(139.42600000000002)       # binary float as stored, not rounded
    g["4atab"][-4][2 + 4] = C("-")                       # "- = no data available": blank, never filled
    v = parse(g).vintages
    d = v[v["series_id"] == "COSQPUS"].set_index("month")["value"]
    assert d["2025-04"] == 139.42600000000002 and pd.isna(d["2025-05"])
    assert d["2025-06"] == 605.0


# ---- the note's marker must be what the rows show (A142)

def test_note_marker_not_shown_stops():
    g = grids(marker="shading", last_hist=202512, note4=ITALIC_NOTE)
    with pytest.raises(DataError, match="does not show"):
        parse(g)


def test_note_exception_used_only_where_max_ruled():
    g = grids(marker="shading", last_hist=202512, note3=ITALIC_NOTE)
    with pytest.raises(DataError, match="does not show"):
        parse(g)                                          # 2026-01 is not in the ruling
    g = grids(marker="shading", last_hist=202610, note3=ITALIC_NOTE, y0=2026, n_hist=10,
              forecast="November 2026")
    r = parse(g, rm="2026-11", rd=date(2026, 11, 10))
    assert r.markers["3atab"] == "shading" and r.boundary == "2026-11"
    assert [k for k, _ in r.known_issues] == ["steo_note_3a"]


def test_note_exception_needs_agreeing_dates_boundary():
    base = dict(marker="shading", note3=ITALIC_NOTE, y0=2026, n_hist=10, forecast="November 2026")
    with pytest.raises(DataError, match="Last Historical Month"):
        parse(grids(**base), rm="2026-11", rd=date(2026, 11, 10))
    with pytest.raises(DataError, match="Last Historical Month"):
        parse(grids(last_hist=202609, **base), rm="2026-11", rd=date(2026, 11, 10))


@pytest.mark.parametrize("bad", [None, "two"])
def test_missing_or_double_note_stops(bad):
    g = grids()
    if bad is None:
        g["4atab"] = g["4atab"][:-1]
    else:
        g["4atab"].append([C(None), C(ITALIC_NOTE)])
    with pytest.raises(DataError, match="note"):
        parse(g)


def test_unknown_note_text_stops():
    with pytest.raises(DataError, match="note"):
        parse(grids(note4="The approximate break ... is shown with red ink."))
    with pytest.raises(DataError, match="not a known marker"):
        parse(grids(note4=CFG["steo"]["note_key"] + "historical data in red; forecasts in blue."))


# ---- boundary

def test_unclean_switch_stops():
    g = grids()
    g["4atab"][-4][2 + 3] = C(603.0, italic=True)         # one italic month inside history
    with pytest.raises(DataError, match="not one clean switch"):
        parse(g)


def test_rows_disagree_on_boundary_stops():
    g = grids()
    row = g["3atab"][-4]
    g["3atab"][-4] = row[:2] + [C(c.value, italic=(k >= 11)) for k, c in enumerate(row[2:])]
    with pytest.raises(DataError, match="boundary"):
        parse(g)


def test_all_historical_or_all_projected_row_stops():
    g = grids()
    row = g["4atab"][-4]
    g["4atab"][-4] = row[:2] + [C(c.value) for c in row[2:]]   # one row with no italic month
    with pytest.raises(DataError, match="no projected month"):
        parse(g)
    with pytest.raises(DataError, match="no historical month"):
        parse(grids(n_hist=0))


def test_dates_last_historical_must_agree():
    with pytest.raises(DataError, match="Last Historical Month"):
        parse(grids(last_hist=202511))


def test_unknown_fill_stops():
    g = grids(marker="shading", last_hist=202512)
    g["4atab"][-6][2 + 2] = C(602.0, fill="other")
    with pytest.raises(DataError, match="fill"):
        parse(g)


# ---- rows, labels, months, values

def test_unknown_code_wrong_label_missing_required_stop():
    with pytest.raises(DataError, match="not configured"):
        parse(grids(extra4=[("NEWCODE", "New row", vals(1))]))
    g = grids()
    g["4atab"][-4][1] = C("Crude oil in the SPR")
    with pytest.raises(DataError, match="label"):
        parse(g)
    g = grids()
    del g["4atab"][-6]
    with pytest.raises(DataError, match="required"):
        parse(g)
    g = grids(extra4=[("pasc_us", "U.S. Commercial Inventory", vals(1))])
    with pytest.raises(DataError, match="table"):
        parse(g)                                         # a 3atab code found in 4atab


def test_duplicate_code_stops():
    with pytest.raises(DataError, match="twice"):
        parse(grids(extra4=[("COSXPUS", "Crude Oil (excluding SPR)", vals(1))]))


@pytest.mark.parametrize("mutate, match", [
    (lambda g: g["4atab"][3].__setitem__(5, C("Mai")), "month"),
    (lambda g: g["4atab"][2].__setitem__(5, C(2025)), "unexpected year"),   # a year on a non-January column
    (lambda g: g["4atab"][2].__setitem__(14, C(2027)), "year"),
    (lambda g: g["4atab"][2].__setitem__(2, C(2024)), "year"),
    (lambda g: g["Dates"][1].__setitem__(3, C(2024)), "year"),
    (lambda g: g["4atab"][0].__setitem__(1, C("Table 5a. Gas")), "title"),
    (lambda g: g["Dates"][0].__setitem__(3, C("February 2026")), "release month"),
])
def test_layout_changes_stop(mutate, match):
    g = grids()
    mutate(g)
    with pytest.raises(DataError, match=match):
        parse(g)


@pytest.mark.parametrize("bad", ["n/a", -1.0, True])
def test_bad_values_stop(bad):
    g = grids()
    g["4atab"][-6][2 + 1] = C(bad)
    with pytest.raises(DataError, match="value"):
        parse(g)


def test_release_date_checks():
    with pytest.raises(DataError, match="release date"):
        parse(grids(), rd=date(2026, 2, 1))              # outside its release month
    with pytest.raises(DataError, match="release date"):
        parse(grids(completion=date(2026, 1, 14)), rd=date(2026, 1, 13))  # before modelling ended
    with pytest.raises(DataError, match="release date"):
        parse(grids(), rd=None)                          # neither in the file nor in the CSV


def test_release_dates_csv():
    got = steo.read_release_dates("release_month,release_date\n2010-01,2010-01-12\n2026-11,2026-11-10\n")
    assert got == {"2010-01": date(2010, 1, 12), "2026-11": date(2026, 11, 10)}
    for bad in ["month,date\n2010-01,2010-01-12\n", "release_month,release_date\n2010-01,12 Jan 2010\n",
                "release_month,release_date\n2010-01,2010-01-12\n2010-01,2010-01-13\n"]:
        with pytest.raises(DataError):
            steo.read_release_dates(bad)


def test_file_name_pattern():
    assert steo.parse_name("steo_2026-11.xlsx", CFG) == "2026-11"
    assert steo.parse_name("steo_2010-01.xls", CFG) == "2010-01"
    for bad in ["steo_2026-11.csv", "nov26_base.xlsx", "steo_2026-13.xlsx"]:
        with pytest.raises(DataError):
            steo.parse_name(bad, CFG)


# ---- first-published values and revisions (spec, "Point-in-time and first-published values")

def _vint(rows):
    return pd.DataFrame(rows, columns=["release_month", "release_date", "series_id", "table", "label",
                                       "month", "value", "period_type"])


V = _vint([
    ("2025-11", date(2025, 11, 12), "S", "4atab", "s", "2025-09", 10.0, "historical"),
    ("2025-11", date(2025, 11, 12), "S", "4atab", "s", "2025-10", 11.0, "historical"),
    ("2025-11", date(2025, 11, 12), "S", "4atab", "s", "2025-11", 12.0, "projected"),
    ("2025-12", date(2025, 12, 9), "S", "4atab", "s", "2025-10", 11.5, "historical"),
    ("2025-12", date(2025, 12, 9), "S", "4atab", "s", "2025-11", 12.5, "historical"),
    ("2026-11", date(2026, 11, 10), "S", "4atab", "s", "2025-10", 11.25, "historical"),
])


def test_first_published_is_earliest_historical_release():
    fp = steo.first_published(V).set_index("month")
    assert fp.loc["2025-10", ["release_month", "value"]].tolist() == ["2025-11", 11.0]
    assert fp.loc["2025-11", ["release_month", "value"]].tolist() == ["2025-12", 12.5]  # projected in 2025-11
    assert list(fp.index) == ["2025-09", "2025-10", "2025-11"]


def test_first_published_no_look_ahead_truncate_and_recompute():
    full = steo.first_published(V)
    for as_of in [date(2025, 11, 11), date(2025, 11, 12), date(2025, 12, 8), date(2025, 12, 9)]:
        cut = steo.first_published(V[V["release_date"] <= as_of])
        assert steo.first_published(V, as_of=as_of).equals(cut)
        assert (cut["release_date"] <= as_of).all()
    assert steo.first_published(V, as_of=date(2025, 11, 11)).empty
    assert steo.first_published(V, as_of=date(2025, 12, 8))["month"].tolist() == ["2025-09", "2025-10"]
    assert len(full) == 3


def test_revisions_between_historical_vintages():
    rv = steo.revisions(V)
    assert rv[["month", "release_from", "release_to", "value_from", "value_to"]].values.tolist() == [
        ["2025-10", "2025-11", "2025-12", 11.0, 11.5], ["2025-10", "2025-12", "2026-11", 11.5, 11.25]]
    assert rv["revision"].tolist() == [0.5, -0.25]


# ---- identities (report only)

def test_identities_report_largest_difference():
    v = _vint([("r", date(2026, 1, 1), "A", "3atab", "a", "2025-01", 10.0, "historical"),
               ("r", date(2026, 1, 1), "B", "3atab", "b", "2025-01", 4.0, "historical"),
               ("r", date(2026, 1, 1), "C", "3atab", "c", "2025-01", 6.0000001, "historical"),
               ("r", date(2026, 1, 1), "A", "3atab", "a", "2025-02", 10.0, "historical")])
    (res,) = steo.identities(v, [{"name": "A = B + C", "total": "A", "parts": ["B", "C"]}])
    assert res["n_months"] == 1 and abs(res["max_abs_diff"] - 1e-7) < 1e-12


# ---- reading the workbook styles (xlsx through openpyxl)

def test_read_xlsx_grid_styles(tmp_path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.styles.colors import Color
    wb = Workbook()
    ws = wb.active
    ws.title = "4atab"
    ws["A1"], ws["B1"], ws["C1"], ws["D1"], ws["E1"] = "COSXPUS", "x", 1.5, 2.5, 3.5
    ws["D1"].font = Font(italic=True)
    ws["C1"].fill = PatternFill("solid", fgColor=Color(indexed=9))
    ws["D1"].fill = PatternFill("solid", fgColor=Color(theme=0, tint=-0.0499893185216834))
    ws["E1"].fill = PatternFill("solid", fgColor=Color(rgb="FFFF0000"))
    p = tmp_path / "steo_2026-11.xlsx"
    wb.save(p)
    g = steo.read_grids(p, ["4atab"], CFG)["4atab"]
    assert [(c.value, c.italic, c.fill) for c in g[0][2:5]] == [
        (1.5, False, "white"), (2.5, True, "gray"), (3.5, False, "other")]
    assert g[0][0].fill == "none"


def test_read_xlsx_formula_cell_flagged_and_stops_in_an_inventory_row(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "4atab"
    ws["A1"], ws["C1"], ws["D1"] = "COSXPUS", "=1+1", 2.0
    p = tmp_path / "steo_2026-11.xlsx"
    wb.save(p)
    g = steo.read_grids(p, ["4atab"], CFG)["4atab"]
    assert (g[0][2].formula, g[0][3].formula) == (True, False)
    g = grids()
    c = g["4atab"][-4][2 + 1]
    g["4atab"][-4][2 + 1] = steo.Cell(c.value, c.italic, c.fill, True)
    with pytest.raises(DataError, match="formula"):
        parse(g)


# ---- reviewer round 1 (A142): every stop rule has a test that fails when the check is removed

def _trim_months(g, table, n):
    for r in range(2, len(g[table])):
        g[table][r] = g[table][r][:2 + n]


def test_section_heading_count_and_end_rows():
    g = grids()
    g["4atab"].insert(7, [C(None), C("End-of-period Inventories (million barrels)")])
    with pytest.raises(DataError, match="2 inventory section headings"):
        parse(g)
    g = grids()
    g["3atab"][6] = [C(None), C("Inventories, somewhere else")]
    with pytest.raises(DataError, match="0 inventory section headings"):
        parse(g)
    g = grids()
    g["4atab"].insert(10, [C(None), C("A new label-only row")])   # inside the section
    with pytest.raises(DataError, match="label-only row"):
        parse(g)


def test_whole_years_and_month_count():
    g = grids()
    _trim_months(g, "4atab", 18)
    with pytest.raises(DataError, match="not whole years"):
        parse(g)
    g = grids()
    _trim_months(g, "4atab", 12)
    with pytest.raises(DataError, match="expected 24"):
        parse(g, cfg=_cfg(months_per_table=24))


def test_value_cells_short_of_months_stop():
    g = grids()
    g["4atab"][-4] = g["4atab"][-4][:2 + 20]
    with pytest.raises(DataError, match="value cells"):
        parse(g)


def _cfg(**steo_keys):
    c = copy.deepcopy(CFG)
    c["steo"].update(steo_keys)
    return c


def test_months_per_table_checked():
    g = grids()                                      # 24 months against the configured 72
    with pytest.raises(DataError, match="expected 72"):
        parse(g, cfg=_cfg(months_per_table=72))
    assert parse(grids(), cfg=_cfg(months_per_table=24)).boundary == "2026-01"


@pytest.mark.parametrize("mutate, match", [
    (lambda d: d.append([C("Forecast Month -"), C(None), C(None), C("January 2026")]), "twice"),
    (lambda d: d.pop(0), "no 'Forecast Month -' row"),
    (lambda d: d[0].__setitem__(3, C("Jan 2026")), "not 'Month YYYY'"),
    (lambda d: d.append([C("Last Historical Month--- "), C(None), C(None), C(202513)]), "not YYYYMM"),
    (lambda d: d[1].__setitem__(3, C(2025.5)), "whole number"),
])
def test_dates_sheet_problems_stop(mutate, match):
    g = grids()
    mutate(g["Dates"])
    with pytest.raises(DataError, match=match):
        parse(g)


@pytest.mark.parametrize("bad", ["release_month,release_date\n2010-1,2010-01-12\n",
                                 "release_month,release_date\n2010-01,2010-01-12,x\n"])
def test_release_dates_row_format_stops(bad):
    with pytest.raises(DataError, match="is not YYYY-MM,YYYY-MM-DD"):
        steo.read_release_dates(bad)


def test_missing_sheet_stops(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.title = "Dates"
    p = tmp_path / "steo_2026-11.xlsx"
    wb.save(p)
    with pytest.raises(DataError, match="no sheet '4atab'"):
        steo.read_grids(p, ["Dates", "4atab"], CFG)


def test_run_folder_checks(tmp_path):
    with pytest.raises(DataError, match="no STEO files"):
        steo.run(raw=tmp_path)
    (tmp_path / "steo_2026-11.xls").write_bytes(b"x")
    (tmp_path / "steo_2026-11.xlsx").write_bytes(b"x")
    with pytest.raises(DataError, match="two STEO files for release 2026-11"):
        steo.run(raw=tmp_path)
    (tmp_path / "steo_2026-11.xls").unlink()
    (tmp_path / "nov26_base.xlsx").write_bytes(b"x")
    with pytest.raises(DataError, match="not a STEO file"):
        steo.run(raw=tmp_path)


def test_note_exception_conditions_each_needed():
    base = dict(marker="shading", last_hist=202610, note3=ITALIC_NOTE, y0=2026, n_hist=10,
                forecast="November 2026")
    c = copy.deepcopy(CFG)
    c["steo"]["note_exception"][0]["note_marker"] = "shading"   # ruling names another marker
    with pytest.raises(DataError, match="does not show"):
        parse(grids(**base), rm="2026-11", rd=date(2026, 11, 10), cfg=c)
    g = grids(**base)
    for r in range(len(g["3atab"])):                             # no gray left in Table 3a
        g["3atab"][r] = [steo.Cell(x.value, x.italic, "white" if x.fill == "gray" else x.fill)
                         for x in g["3atab"][r]]
    with pytest.raises(DataError, match="does not show"):
        parse(g, rm="2026-11", rd=date(2026, 11, 10))


def test_unneeded_note_exception_reported():
    g = grids(y0=2026, n_hist=10, forecast="November 2026")         # italics shown in 3a
    r = parse(g, rm="2026-11", rd=date(2026, 11, 10))
    assert r.known_issues == [] and r.unused_exceptions == ["3atab"]


def test_other_inventory_rows_by_label_or_section():
    g = [[C("Table of Contents"), C("Table 4e. Propane")],
         [C(None), C("Prices (cents per gallon)")], [C("PRP1"), C("PADD 1")],
         [C(None), C("End-of-period Inventories (million barrels)")],
         [C("PRPSPP1"), C("PADD 1")], [C(None), C(None)], [C("PRPSPUS"), C("U.S. Total")],
         [C(None), C("Consumption")], [C("PRTC"), C("Total")], [C("X9"), C("Total inventories")]]
    assert steo.inventory_rows_of(g, CFG) == [
        ("PRPSPP1", "PADD 1", "End-of-period Inventories (million barrels)"),
        ("PRPSPUS", "U.S. Total", "End-of-period Inventories (million barrels)"),
        ("X9", "Total inventories", "Consumption")]
