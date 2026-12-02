"""Unit tests for the inventory JODI reader (I1.3), on SYNTHETIC files in JODI's layout.

Every CSV and workbook here is made up. Codes, headers and note wording copy what Claude read
from the JODI files and documents (A144), never JODI's numbers.
"""
import copy
import hashlib
import math

import openpyxl
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import jodi, loader

REAL = loader.load_config()
HEADER = REAL["jodi"]["header"]
TONNES = ("The original data are reported in metric  tons and then converted to volume units "
          "(kbbl/d, kbbl, and kl) by applying conversion factors suggested by IEA.")
BARRELS = "The original data are reported in barrels and then converted to mass units (metric tons)."
AREAS = ["AT", "DE", "JP", "BZ"]               # AT, DE OECD Europe; JP Asia Oceania; BZ outside
MONTHS = {2025: [f"2025-{m:02d}" for m in range(1, 13)], 2026: ["2026-01", "2026-02", "2026-03"]}
PRODUCTS = {"primary": ["CRUDEOIL", "NGL"], "secondary": ["TOTPRODS", "LPG"]}
FLOWS = ["CLOSTLV", "STOCKCH"]
UNITS = ["CONVBBL", "KBBL", "KBD", "KL", "KTONS"]


def base_value(area, month, product, unit):
    """SYNTHETIC numbers: distinct per area and month."""
    k = AREAS.index(area) * 1000 + MONTHS[int(month[:4])].index(month) + (100 if month >= "2026" else 0)
    return {"CONVBBL": "7370.0000", "KBBL": f"{1000 + k}.5000", "KBD": "x",
            "KL": f"{200 + k}.0000", "KTONS": f"{100 + k}.0000"}[unit]


