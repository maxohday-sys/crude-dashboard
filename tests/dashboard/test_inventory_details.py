"""I6.1 J2+J3: the inventory Details page (A152): sections, key table, tenth list and chart.

SYNTHETIC files on top of conftest.py's: inventory_extremity.csv with 140 weeks of WCESTUS1 to
6 Mar 2026 (the as-of date) and a few other series on that date, two JODI months, a series list
and a levels file. Values are invented.
"""
from datetime import date, timedelta

import pytest

from crude_dashboard.dashboard import detail, layout, notes, page, render, summary

from .conftest import INV_EXTREMITY_COLUMNS, write_rows

TODAY = date(2026, 3, 12)
AS_OF = "2026-03-06"
MEASURES = ("level", "seasonal_dev", "change_1", "change_1_seasonal")
# (series, measure) -> rolling percentile on the as-of date; anything else 0.5
PCTS = {("WCESTUS1", "seasonal_dev"): "0.5", ("WCSSTUS1", "level"): "0.0", ("WGTSTUS1", "change_1"): "0.8957",
        ("WDISTUS1", "seasonal_dev"): "0.1049", ("WKJSTUS1", "change_1_seasonal"): "0.95",
        ("WTTSTUS1", "level"): "0.05", ("WDISTP21", "level"): "0.10",
        ("WRESTUS1", "change_1"): "0.9004", ("WPRSTUS1", "seasonal_dev"): "0.0996"}   # band edges, Max (b)
SERIES = ["WCESTUS1", "WCSSTUS1", "W_EPC0_SAX_YCUOK_MBBL", "WGTSTUS1", "WDISTUS1", "WDISTP21", "WKJSTUS1",
          "WRESTUS1", "WPRSTUS1", "W_EPPO6_SAE_NUS_MBBL", "DERIVED_TOTAL_PRODUCTS", "WTTSTUS1"]


def row(sid, d, measure, window, value, pct, n="260", ki=""):
    return {"series_id": sid, "data_date": d, "measure": measure, "window": window, "value": value,
            "percentile": pct, "zscore": "0.1", "n_prior": n, "seasonal_baseline": "",
            "baseline_years": "5" if "seasonal" in measure else "", "baseline_dates": "", "known_issue": ki}


def extremity():
    rows = []
    end = date(2026, 3, 6)
    for k in range(139, 0, -1):            # 139 earlier weeks of WCESTUS1 seasonal_dev, for the chart
        d = (end - timedelta(days=7 * k)).isoformat()
        for w in ("expanding", "rolling"):
            rows.append(row("WCESTUS1", d, "seasonal_dev", w, "-1000.0", f"{(k % 10) / 10:.1f}",
                            ki="lease_stocks (SYNTHETIC)" if k == 139 else ""))
    for i, sid in enumerate(SERIES):       # the as-of date
        for m in MEASURES:
            for w in ("expanding", "rolling"):
                pct = PCTS.get((sid, m), "0.5") if w == "rolling" else "0.3"
                value = {"level": f"{400000 + 1000 * i}.0", "seasonal_dev": "-1500.4", "change_1": "250.0",
                         "change_1_seasonal": "120.6"}[m]
                rows.append(row(sid, AS_OF, m, w, value, pct, n="260" if w == "rolling" else "2000"))
    for sid, months in (("JODI_OECD_EUROPE_CRUDEOIL", [("2026-01-31", "480000.0"), ("2026-02-28", "")]),
                        ("JODI_OECD_ASIA_OCEANIA_CRUDEOIL", [("2026-01-31", "370000.0"), ("2026-02-28", "371000.0"),
                                                            ("2026-03-31", "372000.0")])):   # after the as-of date
        for d, v in months:
            for m in MEASURES:
                for w in ("expanding", "rolling"):
                    rows.append(row(sid, d, m, w, v, "0.5" if v else "", n="60", ki="q3 label"))
    return rows


