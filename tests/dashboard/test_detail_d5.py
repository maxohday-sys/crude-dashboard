"""D5: detail views, every shown value equal to its source file (D0 plan, A114, A118).

SYNTHETIC files: conftest.py's processed folder plus, here, one small file per detail
section, each with rows on the card's as-of date and on an earlier date, so the tests can
check that only the as-of rows are shown and that every cell is the file's own text.
"""
import os
from datetime import date, datetime

import pandas as pd
import pytest

from crude_dashboard.dashboard import detail, model, notes, page

from .conftest import write_rows

TODAY = date(2026, 3, 12)
F_DATE, P_DATE = "2026-03-10", "2026-03-03"
REPORT = "SYNTHETIC report\nline two, with trailing spaces   \nünïcode ✓\n"
WEEKLY_COLUMNS = ["as_of_date", "available_from", "open_interest", "prod_merc_long", "swap_long", "m_money_long",
                  "m_money_net", "other_rept_long", "nonrept_long", "pct_oi_m_money_net", "base_date_1w",
                  "span_days_1w", "chg_1w_m_money_net", "chg_1w_m_money_long", "chg_52w_open_interest", "known_issue"]


@pytest.fixture
def full(processed, cfg):
    """Write a SYNTHETIC file for every detail section the config lists."""
    d = processed
    write_rows(d / "inventory_series.csv", ["id", "region"], [{"id": "WCESTUS1", "region": "SYNTHETIC"}])   # I6.1
    write_rows(d / "inventory_levels.csv", ["series_id", "data_date"], [{"series_id": "WCESTUS1", "data_date": "x"}])
    write_rows(d / "positioning_futonly_weekly.csv",
               WEEKLY_COLUMNS,
               [{**{c: "9" for c in WEEKLY_COLUMNS}, "as_of_date": "2026-02-24", "known_issue": ""},
                {"as_of_date": P_DATE, "available_from": "2026-03-09", "open_interest": "1000",
                 "prod_merc_long": "300", "swap_long": "100", "m_money_long": "120", "m_money_net": "62.5",
                 "other_rept_long": "30", "nonrept_long": "180", "pct_oi_m_money_net": "6.25",
                 "chg_1w_m_money_net": "22.5", "chg_1w_m_money_long": "30", "chg_52w_open_interest": "",
                 "base_date_1w": "2026-02-24", "span_days_1w": "7", "known_issue": "SYNTHETIC label"}])
    pc = [{"as_of_date": dt, "available_from": "x", "measure": m, "horizon": h, "window": w,
           "value": "1", "n_prior": "200", "percentile": "0.5", "zscore": "0.1", "known_issue": ""}
          for dt in ("2026-02-24", P_DATE) for m in ("m_money_net", "pct_oi_swap_long") for h in ("0", "1")
          for w in ("expanding", "rolling260")]
    write_rows(d / "positioning_futonly_percentiles.csv", list(pc[0]), pc)
    write_rows(d / "positioning_price_summary.csv", ["analysis", "measure", "n"],
               [{"analysis": "forward", "measure": "m_money_net", "n": "817"}])
    write_rows(d / "positioning_price_buckets.csv", ["analysis", "bucket", "n", "note"],
               [{"analysis": "forward", "bucket": "below 0.1", "n": "5", "note": "SYNTHETIC note"}])
    note = "in-sample caveat: SYNTHETIC"
    write_rows(d / "positioning_analogs_summary.csv",
               ["as_of_date", "available_from", "run", "band", "horizon", "status", "pct_level", "pct_change",
                "n_matching_weeks", "n_episodes", "n_eligible", "n_blank_return", "n", "n_nonoverlap", "median_pct",
                "mean_pct", "q25_pct", "q75_pct", "share_positive", "note"],
               [{"as_of_date": P_DATE, "available_from": "2026-03-09", "run": "primary", "band": "0.1",
                 "horizon": "4", "status": "ok", "pct_level": "0.4", "pct_change": "0.6", "n_matching_weeks": "9",
                 "n_episodes": "8", "n_eligible": "8", "n_blank_return": "0", "n": "8", "n_nonoverlap": "8",
                 "median_pct": "1.5", "mean_pct": "1.0", "q25_pct": "-1", "q75_pct": "2", "share_positive": "0.6",
                 "note": note}])
    ep_cols = ["as_of_date", "run", "band", "episode", "first_week", "last_week", "n_weeks", "pct_level",
               "pct_change", "entry_date", "ret_pct_4w", "ret_pct_13w", "ret_pct_26w", "known_issue"]
    write_rows(d / "positioning_analogs_episodes.csv", ep_cols,
               [{c: ("primary" if c == "run" else P_DATE if c == "as_of_date" else "1") for c in ep_cols}])
    for f in model.load_config()["detail"]["futures"]:
        if f["kind"] == "rows" and f["file"] not in ("futures_assessments.csv", "futures_extremity.csv"):
            cols = ["date", "a_column", "known_issue"]
            write_rows(d / f["file"], cols, [{c: (dt if c == "date" else f"{c}@{dt}") for c in cols}
                                             for dt in ("2026-03-09", F_DATE)])
    (d / "futures_assessments_report.txt").write_bytes(REPORT.encode("utf-8"))
    (d / "futures_backtest_report.txt").write_bytes(REPORT.encode("utf-8"))
    (d / "futures_validation_report.txt").write_text("SYNTHETIC validation\n")
    (d / "positioning_readout.md").write_text("SYNTHETIC readout: must never be shown\n")
    return d


