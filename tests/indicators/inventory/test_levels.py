"""Unit tests for the inventory level table (I2.1), on SYNTHETIC inputs.

Every frame here is made up in the shape the WPSR validation and the JODI reader return
(A146, A147); no number comes from EIA or JODI.
"""
import copy
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import build, levels, loader

REAL = loader.load_config()
L = REAL["levels"]
W1, W2, W3 = date(2011, 7, 22), date(2011, 7, 29), date(2011, 8, 5)


def wide():
    """SYNTHETIC weekly table: two series and the derived total, one week before the index."""
    return pd.DataFrame({"WCESTUS1": pd.array([100, 101, 102], dtype="Int64"),
                         "WCSSTUS1": pd.array([None, 50, 51], dtype="Int64"),
                         "DERIVED_TOTAL_PRODUCTS": pd.array([10, 11, 12], dtype="Int64")},
                        index=[W1, W2, W3])


def availability():
    return pd.DataFrame({"date": [W1, W2, W3], "available_from": [None, date(2011, 8, 3), date(2011, 8, 10)],
                         "timing_label": ["before the issue index (2011-08-03)", "", ""]})


def labels():
    return pd.DataFrame({"series_id": ["WCESTUS1"], "date": [W2], "known_issue": ["lease_stocks (x)"]})


def wcfg(ids=("WCESTUS1", "WCSSTUS1", "DERIVED_TOTAL_PRODUCTS")):
    cfg = copy.deepcopy(REAL)
    cfg["levels"]["wpsr"] = {k: v for k, v in cfg["levels"]["wpsr"].items() if k in ids}
    cfg["wpsr"]["known_issues"]["break_2015"]["date"] = W1   # SYNTHETIC weeks are all after the break
    return cfg


def wl(cfg=None):
    return levels.wpsr_levels(wide(), availability(), labels(), date(2026, 11, 18), cfg or wcfg())


def test_wpsr_rows_values_and_dates():
    t = wl()
    r = t[(t["series_id"] == "WCESTUS1") & (t["data_date"] == "2011-08-05")].iloc[0]
    assert r["value"] == "102" and r["available_from"] == "2011-08-10" and r["unit"] == "thousand barrels"
    assert r["vintage"] == "series history released 2026-11-18" and r["value_basis"] == L["wpsr_basis"]
    # a week with no value is not a row (nothing filled)
    assert not ((t["series_id"] == "WCSSTUS1") & (t["data_date"] == "2011-07-22")).any()
    assert set(t["series_id"]) == {"WCESTUS1", "WCSSTUS1", "DERIVED_TOTAL_PRODUCTS"}


def test_wpsr_pre_index_week_has_no_available_from_and_is_labelled():
    t = wl()
    r = t[(t["series_id"] == "WCESTUS1") & (t["data_date"] == "2011-07-22")].iloc[0]
    assert r["available_from"] == "" and L["pre_index_label"] in r["known_issue"]


def test_wpsr_restated_rows_are_latest_revised_and_keep_their_label():
    t = wl()
    r = t[(t["series_id"] == "WCESTUS1") & (t["data_date"] == "2011-07-29")].iloc[0]
    assert r["value_basis"] == L["restated_basis"] and r["known_issue"] == "lease_stocks (x)"


def test_wpsr_configured_series_missing_from_the_table_stops():
    with pytest.raises(DataError, match="WCRSTUS1"):
        wl(wcfg(("WCESTUS1", "WCRSTUS1")))


def test_wpsr_every_series_needs_metadata():
    cfg = copy.deepcopy(REAL)
    del cfg["levels"]["wpsr"]["WCESTUS1"]
    with pytest.raises(DataError, match="WCESTUS1"):
        levels.check_config(cfg)


def test_wpsr_week_without_availability_row_stops():
    av = availability().iloc[:2]
    with pytest.raises(DataError, match="availability"):
        levels.wpsr_levels(wide(), av, labels(), date(2026, 11, 18), wcfg())


# ---------------------------------------------------------------- JODI regions

MEMBERS = {"OECD Europe": ["AT", "DE", "LT"], "OECD Asia Oceania": ["JP"]}


def jcfg():
    cfg = copy.deepcopy(REAL)
    cfg["jodi"]["first_month"] = "2025-01"
    cfg["jodi"]["region"] = [
        {"name": "OECD Europe", "members": [{"iea": c, "notes": c, "code": c} for c in MEMBERS["OECD Europe"]],
         "absent": []},
        {"name": "OECD Asia Oceania", "members": [{"iea": "Japan", "notes": "Japan", "code": "JP"}],
         "absent": [{"iea": "Israel", "code": "IL"}]}]
    return cfg