@pytest.fixture
def full_inv(processed):
    write_rows(processed / "inventory_extremity.csv", INV_EXTREMITY_COLUMNS, extremity())
    write_rows(processed / "inventory_series.csv", ["id", "region"], [{"id": "WCESTUS1", "region": "United States"}])
    write_rows(processed / "inventory_levels.csv", ["series_id", "data_date"],
               [{"series_id": "WCESTUS1", "data_date": AS_OF}])
    return processed


def build(folder, cfg):
    p = page.build_page(folder, cfg, TODAY)
    return p, detail.build_details(folder, cfg, p), summary.build_summaries(folder, cfg, p)


def test_sections_follow_the_config(full_inv, cfg):
    _, ds, _ = build(full_inv, cfg)
    secs = ds["inventory"]
    assert [s.title for s in secs] == [x["title"] for x in cfg["detail"]["inventory"]]
    nb = [s for s in secs if s.kind == "not_built"]
    assert [s.title for s in nb] == ["Trajectory: changes over 1 to 52 weeks (I3)", "Divergence between regions (I4)",
                                     "Historical context (I5)"]
    assert "China: implied, not observed (not built)." in nb[1].text
    assert all(layout.count(s, cfg["render"]) == "not built" for s in nb)


def test_us_weekly_section_rows_of_the_as_of_date(full_inv, cfg):
    _, ds, _ = build(full_inv, cfg)
    s = next(x for x in ds["inventory"] if x.title.startswith("US weekly series"))
    assert s.as_of == AS_OF and len(s.rows) == len(SERIES) * 4 * 2
    assert {r[s.columns.index("data_date")] for r in s.rows} == {AS_OF}


def test_jodi_section_latest_month_with_a_figure(full_inv, cfg):
    reading_files(full_inv)        # the levels file with the JODI rows' usable-from dates (J4 review)
    _, ds, _ = build(full_inv, cfg)
    s = next(x for x in ds["inventory"] if x.kind == "latest")
    got = {(r[s.columns.index("series_id")], r[s.columns.index("data_date")]) for r in s.rows}
    assert got == {("JODI_OECD_EUROPE_CRUDEOIL", "2026-01-31"), ("JODI_OECD_ASIA_OCEANIA_CRUDEOIL", "2026-02-28")}
    assert len(s.rows) == 2 * 4 * 2 and "excludes Israel" in s.caveat


def test_jodi_section_missing_column_is_not_available(full_inv, cfg):
    cfg["detail"]["inventory"][3]["latest_by"] = "no_such_column"
    _, ds, _ = build(full_inv, cfg)
    assert "no column no_such_column" in ds["inventory"][3].problem


def test_key_table(full_inv, cfg):
    _, _, sm = build(full_inv, cfg)
    k = sm["inventory"].key_table
    assert k.title == "US weekly stocks on 6 Mar 2026, thousand barrels" and len(k.rows) == 10
    assert k.rows[0] == ("Commercial crude oil, excluding SPR", "400,000", "-1,500", "0.50 (260)", "+250", "0.50 (260)")
    assert k.rows[3] == ("Total motor gasoline", "403,000", "-1,500", "0.50 (260)", "+250", "0.896 (260)")  # Max (b)
    assert k.rows[4] == ("Distillate fuel oil", "404,000", "-1,500", "0.105 (260)", "+250", "0.50 (260)")
    assert k.problems == ()


def test_key_table_missing_row_is_not_available(full_inv, cfg):
    cfg["summary"]["inventory"]["key_table"]["rows"].append(["Nothing", "WNOPE"])
    _, _, sm = build(full_inv, cfg)
    k = sm["inventory"].key_table
    assert k.rows[-1][1:] == ("not available",) * 5 and k.problems