def write_csvs(d, over=None, drop=(), header=None, extra_rows=()):
    """SYNTHETIC yearly CSVs. over: {(kind, area, month, product, flow, unit): (value, code)}."""
    over = over or {}
    names = []
    for kind in ("primary", "secondary"):
        for year, months in MONTHS.items():
            lines = [",".join(header or HEADER)]
            for area in AREAS:
                for month in months:
                    for prod in PRODUCTS[kind]:
                        for flow in FLOWS:
                            for unit in UNITS:
                                key = (kind, area, month, prod, flow, unit)
                                if key in drop:
                                    continue
                                v, c = over.get(key, (base_value(area, month, prod, unit), "1"))
                                lines.append(",".join([area, month, prod, flow, unit, v, c]))
            lines += [r for (k, y, r) in extra_rows if (k, y) == (kind, year)]
            name = f"jodi_{kind}_{year}.csv"
            (d / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
            names.append((name, kind, year))
    return names


def write_notes(path, unit_notes=None, names=None, header=None, drop_sheet=None):
    """SYNTHETIC country notes workbook in JODI's layout."""
    unit_notes = unit_notes or {"AT": [("IEA", TONNES)], "DE": [("IEA", TONNES)], "JP": [("IEA", TONNES)],
                                "BZ": [("OLADE", BARRELS)]}
    names = names if names is not None else [("AUSTRIA", "Austria", "AT"), ("GERMANY", "Germany", "DE"),
                                            ("JAPAN", "Japan", "JP"), ("BELIZE", "Belize", "BZ")]
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for sheet in REAL["jodi"]["notes"]["note_sheets"]:
        if sheet == drop_sheet:
            continue
        ws = wb.create_sheet(sheet)
        ws.append(header or ["COUNTRY", "NOTE TYPE", "NOTE"])
        for code, notes in unit_notes.items():
            for sh, text in notes:
                if sh == sheet:
                    ws.append([code, "Reporting unit and mass/volume unit conversion factors", text])
                    ws.append([code, "Country specific notes", f"SYNTHETIC note for {code}"])
                    ws.append([code, "Outstanding data issues ", None])
    ws = wb.create_sheet("Country names")
    ws.append(["ShortName", "Name", "NewName"])
    for r in names:
        ws.append(list(r))
    wb.save(path)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def make(tmp_path, over=None, drop=(), header=None, extra_rows=(), notes_kw=None, cfg_edit=None,
         dates=None):
    """SYNTHETIC folder and a config pointing at it; returns (cfg, raw)."""
    raw = tmp_path / "jodi"
    raw.mkdir()
    names = write_csvs(raw, over, drop, header, extra_rows)
    write_notes(raw / "jodi_country_notes.xlsx", **(notes_kw or {}))
    (raw / "jodi_short_names.pdf").write_bytes(b"%PDF SYNTHETIC")
    cfg = copy.deepcopy(REAL)
    j = cfg["jodi"]
    j["first_month"] = "2025-01"
    j["coverage_since"] = ["2025-01", "2025-07"]
    j["coverage_last_months"] = 6
    j["file"] = [{"name": n, "kind": k, "year": y, "original": f"SYNTHETIC/{n}",
                  "downloaded": (dates or {}).get(n, "2026-11-22"), "sha256": sha(raw / n)}
                 for n, k, y in names]
    j["document"] = [{"name": n, "original": "SYNTHETIC", "downloaded": "2026-11-22", "sha256": sha(raw / n)}
                     for n in ("jodi_country_notes.xlsx", "jodi_short_names.pdf")]
    j["region"] = [
        {"name": "OECD Europe", "members": [{"iea": "Austria", "notes": "Austria", "code": "AT"},
                                            {"iea": "Germany", "notes": "Germany", "code": "DE"}],
         "absent": []},
        {"name": "OECD Asia Oceania", "members": [{"iea": "Japan", "notes": "Japan", "code": "JP"}],
         "absent": [{"iea": "Israel", "code": "IL"}]},
    ]
    j["kbbl_gap_seen"] = []
    if cfg_edit:
        cfg_edit(j)
    return cfg, raw


def run(tmp_path, **kw):
    cfg, raw = make(tmp_path, **kw)
    return jodi.run(cfg, raw)


def row(res, area, month, product):
    s = res.stocks
    r = s[(s["country"] == area) & (s["month"] == month) & (s["product"] == product)]
    assert len(r) == 1
    return r.iloc[0]


# ---------------------------------------------------------------- reading

def test_reads_closing_stocks_in_kbbl_as_published(tmp_path):
    res = run(tmp_path, over={("primary", "DE", "2025-02", "CRUDEOIL", "CLOSTLV", "KBBL"): ("123.4560", "2")})
    r = row(res, "DE", "2025-02", "CRUDEOIL")
    assert r["value_text"] == "123.4560" and r["value"] == 123.456
    assert r["assessment_code"] == "2" and "use with caution" in r["assessment_label"]
    assert r["symbol"] == "" and r["flow"] == "CLOSTLV" and r["unit"] == "KBBL"
    # only closing stocks of the read product, one row per country, month and product
    assert set(res.stocks["product"]) == {"CRUDEOIL", "TOTPRODS"}
    assert len(res.stocks) == len(AREAS) * 15 * 2


def test_tonne_conversion_labelled_only_for_members_the_notes_cover(tmp_path):
    res = run(tmp_path)
    assert row(res, "DE", "2025-01", "TOTPRODS")["basis"] == REAL["jodi"]["notes"]["tonnes_label"]
    assert row(res, "BZ", "2025-01", "TOTPRODS")["basis"] == REAL["jodi"]["notes"]["other_basis_label"]


def test_dash_is_no_value_kept_and_labelled(tmp_path):
    res = run(tmp_path, over={("primary", "DE", "2025-03", "CRUDEOIL", "CLOSTLV", "KBBL"): ("-", "3"),
                              ("primary", "DE", "2025-03", "CRUDEOIL", "CLOSTLV", "KTONS"): ("-", "3"),
                              ("primary", "DE", "2025-03", "CRUDEOIL", "CLOSTLV", "KL"): ("-", "3")})
    r = row(res, "DE", "2025-03", "CRUDEOIL")
    assert math.isnan(r["value"]) and r["value_text"] == "-" and r["symbol"] == "-"
    assert r["symbol_label"] == "meaning not defined in the saved JODI documents"


@pytest.mark.parametrize("sym", ["x", "..", "N/A", "", "1 000", "abc"])
def test_other_symbol_in_a_read_row_stops(tmp_path, sym):
    with pytest.raises(DataError, match="OBS_VALUE"):
        run(tmp_path, over={("primary", "BZ", "2025-05", "CRUDEOIL", "CLOSTLV", "KBBL"): (sym, "3")})


def test_wrong_field_count_stops(tmp_path):
    with pytest.raises(DataError, match="fields"):
        run(tmp_path, over={("primary", "BZ", "2025-05", "CRUDEOIL", "CLOSTLV", "KBBL"): ("1,000", "3")})


def test_symbols_outside_read_rows_are_not_interpreted(tmp_path):
    res = run(tmp_path, over={("primary", "DE", "2025-05", "CRUDEOIL", "STOCKCH", "KBBL"): ("N/A", "3"),
                              ("primary", "DE", "2025-05", "NGL", "CLOSTLV", "KBBL"): ("..", "3")})
    assert row(res, "DE", "2025-05", "CRUDEOIL")["value_text"] != "N/A"


def test_latest_month_is_provisional(tmp_path):
    res = run(tmp_path)
    assert res.latest_month == "2026-03"
    s = res.stocks
    assert s.loc[s["month"] == "2026-03", "provisional"].all()
    assert not s.loc[s["month"] < "2026-03", "provisional"].any()


def test_download_date_is_available_from(tmp_path):
    assert str(run(tmp_path).download_date) == "2026-11-22"


# ---------------------------------------------------------------- file and code checks

def test_header_stops(tmp_path):
    with pytest.raises(DataError, match="header"):
        run(tmp_path, header=HEADER[:-1] + ["COLOUR"])


@pytest.mark.parametrize("col, val, msg", [
    ("product", "CRUDEX", "ENERGY_PRODUCT"), ("flow", "CLOSING", "FLOW_BREAKDOWN"),
    ("unit", "MBBL", "UNIT_MEASURE"), ("code", "5", "ASSESSMENT_CODE"),
    ("product", "TOTPRODS", "ENERGY_PRODUCT"),      # a secondary product in a primary file
])
def test_unknown_code_stops(tmp_path, col, val, msg):
    r = {"product": "CRUDEOIL", "flow": "CLOSTLV", "unit": "KBBL", "code": "1"}
    r[col] = val
    extra = [("primary", 2025, f"BZ,2025-01,{r['product']},{r['flow']},{r['unit']},1.0000,{r['code']}")]
    if col == "code":
        with pytest.raises(DataError, match=msg):
            run(tmp_path, over={("primary", "BZ", "2025-01", "NGL", "STOCKCH", "KL"): ("1.0000", "5")})
    else:
        with pytest.raises(DataError, match=msg):
            run(tmp_path, extra_rows=extra)


@pytest.mark.parametrize("line, msg", [
    ("bz,2025-01,NGL,STOCKCH,KL,1.0000,1", "REF_AREA"),
    ("BZ,2025-1,NGL,STOCKCH,KL,1.0000,1", "TIME_PERIOD"),
    ("BZ,2025-13,NGL,STOCKCH,KL,1.0000,1", "TIME_PERIOD"),
    ("BZ,2024-12,NGL,STOCKCH,KL,1.0000,1", "outside"),
])
def test_bad_area_or_month_stops(tmp_path, line, msg):
    with pytest.raises(DataError, match=msg):
        run(tmp_path, extra_rows=[("primary", 2025, line)])


def test_duplicate_key_stops(tmp_path):
    with pytest.raises(DataError, match="twice"):
        run(tmp_path, extra_rows=[("secondary", 2026, "BZ,2026-01,LPG,STOCKCH,KL,9.0000,1")])


def test_sha_mismatch_stops(tmp_path):
    def edit(j):
        j["file"][0]["sha256"] = "0" * 64
    with pytest.raises(DataError, match="SHA-256"):
        run(tmp_path, cfg_edit=edit)


def test_document_sha_mismatch_stops(tmp_path):
    def edit(j):
        j["document"][1]["sha256"] = "0" * 64
    with pytest.raises(DataError, match="SHA-256"):
        run(tmp_path, cfg_edit=edit)


def test_stray_file_stops(tmp_path):
    cfg, raw = make(tmp_path)
    (raw / "jodi_primary_2024.csv").write_text("x", encoding="utf-8")
    with pytest.raises(DataError, match="not listed"):
        jodi.run(cfg, raw)


def test_missing_file_stops(tmp_path):
    cfg, raw = make(tmp_path)
    (raw / "jodi_secondary_2025.csv").unlink()
    with pytest.raises(DataError, match="missing"):
        jodi.run(cfg, raw)


def test_two_download_dates_stop(tmp_path):
    with pytest.raises(DataError, match="download date"):
        run(tmp_path, dates={"jodi_secondary_2026.csv": "2026-11-23"})


def test_a_full_year_missing_a_month_stops(tmp_path):
    drop = {(k, a, "2025-06", p, f, u) for k in PRODUCTS for a in AREAS for p in PRODUCTS[k]
            for f in FLOWS for u in UNITS}
    with pytest.raises(DataError, match="months"):
        run(tmp_path, drop=drop)


def test_latest_year_with_a_hole_stops(tmp_path):
    drop = {(k, a, "2026-02", p, f, u) for k in PRODUCTS for a in AREAS for p in PRODUCTS[k]
            for f in FLOWS for u in UNITS}
    with pytest.raises(DataError, match="months"):
        run(tmp_path, drop=drop)


def test_first_month_must_match(tmp_path):
    def edit(j):
        j["first_month"] = "2024-01"
    with pytest.raises(DataError, match="first month"):
        run(tmp_path, cfg_edit=edit)


def test_years_must_be_consecutive(tmp_path):
    def edit(j):
        for f in j["file"]:
            if f["year"] == 2026:
                f["year"] = 2027
    with pytest.raises(DataError, match="year"):
        run(tmp_path, cfg_edit=edit)


# ---------------------------------------------------------------- notes and regions

def test_member_name_not_in_notes_stops(tmp_path):
    names = [("AUSTRIA", "Austria", "AT"), ("GERMANY", "Deutschland", "DE"), ("JAPAN", "Japan", "JP")]
    with pytest.raises(DataError, match="Country names"):
        run(tmp_path, notes_kw={"names": names})


def test_member_name_with_another_code_stops(tmp_path):
    names = [("AUSTRIA", "Austria", "AT"), ("GERMANY", "Germany", "DD"), ("JAPAN", "Japan", "JP")]
    with pytest.raises(DataError, match="Country names"):
        run(tmp_path, notes_kw={"names": names})


def test_member_without_rows_stops(tmp_path):
    def edit(j):
        j["region"][1]["members"].append({"iea": "Korea", "notes": "Korea", "code": "KR"})
    names = [("AUSTRIA", "Austria", "AT"), ("GERMANY", "Germany", "DE"), ("JAPAN", "Japan", "JP"),
             ("KOREA", "Korea", "KR")]
    with pytest.raises(DataError, match="no rows"):
        run(tmp_path, cfg_edit=edit, notes_kw={"names": names})


def test_absent_member_present_stops(tmp_path):
    def edit(j):
        j["region"][1]["absent"] = [{"iea": "Belize", "code": "BZ"}]
    with pytest.raises(DataError, match="absent"):
        run(tmp_path, cfg_edit=edit)


def test_absent_member_named_in_notes_stops(tmp_path):
    names = [("AUSTRIA", "Austria", "AT"), ("GERMANY", "Germany", "DE"), ("JAPAN", "Japan", "JP"),
             ("ISRAEL", "Israel", "IL")]
    with pytest.raises(DataError, match="absent"):
        run(tmp_path, notes_kw={"names": names})


@pytest.mark.parametrize("notes", [
    {"AT": [("IEA", BARRELS)], "DE": [("IEA", TONNES)], "JP": [("IEA", TONNES)]},
    {"AT": [("IEA", TONNES), ("EUROSTAT", BARRELS)], "DE": [("IEA", TONNES)], "JP": [("IEA", TONNES)]},
    {"DE": [("IEA", TONNES)], "JP": [("IEA", TONNES)]},
])
def test_member_reporting_unit_not_tonnes_stops(tmp_path, notes):
    with pytest.raises(DataError, match="reporting unit"):
        run(tmp_path, notes_kw={"unit_notes": notes})


def test_notes_header_stops(tmp_path):
    with pytest.raises(DataError, match="header"):
        run(tmp_path, notes_kw={"header": ["CODE", "NOTE TYPE", "NOTE"]})


def test_notes_missing_sheet_stops(tmp_path):
    with pytest.raises(DataError, match="sheet"):
        run(tmp_path, notes_kw={"drop_sheet": "OPEC"})


def test_member_notes_listed(tmp_path):
    res = run(tmp_path)
    assert ("Country specific notes", "SYNTHETIC note for DE") in res.member_notes["DE"]


# ---------------------------------------------------------------- Max's KBBL rule and other stops

def _gap(area):
    return {("secondary", area, "2026-03", "TOTPRODS", "CLOSTLV", "KBBL"): ("-", "3")}


def test_kbbl_dash_with_tonnes_in_a_member_stops(tmp_path):
    with pytest.raises(DataError, match="KBBL"):
        run(tmp_path, over=_gap("DE"))


def test_kbbl_dash_with_kl_only_in_a_member_stops(tmp_path):
    over = _gap("JP")
    over[("secondary", "JP", "2026-03", "TOTPRODS", "CLOSTLV", "KTONS")] = ("-", "3")
    with pytest.raises(DataError, match="KBBL"):
        run(tmp_path, over=over)


def test_kbbl_dash_seen_by_max_passes_and_is_reported(tmp_path):
    def edit(j):
        j["kbbl_gap_seen"] = [{"code": "DE", "month": "2026-03", "product": "TOTPRODS", "seen": "2026-11-22"}]
    res = run(tmp_path, over=_gap("DE"), cfg_edit=edit)
    g = res.kbbl_gaps
    assert len(g) == 1 and g.iloc[0]["country"] == "DE" and g.iloc[0]["ktons_text"] == "1202.0000"
    assert bool(g.iloc[0]["member"]) and bool(g.iloc[0]["seen"])


def test_kbbl_dash_outside_regions_reported_not_stopped(tmp_path):
    res = run(tmp_path, over=_gap("BZ"))
    assert list(res.kbbl_gaps["country"]) == ["BZ"] and not res.kbbl_gaps.iloc[0]["member"]


def test_kbbl_dash_with_no_other_unit_is_not_a_gap_row(tmp_path):
    over = _gap("DE")
    for u in ("KTONS", "KL"):
        over[("secondary", "DE", "2026-03", "TOTPRODS", "CLOSTLV", u)] = ("-", "3")
    assert run(tmp_path, over=over).kbbl_gaps.empty


def test_unused_seen_entry_stops(tmp_path):
    def edit(j):
        j["kbbl_gap_seen"] = [{"code": "AT", "month": "2025-01", "product": "CRUDEOIL", "seen": "2026-11-22"}]
    with pytest.raises(DataError, match="kbbl_gap_seen"):
        run(tmp_path, cfg_edit=edit)


def test_negative_stock_in_a_member_stops(tmp_path):
    with pytest.raises(DataError, match="negative"):
        run(tmp_path, over={("primary", "AT", "2025-04", "CRUDEOIL", "CLOSTLV", "KBBL"): ("-5.0000", "1")})


def test_negative_stock_outside_regions_listed(tmp_path):
    res = run(tmp_path, over={("primary", "BZ", "2025-04", "CRUDEOIL", "CLOSTLV", "KBBL"): ("-5.0000", "1")})
    assert list(res.negatives["country"]) == ["BZ"]
    assert row(res, "BZ", "2025-04", "CRUDEOIL")["value"] == -5.0


def _drop_row(area, month, product="CRUDEOIL", kind="primary"):
    return {(kind, area, month, product, "CLOSTLV", u) for u in UNITS}


def test_member_missing_row_stops(tmp_path):
    with pytest.raises(DataError, match="no closing-stock row"):
        run(tmp_path, drop=_drop_row("JP", "2026-03"))


def test_missing_row_outside_regions_counted(tmp_path):
    res = run(tmp_path, drop=_drop_row("BZ", "2026-03"))
    assert res.missing_rows == {("CRUDEOIL", "BZ"): ["2026-03"]}
    r = row(res, "BZ", "2026-03", "CRUDEOIL")
    assert math.isnan(r["value"]) and r["symbol"] == "no row"


# ---------------------------------------------------------------- coverage

def _coverage_case(tmp_path):
    over = {}
    for u in ("KBBL", "KTONS", "KL"):
        over[("primary", "DE", "2025-03", "CRUDEOIL", "CLOSTLV", u)] = ("-", "3")
        over[("primary", "JP", "2026-02", "CRUDEOIL", "CLOSTLV", u)] = ("-", "3")
    return run(tmp_path, over=over)


def test_coverage_per_member(tmp_path):
    res = _coverage_case(tmp_path)
    c = {(x["region"], x["product"], x["code"]): x for x in res.coverage}
    de = c[("OECD Europe", "CRUDEOIL", "DE")]
    assert de["months_reported"] == 14 and de["gaps"] == [("2025-03", "2025-03")]
    assert de["complete"] == {"since 2025-01": False, "since 2025-07": True, "last 6 months": True}
    at = c[("OECD Europe", "CRUDEOIL", "AT")]
    assert at["gaps"] == [] and all(at["complete"].values())
    jp = c[("OECD Asia Oceania", "CRUDEOIL", "JP")]
    assert jp["complete"] == {"since 2025-01": False, "since 2025-07": False, "last 6 months": False}
    assert c[("OECD Asia Oceania", "TOTPRODS", "JP")]["gaps"] == []
    assert res.absent == {"OECD Asia Oceania": ["Israel (IL)"]}


def test_coverage_share_for_the_latest_month(tmp_path):
    res = _coverage_case(tmp_path)
    s = {(x["region"], x["product"], x["window"]): x for x in res.shares}
    e = s[("OECD Europe", "CRUDEOIL", "since 2025-01")]
    at, de = 1102.5, 2102.5                 # SYNTHETIC KBBL values for 2026-03 (base_value)
    assert e["gap_free"] == ["AT"] and e["reporting"] == ["AT", "DE"]
    assert e["gap_free_sum"] == at and e["reporting_sum"] == at + de
    assert e["share"] == at / (at + de)
    assert s[("OECD Europe", "CRUDEOIL", "since 2025-07")]["share"] == 1.0
    a = s[("OECD Asia Oceania", "CRUDEOIL", "since 2025-01")]
    assert a["gap_free"] == [] and a["reporting"] == ["JP"] and a["share"] == 0.0


def test_report_runs(tmp_path):
    text = jodi.format_report(_coverage_case(tmp_path))
    for s in ["latest month 2026-03 (provisional)", "OECD Europe", "Israel (IL)",
              "meaning not defined in the saved JODI documents", "Revisions (6.2)", "SYNTHETIC note for DE"]:
        assert s in text


def test_tables_with_different_years_stop(tmp_path):
    cfg, raw = make(tmp_path)
    cfg["jodi"]["file"] = [f for f in cfg["jodi"]["file"] if f["name"] != "jodi_secondary_2026.csv"]
    (raw / "jodi_secondary_2026.csv").unlink()
    with pytest.raises(DataError, match="differ between tables"):
        jodi.run(cfg, raw)


# ---------------------------------------------------------------- reviewer round 1 (I1.3)

def test_absent_member_with_rows_only_in_a_csv_stops(tmp_path):
    with pytest.raises(DataError, match="absent"):
        run(tmp_path, extra_rows=[("primary", 2025, "IL,2025-01,NGL,STOCKCH,KL,1.0000,1")])


def test_absent_member_code_in_notes_under_another_name_stops(tmp_path):
    names = [("AUSTRIA", "Austria", "AT"), ("GERMANY", "Germany", "DE"), ("JAPAN", "Japan", "JP"),
             ("OTHER", "Somewhere", "IL")]
    with pytest.raises(DataError, match="absent"):
        run(tmp_path, notes_kw={"names": names})


def test_absent_member_name_in_notes_under_another_code_stops(tmp_path):
    names = [("AUSTRIA", "Austria", "AT"), ("GERMANY", "Germany", "DE"), ("JAPAN", "Japan", "JP"),
             ("ISRAEL", "Israel", "XX")]
    with pytest.raises(DataError, match="absent"):
        run(tmp_path, notes_kw={"names": names})


def test_names_sheet_header_stops(tmp_path):
    cfg, raw = make(tmp_path)
    p = raw / "jodi_country_notes.xlsx"
    wb = openpyxl.load_workbook(p)
    wb["Country names"]["C1"] = "Code"
    wb.save(p)
    for d in cfg["jodi"]["document"]:
        if d["name"] == p.name:
            d["sha256"] = sha(p)
    with pytest.raises(DataError, match="header"):
        jodi.run(cfg, raw)


def test_last_window_includes_its_first_month(tmp_path):
    over = {("primary", "AT", "2025-10", "CRUDEOIL", "CLOSTLV", u): ("-", "3") for u in ("KBBL", "KTONS", "KL")}
    c = {(x["product"], x["code"]): x for x in run(tmp_path, over=over).coverage}
    assert c[("CRUDEOIL", "AT")]["complete"] == {"since 2025-01": False, "since 2025-07": False,
                                                  "last 6 months": False}


def test_member_without_rows_for_one_product_stops(tmp_path):
    drop = {("primary", "JP", m, "CRUDEOIL", "CLOSTLV", u) for ms in MONTHS.values() for m in ms for u in UNITS}
    with pytest.raises(DataError, match="no closing-stock rows for CRUDEOIL"):
        run(tmp_path, drop=drop)


def test_latest_month_must_be_before_the_download_month(tmp_path):
    def edit(j):
        for f in j["file"] + j["document"]:
            f["downloaded"] = "2026-03-15"
    with pytest.raises(DataError, match="not before"):
        run(tmp_path, cfg_edit=edit)


def test_outside_label_names_the_two_regions(tmp_path):
    assert row(run(tmp_path), "BZ", "2025-01", "CRUDEOIL")["basis"] == \
        "reporting unit not classified (outside OECD Europe and OECD Asia Oceania)"


def test_report_lists_members_reporting_unit_notes(tmp_path):
    text = jodi.format_report(run(tmp_path))
    assert "Reporting-unit notes of the OECD members" in text
    assert "[AT, DE, JP]: " + " ".join(TONNES.split()) in text


@pytest.mark.parametrize("typ", ["Outstanding data issues ", "Outstanding  data issues"])
def test_note_types_matched_with_whitespace_normalised(tmp_path, typ):
    cfg, raw = make(tmp_path)
    p = raw / "jodi_country_notes.xlsx"
    wb = openpyxl.load_workbook(p)
    wb["IEA"].append(["DE", typ, "SYNTHETIC issue for DE"])
    wb.save(p)
    for d in cfg["jodi"]["document"]:
        if d["name"] == p.name:
            d["sha256"] = sha(p)
    assert ("Outstanding data issues", "SYNTHETIC issue for DE") in jodi.run(cfg, raw).member_notes["DE"]


def test_unit_note_type_matched_with_whitespace_normalised(tmp_path):
    cfg, raw = make(tmp_path)
    p = raw / "jodi_country_notes.xlsx"
    wb = openpyxl.load_workbook(p)
    for r in wb["IEA"].iter_rows(min_row=2):
        if r[0].value == "DE" and r[1].value == "Reporting unit and mass/volume unit conversion factors":
            r[1].value = "Reporting unit and mass/volume unit conversion factors "
    wb.save(p)
    for d in cfg["jodi"]["document"]:
        if d["name"] == p.name:
            d["sha256"] = sha(p)
    assert row(jodi.run(cfg, raw), "DE", "2025-01", "CRUDEOIL")["basis"] == REAL["jodi"]["notes"]["tonnes_label"]