def stocks(blank=()):
    """SYNTHETIC JODI stocks table: 3 months, values with 4 published decimals."""
    rows = []
    for p in ("CRUDEOIL", "TOTPRODS"):
        for i, c in enumerate(["AT", "DE", "LT", "JP", "ZZ"]):
            for k, m in enumerate(["2025-01", "2025-02", "2025-03"]):
                v = None if (c, m, p) in blank else 100.1 * (i + 1) + k
                rows.append({"country": c, "month": m, "product": p,
                             "value": float("nan") if v is None else round(v, 4),
                             "value_text": "-" if v is None else f"{v:.4f}"})
    return pd.DataFrame(rows)


def jl(blank=(), cfg=None):
    return levels.jodi_levels(stocks(blank), date(2026, 11, 22), "2025-03", cfg or jcfg())


def test_jodi_region_sum_over_the_set_excludes_lt_and_others():
    t = jl()
    r = t[(t["series_id"] == "JODI_OECD_EUROPE_CRUDEOIL") & (t["data_date"] == "2025-02-28")].iloc[0]
    assert r["value"] == f"{100.1 * 1 + 1 + 100.1 * 2 + 1:.4f}"       # AT + DE, not LT, not ZZ
    assert r["available_from"] == "2026-11-22" and r["vintage"] == "downloaded 2026-11-22"
    assert r["value_basis"] == "latest revised" and r["unit"] == "thousand barrels"
    assert "computed on latest revised values as of 2026-11-22, not point-in-time (Q3)" in r["known_issue"]


def test_jodi_month_with_a_set_member_missing_is_blank_and_names_it():
    t = jl(blank={("DE", "2025-02", "CRUDEOIL")})
    r = t[(t["series_id"] == "JODI_OECD_EUROPE_CRUDEOIL") & (t["data_date"] == "2025-02-28")].iloc[0]
    assert r["value"] == "" and "blank: no number for DE" in r["known_issue"]
    # a gap in an excluded member changes nothing
    t2 = jl(blank={("LT", "2025-02", "CRUDEOIL")})
    assert t2[(t2["series_id"] == "JODI_OECD_EUROPE_CRUDEOIL") & (t2["data_date"] == "2025-02-28")].iloc[0]["value"] != ""


def test_jodi_every_month_from_first_month_is_a_row_and_latest_is_provisional():
    t = jl()
    e = t[t["series_id"] == "JODI_OECD_ASIA_OCEANIA_TOTPRODS"]
    assert list(e["data_date"]) == ["2025-01-31", "2025-02-28", "2025-03-31"]
    assert "latest month, provisional" in e.iloc[-1]["known_issue"]
    assert "provisional" not in e.iloc[0]["known_issue"]


def test_jodi_excluded_code_must_be_a_member():
    cfg = jcfg()
    cfg["levels"]["jodi"][0]["excluded"] = [{"code": "FR", "reason": "x"}]
    with pytest.raises(DataError, match="FR"):
        levels.check_config(cfg)


def test_jodi_unknown_region_stops():
    cfg = jcfg()
    cfg["levels"]["jodi"][0]["region"] = "OECD Americas"
    with pytest.raises(DataError, match="OECD Americas"):
        levels.check_config(cfg)


def test_jodi_set_member_with_no_rows_stops():
    s = stocks()
    s = s[~((s["country"] == "DE") & (s["product"] == "CRUDEOIL"))]
    with pytest.raises(DataError, match="DE"):
        levels.jodi_levels(s, date(2026, 11, 22), "2025-03", jcfg())


# ---------------------------------------------------------------- series table and build