def test_tenth_list(full_inv, cfg):
    _, _, sm = build(full_inv, cfg)
    t = sm["inventory"].tenth
    assert t.intro == "6 of the 48 rolling percentiles for 6 Mar 2026 are at or below 0.10 or at or above 0.90."
    assert t.notes[0] == cfg["summary"]["overlap_note"] and "A103" in t.notes[0]   # Max addition (b)
    lines = {x.text.split(":")[0]: x for x in t.lines}
    assert set(lines) == {"US crude (US, PADDs, Cushing, SPR)", "US distillate", "Other US products", "US totals"}
    assert lines["US crude (US, PADDs, Cushing, SPR)"].rows == (("WCSSTUS1", "level", "401,000", "260", "0.00"),)
    assert lines["US distillate"].rows == (("WDISTP21", "level", "405,000", "260", "0.10"),)
    assert sorted(lines["Other US products"].rows) == sorted([
        ("WKJSTUS1", "1-week change against the 5-year average", "+121", "260", "0.95"),
        ("WRESTUS1", "1-week change", "+250", "260", "0.9004"),   # never shown on the band it is not at (A140 b)
        ("WPRSTUS1", "difference from 5-year average", "-1,500", "260", "0.0996")])
    assert [c.name for c in t.counts][:5] == ["US crude (US, PADDs, Cushing, SPR)", "US gasoline", "US distillate",
                                              "Other US products", "US totals"]


def test_chart(full_inv, cfg):
    _, _, sm = build(full_inv, cfg)
    c = sm["inventory"].chart
    assert c.problems == () and len(c.points) == 140 and c.points[-1] == (AS_OF, 0.5)
    assert c.today_label == "6 Mar 2026: 0.50" and "last 140 weeks" in c.caption
    assert len(c.notes) == 1 and "lease_stocks (SYNTHETIC)" in c.notes[0]


def test_page_renders_and_scans_clean(full_inv, cfg):
    p, ds, sm = build(full_inv, cfg)
    out = render.render_all(p, ds, cfg, sm)
    h = out["inventory.html"]
    for t in ["US weekly stocks on 6 Mar 2026, thousand barrels", "In the top or bottom tenth of their last five years",
              "History: rolling percentile of the difference", "Trajectory: changes over 1 to 52 weeks (I3) (not built)",
              "Not built yet: this section is filled when step I3 is built.", "positioning and inventory have not"]:
        assert t in h, t
    assert notes.scan_details(ds) == [] and notes.scan_summaries(sm) == []


def test_not_built_text_is_scanned(full_inv, cfg):
    cfg["detail"]["inventory"][-1]["text"] = "Not built yet: a bullish view comes later."
    _, ds, _ = build(full_inv, cfg)
    assert any("bullish" in h for h in notes.scan_details(ds))


# ---------------------------------------------------------------- J2+J3 reviewer round 1

def test_values_rounding_to_zero_show_0(full_inv, cfg):
    rows = extremity()
    for r in rows:
        if r["data_date"] == AS_OF and r["series_id"] == "WCESTUS1":
            r["value"] = {"seasonal_dev": "-0.3", "change_1": "0.0"}.get(r["measure"], r["value"])
        if r["data_date"] == AS_OF and r["series_id"] == "WCSSTUS1" and r["measure"] == "level":
            r["value"] = "0.4"
    write_rows(full_inv / "inventory_extremity.csv", INV_EXTREMITY_COLUMNS, rows)
    _, _, sm = build(full_inv, cfg)
    k = sm["inventory"].key_table
    assert k.rows[0][2] == "0" and k.rows[0][4] == "0"
    crude = {x.text.split(":")[0]: x for x in sm["inventory"].tenth.lines}["US crude (US, PADDs, Cushing, SPR)"]
    assert crude.rows == (("WCSSTUS1", "level", "0", "260", "0.00"),)


# ---------------------------------------------------------------- J2+J3 reviewer round 2