def details(full, cfg, today=TODAY):
    p = page.build_page(full, cfg, today)
    return p, detail.build_details(full, cfg, p)


def section(ds, key, title_start):
    return next(s for s in ds[key] if s.title.startswith(title_start))


# --- structure -----------------------------------------------------------------------

def test_sections_follow_the_config(full, cfg):
    _, ds = details(full, cfg)
    assert set(ds) == {"futures", "positioning", "inventory"}   # inventory from I6.1 (A152)
    for key in ds:
        assert [s.title for s in ds[key]] == [x["title"] for x in cfg["detail"][key]]
        assert [s.kind for s in ds[key]] == [x["kind"] for x in cfg["detail"][key]]


def test_positioning_has_the_five_components(full, cfg):
    _, ds = details(full, cfg)
    titles = " | ".join(s.title for s in ds["positioning"])
    for part in ("trader category", "1, 2, 3, 4, 8, 13, 26 and 52 weeks", "Percentiles of every level and change",
                 "Price relationship", "Analog episodes"):
        assert part in titles, part


def test_futures_has_six_groups_three_assessments_and_the_reports(full, cfg):
    _, ds = details(full, cfg)
    titles = [s.title for s in ds["futures"]]
    assert sum(t.startswith("Group ") and " of 6," in t for t in titles) == 6
    a = section(ds, "futures", "Assessments on the as-of day")
    assert [r[a.columns.index("assessment")] for r in a.rows] == ["curve state", "relative value", "directional"]
    assert [s.file for s in ds["futures"] if s.kind == "text"] == ["futures_assessments_report.txt",
                                                                    "futures_backtest_report.txt"]


def test_readout_is_never_shown(full, cfg):
    _, ds = details(full, cfg)
    for key in ds:
        for s in ds[key]:
            assert s.file != "positioning_readout.md"
            assert "readout" not in (s.text or "") and all("readout" not in c for r in s.rows for c in r)


# --- every shown value equals its source --------------------------------------------

def test_record_is_the_as_of_row_as_written(full, cfg):
    _, ds = details(full, cfg)
    s = section(ds, "positioning", "Positions by trader category")
    assert s.columns == ("name", "value")
    assert s.rows == (("as_of_date", P_DATE), ("available_from", "2026-03-09"), ("open_interest", "1000"),
                      ("prod_merc_long", "300"), ("swap_long", "100"), ("m_money_long", "120"),
                      ("m_money_net", "62.5"), ("other_rept_long", "30"), ("nonrept_long", "180"),
                      ("pct_oi_m_money_net", "6.25"), ("known_issue", "SYNTHETIC label"))
    assert s.as_of == P_DATE
    c = section(ds, "positioning", "Changes over")
    assert c.rows == (("base_date_1w", "2026-02-24"), ("span_days_1w", "7"), ("chg_1w_m_money_net", "22.5"),
                      ("chg_1w_m_money_long", "30"), ("chg_52w_open_interest", ""))