def test_series_table():
    lev = pd.concat([wl(), jl()], ignore_index=True)
    names = {"WCESTUS1": "EIA name A", "WCSSTUS1": "EIA name B", "DERIVED_TOTAL_PRODUCTS": "EIA derived"}
    cfg = wcfg()
    cfg["jodi"] = jcfg()["jodi"]
    s = levels.series_table(lev, names, cfg).set_index("id")
    a = s.loc["WCESTUS1"]
    assert (a["region"], a["source"], a["product"], a["stock_type"], a["frequency"]) == \
        ("United States", "EIA WPSR", "crude oil", "commercial", "weekly")
    assert a["definition"] == "EIA name A" and a["first_data_date"] == "2011-07-22"
    assert a["last_data_date"] == "2011-08-05" and a["latest_available_from"] == "2011-08-10"
    assert int(a["stale_days"]) == REAL["wpsr"]["stale_days"]
    assert a["value_basis"].startswith("first published; latest revised: lease_stocks")   # reviewer round 1
    j = s.loc["JODI_OECD_EUROPE_CRUDEOIL"]
    assert (j["source"], j["stock_type"], j["frequency"]) == ("JODI Oil World Database", "combined", "monthly")
    assert "AT, DE" in j["reporting_note"] and "LT" in j["reporting_note"]
    assert "converted by JODI from metric tons" in j["definition"]
    assert int(j["stale_days"]) == REAL["jodi"]["stale_days"]
    assert "Israel" in s.loc["JODI_OECD_ASIA_OCEANIA_CRUDEOIL"]["reporting_note"]


def test_build_writes_both_files_byte_identical(tmp_path):
    lev = pd.concat([wl(), jl()], ignore_index=True)
    ser = levels.series_table(lev, {"WCESTUS1": "a", "WCSSTUS1": "b", "DERIVED_TOTAL_PRODUCTS": "c"},
                              {**wcfg(), "jodi": jcfg()["jodi"]})
    build.write_outputs(lev, ser, tmp_path, REAL)
    a = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    build.write_outputs(lev, ser, tmp_path, REAL)
    assert a == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert set(a) == {"inventory_series.csv", "inventory_levels.csv"}
    text = a["inventory_levels.csv"].decode()
    assert text.splitlines()[0] == "series_id,data_date,available_from,value,unit,vintage,value_basis,known_issue"
    assert "\r" not in text