def test_tenth_signed_value_rounding_to_zero_shows_0(full_inv, cfg):
    rows = extremity()
    for r in rows:
        if (r["data_date"], r["series_id"], r["measure"]) == (AS_OF, "WCESTUS1", "change_1"):
            r["value"] = "-0.3"
            if r["window"] == "rolling":
                r["percentile"] = "0.95"
    write_rows(full_inv / "inventory_extremity.csv", INV_EXTREMITY_COLUMNS, rows)
    _, _, sm = build(full_inv, cfg)
    crude = {x.text.split(":")[0]: x for x in sm["inventory"].tenth.lines}["US crude (US, PADDs, Cushing, SPR)"]
    assert ("WCESTUS1", "1-week change", "0", "260", "0.95") in crude.rows


def test_jodi_rows_on_the_as_of_date_are_not_counted(full_inv, cfg):
    rows = extremity() + [row("JODI_OECD_EUROPE_TOTPRODS", AS_OF, m, "rolling", "790000.0", "0.95", n="60")
                          for m in MEASURES]
    write_rows(full_inv / "inventory_extremity.csv", INV_EXTREMITY_COLUMNS, rows)
    _, _, sm = build(full_inv, cfg)
    t = sm["inventory"].tenth
    assert t.intro.startswith("6 of the 48 rolling percentiles")
    assert all(not x.text.startswith(cfg["summary"]["tenth_ungrouped"]) for x in t.lines)


# ---------------------------------------------------------------- J4: the reading in plain English

def reading_files(folder, dev="-1500.4", base="401500.4", ch="250.0", chp="0.5", cs="120.6", csb="129.4",
                  csp="0.5", asia_pct="0.05", jodi_avail="2026-03-10", asia_dev="-85888.5", avail_by=None):
    """SYNTHETIC reading inputs. Distinct n_prior values (259, 258, 57) so the reading must read each one;
    avail_by overrides one JODI row's download date, {(series, data_date): date} (J4 review)."""
    avail_by = avail_by or {}
    rows = extremity()
    for r in rows:
        if r["series_id"] == "WCESTUS1" and r["data_date"] == AS_OF:
            if r["measure"] == "seasonal_dev":
                r.update(value=dev, seasonal_baseline=base,
                         baseline_dates="2025-03-07;2024-03-08;2023-03-10;2022-03-11;2021-03-12")
            if r["measure"] == "change_1":
                r.update(value=ch, percentile=chp if r["window"] == "rolling" else r["percentile"])
                if r["window"] == "rolling":
                    r["n_prior"] = "259"
            if r["measure"] == "change_1_seasonal":
                r.update(value=cs, seasonal_baseline=csb, percentile=csp if r["window"] == "rolling" else r["percentile"])
                if r["window"] == "rolling":
                    r["n_prior"] = "258"
        if r["series_id"].startswith("JODI") and r["value"]:
            if r["measure"] == "seasonal_dev":
                r["value"] = "-3884.0" if "EUROPE" in r["series_id"] else asia_dev
                if r["window"] == "rolling" and "ASIA" in r["series_id"]:
                    r["percentile"] = asia_pct
                    r["n_prior"] = "57"
    write_rows(folder / "inventory_extremity.csv", INV_EXTREMITY_COLUMNS, rows)
    lv = [
        {"series_id": "JODI_OECD_EUROPE_CRUDEOIL", "data_date": "2026-01-31", "value": "480000.0000", "known_issue": "q3"},
        {"series_id": "JODI_OECD_EUROPE_CRUDEOIL", "data_date": "2026-02-28", "value": "",
         "known_issue": "q3 | blank: no number for FI, GR"},
        {"series_id": "JODI_OECD_EUROPE_CRUDEOIL", "data_date": "2026-03-31", "value": "",
         "known_issue": "q3 | blank: no number for DE"},          # after the card's date: never quoted
        {"series_id": "JODI_OECD_ASIA_OCEANIA_CRUDEOIL", "data_date": "2026-01-31", "value": "370000.0000",
         "known_issue": "q3"},
        {"series_id": "JODI_OECD_ASIA_OCEANIA_CRUDEOIL", "data_date": "2026-02-28", "value": "371000.0000",
         "known_issue": "q3 | latest month, provisional"},
        {"series_id": "JODI_OECD_ASIA_OCEANIA_CRUDEOIL", "data_date": "2026-03-31", "value": "372000.0000",
         "known_issue": "q3"}]
    for r in lv:
        r["available_from"] = avail_by.get((r["series_id"], r["data_date"]), jodi_avail)
    write_rows(folder / "inventory_levels.csv", ["series_id", "data_date", "available_from", "value", "known_issue"], lv)