def test_rows_are_the_as_of_rows_matching_columns_and_filters(full, cfg):
    _, ds = details(full, cfg)
    s = section(ds, "positioning", "Percentiles of every level")
    assert s.columns == ("as_of_date", "available_from", "measure", "horizon", "window", "value", "n_prior",
                         "percentile", "zscore", "known_issue")
    assert len(s.rows) == 8 and {r[0] for r in s.rows} == {P_DATE}  # every measure, horizon, both windows
    assert {r[4] for r in s.rows} == {"expanding", "rolling260"} and {r[2] for r in s.rows} == {
        "m_money_net", "pct_oi_swap_long"}
    g = section(ds, "futures", "Group 1 of 6")
    assert g.columns == ("date", "a_column", "known_issue")  # every column of the file
    assert g.rows == ((F_DATE, f"a_column@{F_DATE}", f"known_issue@{F_DATE}"),)  # the 9 Mar row is not shown
    assert g.as_of == F_DATE


def test_whole_small_tables(full, cfg):
    _, ds = details(full, cfg)
    s = section(ds, "positioning", "Price relationship: summary")
    assert s.columns == ("analysis", "measure", "n") and s.rows == (("forward", "m_money_net", "817"),)


def test_futures_assessments_rows(full, cfg):
    _, ds = details(full, cfg)
    s = section(ds, "futures", "Assessments on the as-of day")
    assert [r[s.columns.index("assessment")] for r in s.rows] == ["curve state", "relative value", "directional"]
    assert s.rows[2][s.columns.index("note")] == "SYNTHETIC directional note"


def test_reports_are_byte_equal(full, cfg):
    _, ds = details(full, cfg)
    for s in ds["futures"]:
        if s.kind == "text":
            assert s.text.encode("utf-8") == (full / s.file).read_bytes()
            assert s.text == REPORT


def test_link_reads_nothing(full, cfg):
    _, ds = details(full, cfg)
    s = section(ds, "futures", "Validation report")
    assert s.kind == "link" and s.text is None and s.rows == () and s.file == "futures_validation_report.txt"


def test_modification_time_from_the_file(full, cfg):
    _, ds = details(full, cfg)
    for key in ds:
        for s in ds[key]:
            if s.kind == "not_built":   # no file (inventory I3-I5 placeholders, A152)
                assert s.modified is None and s.file == ""
                continue
            want = datetime.fromtimestamp(os.stat(full / s.file).st_mtime).strftime("%Y-%m-%d %H:%M")
            assert s.modified == want, s.title


def test_caveats_exact_from_config(full, cfg):
    _, ds = details(full, cfg)
    for key in ds:
        for s, spec in zip(ds[key], cfg["detail"][key]):
            assert s.caveat == spec.get("caveat"), s.title
    a = section(ds, "positioning", "Analog episodes: summary")
    assert a.caveat == ("In-sample: the band of plus or minus 0.10 was fixed before any outcome was looked at (A42), "
                        "but the 13-week change it matches on had already been compared with forward returns in "
                        "Phase 4 (A47); each row's note gives the indicator's caveat.")
    assert a.rows[0][a.columns.index("note")] == "in-sample caveat: SYNTHETIC"  # the indicator's own caveat


def test_no_rows_on_the_date(full, cfg):
    write_rows(full / "futures_dislocations.csv", ["date", "item"], [])
    _, ds = details(full, cfg)
    s = section(ds, "futures", "Relative-value dislocations")
    assert s.rows == () and s.problem is None and s.empty == "No rows on 10 Mar 2026."


# --- not available -----------------------------------------------------------------

def test_missing_file(full, cfg):
    (full / "futures_backtest_report.txt").unlink()
    (full / "positioning_price_summary.csv").unlink()
    _, ds = details(full, cfg)
    assert section(ds, "futures", "Backtest report").problem == "Not available: futures_backtest_report.txt not found."
    assert section(ds, "positioning", "Price relationship: summary").problem == \
        "Not available: positioning_price_summary.csv not found."


def test_missing_column(full, cfg):
    write_rows(full / "futures_curvature.csv", ["butterfly"], [{"butterfly": "x"}])  # no date column
    _, ds = details(full, cfg)
    assert section(ds, "futures", "Group 4 of 6").problem == "Not available: futures_curvature.csv has no column date."
    cfg["detail"]["positioning"][1]["columns"] = ["open_interest", "no_such_column"]
    _, ds = details(full, cfg)
    assert section(ds, "positioning", "Positions by trader category").problem == \
        "Not available: positioning_futonly_weekly.csv has no column no_such_column."