def test_build_writes_nothing_when_a_source_fails(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise DataError("SYNTHETIC failure")
    monkeypatch.setattr(build.jodi, "run", boom)
    with pytest.raises(DataError, match="SYNTHETIC"):
        from types import SimpleNamespace as NS
        build.run(out_dir=tmp_path, wpsr=NS(files=[NS(release_date=date(2026, 11, 18))]))
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- reviewer round 1 (I2.1)

def _names():
    return {"WCESTUS1": "a", "WCSSTUS1": "b", "DERIVED_TOTAL_PRODUCTS": "c"}


def _ser(cfg=None):
    cfg = cfg or wcfg()
    cfg["jodi"] = jcfg()["jodi"]
    lev = pd.concat([levels.wpsr_levels(wide(), availability(), labels(), date(2026, 11, 18), cfg), jl()],
                    ignore_index=True)
    return levels.series_table(lev, _names(), cfg).set_index("id")


def test_series_value_basis_names_restated_weeks():
    s = _ser()
    assert s.loc["WCESTUS1"]["value_basis"] == "first published; latest revised: lease_stocks, 1 week, 2011-07-29 to 2011-07-29"
    assert s.loc["WCSSTUS1"]["value_basis"] == "first published"


def test_coverage_note_mentions_only_what_applies():
    s = _ser()
    assert "restated" not in s.loc["WCSSTUS1"]["reporting_note"]
    assert "before the issue index" not in s.loc["WCSSTUS1"]["reporting_note"]     # no pre-index value
    assert "restated weeks" in s.loc["WCESTUS1"]["reporting_note"]
    assert "1 weeks before the issue index" in s.loc["WCESTUS1"]["reporting_note"]


def test_jodi_coverage_note_counts_members_of_the_set_and_absent_ones():
    s = _ser()
    assert s.loc["JODI_OECD_EUROPE_CRUDEOIL"]["reporting_note"].startswith("2 of 3 members in the set: AT, DE; LT excluded")
    assert s.loc["JODI_OECD_ASIA_OCEANIA_CRUDEOIL"]["reporting_note"].startswith(
        "1 of 2 members, excludes Israel (IL not in JODI): JP")


def test_totals_start_at_the_2015_break():
    cfg = wcfg()
    cfg["wpsr"]["known_issues"]["break_2015"]["date"] = W2
    t = levels.wpsr_levels(wide(), availability(), labels(), date(2026, 11, 18), cfg)
    assert list(t.loc[t["series_id"] == "DERIVED_TOTAL_PRODUCTS", "data_date"]) == ["2011-07-29", "2011-08-05"]
    assert list(t.loc[t["series_id"] == "WCESTUS1", "data_date"]) == ["2011-07-22", "2011-07-29", "2011-08-05"]
    cfg["jodi"] = jcfg()["jodi"]
    s = levels.series_table(pd.concat([t, jl()], ignore_index=True), _names(), cfg).set_index("id")
    assert "new series from 2011-07-29 (A132)" in s.loc["DERIVED_TOTAL_PRODUCTS"]["reporting_note"]


def test_extra_wpsr_metadata_id_stops():
    cfg = copy.deepcopy(REAL)
    cfg["levels"]["wpsr"]["WXXXXX"] = {"region": "x", "product": "x", "stock_type": "commercial"}
    with pytest.raises(DataError, match="WXXXXX"):
        levels.check_config(cfg)


def test_jodi_product_not_read_stops():
    cfg = jcfg()
    cfg["levels"]["jodi"][0]["product"] = "NGL"
    with pytest.raises(DataError, match="NGL"):
        levels.jodi_levels(stocks(), date(2026, 11, 22), "2025-03", cfg)


def test_build_checks_config_first():
    cfg = copy.deepcopy(REAL)
    cfg["levels"]["wpsr"]["WXXXXX"] = {"region": "x", "product": "x", "stock_type": "commercial"}
    with pytest.raises(DataError, match="WXXXXX"):
        build.run(cfg=cfg, wpsr=object(), jodi_res=object())


def test_build_writes_nothing_when_wpsr_fails(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise DataError("SYNTHETIC wpsr failure")
    monkeypatch.setattr(build.validation, "run", boom)
    with pytest.raises(DataError, match="SYNTHETIC wpsr"):
        build.run(out_dir=tmp_path, jodi_res=object())
    assert list(tmp_path.iterdir()) == []


def test_files_with_different_release_dates_stop(tmp_path):
    from types import SimpleNamespace as NS
    w = NS(files=[NS(release_date=date(2026, 11, 18)), NS(release_date=date(2026, 11, 11))])
    with pytest.raises(DataError, match="release date"):
        build.run(out_dir=tmp_path, wpsr=w, jodi_res=object())
    assert list(tmp_path.iterdir()) == []


def test_outputs_replaced_together(tmp_path):
    (tmp_path / "inventory_series.csv").write_text("OLD\n")
    (tmp_path / "inventory_levels.csv.tmp").mkdir()          # writing the levels file fails
    lev = pd.concat([wl(), jl()], ignore_index=True)
    ser = levels.series_table(lev, _names(), {**wcfg(), "jodi": jcfg()["jodi"]})
    with pytest.raises(OSError):
        build.write_outputs(lev, ser, tmp_path, REAL)
    assert (tmp_path / "inventory_series.csv").read_text() == "OLD\n"


# ---------------------------------------------------------------- I2.2 reviewer round 1: the third file

def _ext():
    return pd.DataFrame({"series_id": ["X"], "data_date": ["2020-01-03"], "measure": ["level"]})


def test_three_files_replaced_together(tmp_path):
    (tmp_path / "inventory_series.csv").write_text("OLD\n")
    (tmp_path / "inventory_levels.csv").write_text("OLD\n")
    (tmp_path / "inventory_extremity.csv.tmp").mkdir()        # writing the extremity file fails
    lev = pd.concat([wl(), jl()], ignore_index=True)
    ser = levels.series_table(lev, _names(), {**wcfg(), "jodi": jcfg()["jodi"]})
    with pytest.raises(OSError):
        build.write_outputs(lev, ser, tmp_path, REAL, _ext())
    assert (tmp_path / "inventory_series.csv").read_text() == "OLD\n"
    assert (tmp_path / "inventory_levels.csv").read_text() == "OLD\n"


def test_extremity_failure_writes_nothing(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    w = NS(files=[NS(release_date=date(2026, 11, 18))], extra={"wide": wide()}, availability=availability(),
           labels=labels(), series=[NS(series_id=k, name=k) for k in ("WCESTUS1", "WCSSTUS1")],
           derived=NS(series_id="DERIVED_TOTAL_PRODUCTS", name="d"))
    j = NS(stocks=stocks(), download_date=date(2026, 11, 22), latest_month="2025-03")
    cfg = {**wcfg(), "jodi": jcfg()["jodi"]}

    def boom(*a, **k):
        raise DataError("SYNTHETIC extremity failure")
    monkeypatch.setattr(build.extremity, "compute", boom)
    monkeypatch.setattr(build.levels, "check_config", lambda c: None)
    with pytest.raises(DataError, match="SYNTHETIC extremity"):
        build.run(out_dir=tmp_path, cfg=cfg, wpsr=w, jodi_res=j)
    assert list(tmp_path.iterdir()) == []