def sentences(folder, cfg):
    _, _, sm = build(folder, cfg)
    return [s.text for s in sm["inventory"].reading.sentences], sm["inventory"].reading


SRC = "JODI, monthly, government stocks included, latest revised values, not point-in-time"


def test_reading_sentences(full_inv, cfg):
    reading_files(full_inv)
    texts, rd = sentences(full_inv, cfg)
    assert texts == [
        "In the week to 6 Mar 2026 (usable from 11 Mar 2026) US commercial crude oil stocks excluding the SPR were "
        "400,000 thousand barrels, 1,500 below the average of the same week in 2021 to 2025 (401,500).",
        "That difference is at rolling percentile 0.50 against the previous 260 weeks (about 5 years), within the usual "
        "range; against all 2,000 earlier weeks (expanding) it is at 0.40, also within the usual range, so the two "
        "windows agree.",
        "Stocks changed +250 thousand barrels on the week (rolling percentile 0.50 of 259 weeks); in the same week of "
        "the previous 5 years the average change was +129, so this week's change was 121 more than usual (rolling "
        "percentile 0.50 of 258 weeks).",
        "In all, 6 of the 48 rolling percentiles for the 28 US weekly series on 6 Mar 2026 are at or below 0.10 or at "
        "or above 0.90 (listed below).",
        f"Outside the US ({SRC}): OECD Europe crude was 480,000 thousand barrels in January 2026, 3,884 below its "
        "average of the same month in the previous 5 years (rolling percentile 0.50 of 60 months).",
        "OECD Europe has no figure for February 2026 yet (blank: no number for FI, GR).",
        f"Outside the US ({SRC}): OECD Asia Oceania (excluding Israel) crude was 371,000 thousand barrels in February "
        "2026 (latest month, provisional), 85,888 below its average of the same month in the previous 5 years (rolling "
        "percentile 0.05 of 57 months, in the bottom tenth).",
    ]
    assert rd.sentences[0].sources == ("inventory_headline.csv", "inventory_extremity.csv")
    assert rd.sentences[4].sources == ("inventory_extremity.csv", "inventory_levels.csv")
    assert rd.problems == ()


def test_reading_band_phrases_on_the_change(full_inv, cfg):
    # Max addition (a): a percentile at or beyond a band carries its tenth, everywhere in the reading
    reading_files(full_inv, chp="0.95", csp="0.05", cs="-120.6")
    texts, _ = sentences(full_inv, cfg)
    assert texts[2] == ("Stocks changed +250 thousand barrels on the week (rolling percentile 0.95 of 259 weeks, in "
                        "the top tenth); in the same week of the previous 5 years the average change was +129, so "
                        "this week's change was 121 less than usual (rolling percentile 0.05 of 258 weeks, in the "
                        "bottom tenth).")


def test_reading_positive_and_equal_sides(full_inv, cfg):
    from .conftest import INVENTORY_HEADLINE, INVENTORY_HEADLINE_COLUMNS
    write_rows(full_inv / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS, [{**INVENTORY_HEADLINE, "value": "1500.4"}])
    reading_files(full_inv, dev="1500.4", cs="0.3")
    texts, _ = sentences(full_inv, cfg)
    assert ", 1,500 above the average of the same week" in texts[0]
    assert "so this week's change was about the usual one" in texts[2]
    write_rows(full_inv / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS, [{**INVENTORY_HEADLINE, "value": "-0.3"}])
    reading_files(full_inv, dev="-0.3")
    texts, _ = sentences(full_inv, cfg)
    assert "thousand barrels, at the average of the same week in 2021 to 2025" in texts[0]