def test_date_sections_need_the_card_date(full, cfg):
    (full / "positioning_headline.csv").unlink()
    _, ds = details(full, cfg)
    s = section(ds, "positioning", "Positions by trader category")
    assert s.problem == "Not available: the positioning card has no as-of date." and s.rows == ()
    assert section(ds, "positioning", "Price relationship: summary").problem is None  # no date needed


def test_record_needs_exactly_one_row(full, cfg):
    write_rows(full / "positioning_futonly_weekly.csv", WEEKLY_COLUMNS, [])
    _, ds = details(full, cfg)
    assert section(ds, "positioning", "Positions by trader category").problem == \
        "Not available: positioning_futonly_weekly.csv has 0 rows for 2026-03-03, expected 1."


# --- word scan on titles, caveats and texts the page writes ---------------------------

def test_detail_scan_clean(full, cfg):
    _, ds = details(full, cfg)
    assert notes.scan_details(ds) == []


@pytest.mark.parametrize("field, value", [("title", "Signal group 1"), ("caveat", "a bullish caveat")])
def test_detail_scan_covers_titles_and_caveats(full, cfg, field, value):
    cfg["detail"]["futures"][0][field] = value
    _, ds = details(full, cfg)
    assert any(h.startswith("futures detail") for h in notes.scan_details(ds))


def test_detail_values_are_indicator_text(full, cfg):
    """P7: a file value or report shown verbatim is the indicator's text, never scanned."""
    (full / "futures_backtest_report.txt").write_text("signals were not supported; no direction\n")
    _, ds = details(full, cfg)
    assert notes.scan_details(ds) == []


# --- round 2: headline files, every column, unreadable files, the readout guard -------

def test_headline_files_are_shown_whole(full, cfg):
    from .conftest import FUTURES_HEADLINE, POSITIONING_HEADLINE
    _, ds = details(full, cfg)
    p = section(ds, "positioning", "Headline file")
    assert p.rows == tuple(POSITIONING_HEADLINE.items())  # flag_expanding and every other column
    assert ("flag_expanding", "") in p.rows and p.as_of is None
    f = section(ds, "futures", "Headline file")
    assert f.rows == tuple(FUTURES_HEADLINE.items())


def test_every_column_is_shown_where_the_config_says_star(full, cfg):
    _, ds = details(full, cfg)
    for key in ds:
        for s, spec in zip(ds[key], cfg["detail"][key]):
            if spec["kind"] == "rows" and spec["columns"] == ["*"]:
                header = pd.read_csv(full / spec["file"], dtype=str, nrows=0).columns
                assert s.columns == tuple(header), s.title


@pytest.mark.parametrize("content", [b"", b"\xff\xfe\x00bad", b'a,b\n"unclosed,1\n'])
def test_unreadable_files_are_not_available(full, cfg, content):
    (full / "futures_curvature.csv").write_bytes(content)
    (full / "futures_backtest_report.txt").write_bytes(b"\xff\xfe bad utf-8")
    _, ds = details(full, cfg)
    assert section(ds, "futures", "Group 4 of 6").problem == "Not available: futures_curvature.csv could not be read."
    assert section(ds, "futures", "Backtest report").problem == \
        "Not available: futures_backtest_report.txt could not be read."


def test_unreadable_headline_file_is_not_available(processed, cfg):
    (processed / "futures_headline.csv").write_bytes(b"")
    c = {x.key: x for x in page.build_page(processed, cfg, TODAY).cards}["futures"]
    assert c.status_text == "not available"
    assert c.problems == ("Not available: futures_headline.csv could not be read.",)


def test_readout_guard_even_if_configured(full, cfg):
    cfg["detail"]["positioning"].append({"title": "Readout", "kind": "text", "file": "positioning_readout.md"})
    _, ds = details(full, cfg)
    s = section(ds, "positioning", "Readout")
    assert s.text is None and s.problem == "Not available: positioning_readout.md is not shown (A112)."


def test_sections_carry_their_date(full, cfg):
    _, ds = details(full, cfg)
    assert section(ds, "positioning", "Percentiles of every level").as_of == P_DATE
    assert section(ds, "futures", "Group 3 of 6").as_of == F_DATE
    assert section(ds, "positioning", "Price relationship: summary").as_of is None