def test_reading_missing_file_reads_missing_text(full_inv, cfg):
    reading_files(full_inv)
    (full_inv / "inventory_extremity.csv").unlink()
    texts, rd = sentences(full_inv, cfg)
    r = cfg["summary"]["inventory"]["reading"]
    assert r["missing_change"] in texts and rd.problems


def test_reading_known_issue_note(full_inv, cfg):
    from .conftest import INVENTORY_HEADLINE, INVENTORY_HEADLINE_COLUMNS
    reading_files(full_inv)
    write_rows(full_inv / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS,
               [{**INVENTORY_HEADLINE, "known_issue": "lease_stocks (SYNTHETIC)"}])
    texts, rd = sentences(full_inv, cfg)
    assert texts[-1] == "Note: the headline file labels this week: lease_stocks (SYNTHETIC)."
    assert rd.sentences[-1].values == ("lease_stocks (SYNTHETIC)",)


def test_reading_rendered_and_scanned(full_inv, cfg):
    reading_files(full_inv)
    p, ds, sm = build(full_inv, cfg)
    h = render.render_all(p, ds, cfg, sm)["inventory.html"]
    assert "The reading in plain English" in h and "How to read this" in h and "in the bottom tenth" in h
    assert notes.scan_summaries(sm) == []



# ---------------------------------------------------------------- J4 reviewer round 1

def _head(folder, **kw):
    from .conftest import INVENTORY_HEADLINE, INVENTORY_HEADLINE_COLUMNS
    write_rows(folder / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS, [{**INVENTORY_HEADLINE, **kw}])


def test_jodi_not_used_before_it_was_usable(full_inv, cfg):
    reading_files(full_inv, jodi_avail="2026-03-15")             # downloaded after the page date (12 Mar 2026)
    texts, rd = sentences(full_inv, cfg)
    r = cfg["summary"]["inventory"]["reading"]
    assert r["missing_region"].format(region="OECD Europe") in texts
    assert r["missing_region"].format(region="OECD Asia Oceania (excluding Israel)") in texts
    assert not any("no figure for" in t for t in texts)
    assert any("usable" in pr for pr in rd.problems)
    _, ds, _ = build(full_inv, cfg)
    s = next(x for x in ds["inventory"] if x.kind == "latest")
    assert s.rows == ()


def test_blank_month_after_the_card_date_is_not_quoted(full_inv, cfg):
    reading_files(full_inv)
    texts, _ = sentences(full_inv, cfg)
    assert not any("DE" in t for t in texts)


def test_region_rounding_to_zero_reads_at_its_average(full_inv, cfg):
    reading_files(full_inv, asia_dev="-0.3")
    texts, _ = sentences(full_inv, cfg)
    assert any("crude was 371,000 thousand barrels in February 2026 (latest month, provisional), at its average of the "
               "same month" in t for t in texts)


def test_windows_disagree(full_inv, cfg):
    reading_files(full_inv)
    _head(full_inv, percentile_expanding="0.05")
    texts, _ = sentences(full_inv, cfg)
    assert texts[1].endswith("it is at 0.05, in the bottom tenth, so the two windows disagree on whether this "
                             "week's reading is extreme.")


def test_tenth_none(full_inv, cfg):
    rows = extremity()
    for r in rows:
        if r["window"] == "rolling" and r["data_date"] == AS_OF:
            r["percentile"] = "0.5"
    write_rows(full_inv / "inventory_extremity.csv", INV_EXTREMITY_COLUMNS, rows)
    texts, _ = sentences(full_inv, cfg)
    assert ("In all, none of the 48 rolling percentiles for the 28 US weekly series on 6 Mar 2026 are at or below "
            "0.10 or at or above 0.90.") in texts


def test_headline_file_with_two_rows(full_inv, cfg):
    from .conftest import INVENTORY_HEADLINE, INVENTORY_HEADLINE_COLUMNS
    reading_files(full_inv)
    p, _, sm = build(full_inv, cfg)                 # the card is built from the good file first
    card = next(c for c in p.cards if c.key == "inventory")
    write_rows(full_inv / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS, [INVENTORY_HEADLINE, INVENTORY_HEADLINE])
    rd = summary.inventory_reading(full_inv, cfg, card, sm["inventory"].key_table, sm["inventory"].tenth, TODAY)
    texts = [x.text for x in rd.sentences]
    r = cfg["summary"]["inventory"]["reading"]
    assert r["missing_headline"] in texts and r["missing_rolling"] in texts
    assert any("2 rows, expected 1" in pr for pr in rd.problems)


def test_no_card_date_gives_the_missing_reading(full_inv, cfg):
    reading_files(full_inv)
    rd = summary.inventory_reading(full_inv, cfg, None, None, None, TODAY)
    r = cfg["summary"]["inventory"]["reading"]
    assert [x.text for x in rd.sentences] == [r[k] for k in ("missing_headline", "missing_rolling", "missing_change",
                                                            "missing_tenth")]


def test_region_with_no_level_reads_missing(full_inv, cfg):
    reading_files(full_inv)
    rows = [r for r in extremity() if not r["series_id"].startswith("JODI_OECD_ASIA")]
    write_rows(full_inv / "inventory_extremity.csv", INV_EXTREMITY_COLUMNS, rows)
    texts, _ = sentences(full_inv, cfg)
    assert cfg["summary"]["inventory"]["reading"]["missing_region"].format(
        region="OECD Asia Oceania (excluding Israel)") in texts


def test_missing_headline_file(full_inv, cfg):
    reading_files(full_inv)
    (full_inv / "inventory_headline.csv").unlink()
    _, _, sm = build(full_inv, cfg)
    r = cfg["summary"]["inventory"]["reading"]
    assert r["missing_headline"] in [x.text for x in sm["inventory"].reading.sentences]



# ---------------------------------------------------------------- J4 fresh review

def test_jodi_rows_with_mixed_download_dates(full_inv, cfg):
    # the latest month downloaded after the page date, an earlier one before it: both the reading and the
    # section fall back to the earlier month, and the later blank month is not quoted
    late = {("JODI_OECD_ASIA_OCEANIA_CRUDEOIL", "2026-02-28"): "2026-03-13",
            ("JODI_OECD_EUROPE_CRUDEOIL", "2026-02-28"): "2026-03-13"}
    reading_files(full_inv, avail_by=late)
    texts, _ = sentences(full_inv, cfg)
    assert any("OECD Asia Oceania (excluding Israel) crude was 370,000 thousand barrels in January 2026" in t
               for t in texts)
    assert not any("no figure for February 2026" in t for t in texts)
    _, ds, _ = build(full_inv, cfg)
    s = next(x for x in ds["inventory"] if x.kind == "latest")
    assert {r[s.columns.index("data_date")] for r in s.rows} == {"2026-01-31"}


def test_jodi_row_usable_on_the_page_date_itself(full_inv, cfg):
    reading_files(full_inv, jodi_avail="2026-03-12")              # the page date (TODAY)
    texts, _ = sentences(full_inv, cfg)
    assert any("crude was 371,000 thousand barrels in February 2026" in t for t in texts)
    _, ds, _ = build(full_inv, cfg)
    s = next(x for x in ds["inventory"] if x.kind == "latest")
    assert len(s.rows) == 16


def test_back_dated_jodi_section_says_why_it_is_empty(full_inv, cfg):
    reading_files(full_inv, jodi_avail="2026-03-15")
    _, ds, _ = build(full_inv, cfg)
    s = next(x for x in ds["inventory"] if x.kind == "latest")
    assert s.rows == () and s.empty == ("No rows usable on 12 Mar 2026: inventory_levels.csv gives these rows a later "
                                       "usable-from date.")
