"""H3: "The reading in plain English" and the "How to read this" box on the Details pages
(block h, A140 items 1 and 6). Fixed templates from config [summary.<key>.reading], filled with
values read from the output files; each sentence names its source CSVs; a sentence whose number
is missing reads its fixed "not available" text and the page shows a problem line.

SYNTHETIC files: the h2 folder of test_summary_h2.py plus, here, the positioning percentiles the
change sentences need (managed money's 1 and 26-week changes, open interest's 4-week change).
"""
import html
import re

import pytest

from crude_dashboard.dashboard import build, detail, notes, page, render, summary

from .conftest import (FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS, POSITIONING_HEADLINE,
                       POSITIONING_HEADLINE_COLUMNS, write_rows)
from .test_render_d6 import visible
from .test_summary_h2 import P, TODAY, futures_files, positioning_files

FUTURES = [
    "On 10 Mar 2026 the M1-M6 spread (front month minus sixth month, COK26 minus COM26) was +12.50 $/bbl, which "
    "is 15.00% of the front-month price of 80.00 $/bbl.",
    "Ranked as a share of the front-month price, it is at rolling percentile 0.95 against the previous 1,260 ICE "
    "trading days (about 5 years), in the top tenth.",
    "Against all 1,260 earlier ICE trading days (the expanding window) it is at 0.01, in the bottom tenth, so the "
    "two windows disagree on whether today's reading is extreme.",
    "Measured on rolled contracts, it changed -1.25 $/bbl over 5 ICE trading days since 3 Mar 2026 (rolling "
    "percentile 0.50), +0.50 over 20 days since 10 Feb 2026 (0.05) and +3.00 over 60 days since 15 Dec 2025 (0.50).",
    "In all, 5 of the 23 rolling percentiles for 10 Mar 2026 are at or below 0.10 or at or above 0.90: spread "
    "levels (2 of 5), spread changes (2 of 15) and price changes (1 of 2); they are listed below."]
FUTURES_SOURCES = [("futures_headline.csv", "futures_curve_shape.csv"), ("futures_extremity.csv",),
                   ("futures_extremity.csv",), ("futures_spread_momentum.csv",),
                   ("futures_extremity.csv", "futures_spread_momentum.csv", "futures_curvature.csv",
                    "futures_price_momentum.csv")]
POSITIONING = [
    "On 3 Mar 2026 (usable from 9 Mar 2026) managed money's net position was 6.25% of open interest: a net 100 "
    "contracts out of 2,000,000.",
    "That is at rolling percentile 0.50 against the previous 260 weeks (about 5 years), within the usual range; "
    "against all 400 earlier weeks (expanding) it is at 0.40, also within the usual range, so the two windows agree.",
    "It changed -0.75 percentage points on the week (from 7.00% on 24 Feb 2026; rolling percentile 0.30) and -5.00 "
    "points over 26 weeks (from 11.25% on 2 Sep 2025; rolling percentile 0.07, in the bottom tenth).",
    "Open interest itself moved a lot: -100,000 contracts on the week (rolling percentile 0.02) and -250,000 over 4 "
    "weeks (0.50), to 2,000,000, so raw contract counts move in every trader group; compare the % of open interest "
    "figures instead.",
    "Two other trader groups' net positions are in the top or bottom tenth of their last five years: "
    "producer/merchant at -20.00% of open interest (rolling percentile 0.03) and other reportables at 1.50% "
    "(rolling percentile 1.00).",
    "In all, 6 of the 12 rolling percentiles for 3 Mar 2026 are at or below 0.10 or at or above 0.90; 2 of them are "
    "open interest or raw contract counts, which move with open interest (listed below)."]
P_SOURCES = [("positioning_headline.csv", "positioning_futonly_weekly.csv")] * 2 + \
            [("positioning_futonly_weekly.csv", "positioning_futonly_percentiles.csv")] * 3 + \
            [("positioning_futonly_percentiles.csv",)]
HOWTO = ("A percentile says where a reading sits among earlier readings of the same measure: 0.80 means it is higher "
         "than about 80% of them; at or below 0.10 is the bottom tenth, at or above 0.90 the top tenth.",
         "The sample size is how many earlier readings it is ranked against (for example 1,260 ICE trading days or "
         "260 weeks, about five years); a percentile from a small sample moves more from one reading to the next.")


def add_percentiles(d, rows):
    path = d / "positioning_futonly_percentiles.csv"
    path.write_text(path.read_text() + "".join(
        f"{P},2026-03-09,{m},{h},rolling260,1.5,260,{q},0,\n" for m, h, q in rows))


@pytest.fixture
def h3(processed):
    futures_files(processed)
    positioning_files(processed)
    add_percentiles(processed, [("pct_oi_m_money_net", "1", "0.3"), ("pct_oi_m_money_net", "26", "0.07"),
                                ("open_interest", "4", "0.5")])
    return processed


def reading(folder, cfg, key):
    p = page.build_page(folder, cfg, TODAY)
    return summary.build_summaries(folder, cfg, p)[key].reading


# --- today's sentences ----------------------------------------------------------------

def test_futures_sentences(h3, cfg):
    r = reading(h3, cfg, "futures")
    assert [s.text for s in r.sentences] == FUTURES
    assert [s.sources for s in r.sentences] == FUTURES_SOURCES
    assert r.title == "The reading in plain English" and r.problems == ()


def test_positioning_sentences(h3, cfg):
    r = reading(h3, cfg, "positioning")
    assert [s.text for s in r.sentences] == POSITIONING
    assert [s.sources for s in r.sentences] == P_SOURCES
    assert r.problems == ()


def test_between_four_and_six_sentences(h3, cfg):
    for key in ("futures", "positioning"):
        assert 4 <= len(reading(h3, cfg, key).sentences) <= 6


# --- the variants ---------------------------------------------------------------------

def test_expanding_since_date_when_the_count_matches(h3, cfg):
    """"since <first date>" only when n_prior equals the earlier rows in the file (so the date is exact)."""
    path = h3 / "futures_extremity.csv"
    path.write_text(path.read_text().replace("2026-03-10,M1-M6,expanding,15.0,1260,", "2026-03-10,M1-M6,expanding,15.0,1,"))
    assert reading(h3, cfg, "futures").sentences[2].text.startswith(
        "Against all 1 earlier ICE trading days since 9 Mar 2026 (the expanding window) it is at 0.01,")


def test_windows_agree(h3, cfg):
    path = h3 / "futures_extremity.csv"
    path.write_text(path.read_text().replace("2026-03-10,M1-M6,expanding,15.0,1260,0.01,",
                                             "2026-03-10,M1-M6,expanding,15.0,1260,0.97,"))
    assert reading(h3, cfg, "futures").sentences[2].text == (
        "Against all 1,260 earlier ICE trading days (the expanding window) it is at 0.97, also in the top tenth, "
        "so the two windows agree.")


def test_positioning_windows_disagree(h3, cfg):
    write_rows(h3 / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "percentile_expanding": "0.05"}])
    assert reading(h3, cfg, "positioning").sentences[1].text.endswith(
        "against all 400 earlier weeks (expanding) it is at 0.05, in the bottom tenth, so the two windows disagree "
        "on whether this week's reading is extreme.")


def test_open_interest_within_the_usual_range(h3, cfg):
    path = h3 / "positioning_futonly_percentiles.csv"
    path.write_text(path.read_text().replace(f"{P},2026-03-09,open_interest,1,rolling260,-150000.0,260,0.02,",
                                             f"{P},2026-03-09,open_interest,1,rolling260,-150000.0,260,0.4,"))
    assert reading(h3, cfg, "positioning").sentences[3].text == (
        "Open interest changed -100,000 contracts on the week (rolling percentile 0.40) and -250,000 over 4 weeks "
        "(0.50), to 2,000,000, within the usual range.")


@pytest.mark.parametrize("pcts, start", [
    ({"prod_merc": "0.5", "other_rept": "0.5"}, "No other trader group's net position is in the top or bottom tenth "
                                                "of its last five years."),
    ({"other_rept": "0.5"}, "One other trader group's net position is in the top or bottom tenth of its last five "
                            "years: producer/merchant at -20.00% of open interest (rolling percentile 0.03).")])
def test_other_groups_counts(h3, cfg, pcts, start):
    path = h3 / "positioning_futonly_percentiles.csv"
    text = path.read_text()
    old = {"prod_merc": "0.03", "other_rept": "1.0"}
    for g, q in pcts.items():
        text = text.replace(f"{P},2026-03-09,pct_oi_{g}_net,0,rolling260,1.5,260,{old[g]},",
                            f"{P},2026-03-09,pct_oi_{g}_net,0,rolling260,1.5,260,{q},")
    path.write_text(text)
    assert reading(h3, cfg, "positioning").sentences[4].text == start


def test_no_measure_at_a_band(h3, cfg):
    for name in ("futures_extremity.csv", "futures_spread_momentum.csv", "futures_curvature.csv",
                 "futures_price_momentum.csv"):
        path = h3 / name
        lines = path.read_text().splitlines()
        path.write_text("\n".join([lines[0]] + [re.sub(r",0\.(9|95|8957|9043|05|0951|1049)(?=,)", ",0.5", x)
                                                for x in lines[1:]]) + "\n")
    s = reading(h3, cfg, "futures").sentences[4].text
    assert s == "In all, none of the 23 rolling percentiles for 10 Mar 2026 are at or below 0.10 or at or above 0.90."


def test_roll_and_known_issue_note(h3, cfg):
    write_rows(h3 / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "rolled_near": "COJ26", "rolled_far": "COQ26"}])
    path = h3 / "futures_curve_shape.csv"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(x + "SYNTHETIC label" if x.startswith("2026-03-10,M1-M6,") else x for x in lines) + "\n")
    r = reading(h3, cfg, "futures")
    assert len(r.sentences) == 6
    assert r.sentences[5].text == ("Note: around a roll the value uses COK26 minus COQ26 and the changes use COJ26 "
                                   "minus COQ26; the curve file labels this row: SYNTHETIC label.")
    assert r.sentences[5].sources == ("futures_headline.csv", "futures_curve_shape.csv")


# --- missing numbers ------------------------------------------------------------------

def test_missing_momentum_file(h3, cfg):
    (h3 / "futures_spread_momentum.csv").unlink()
    r = reading(h3, cfg, "futures")
    assert r.sentences[3].text == "The 5, 20 and 60-day changes of the M1-M6 spread are not available."
    assert r.sentences[4].text == "The count of rolling percentiles in the top or bottom tenth is not available."
    assert [s.text for s in r.sentences[:3]] == FUTURES[:3]
    assert "Not available: futures_spread_momentum.csv not found." in r.problems


def test_missing_curve_row(h3, cfg):
    path = h3 / "futures_curve_shape.csv"
    path.write_text("\n".join(x for x in path.read_text().splitlines() if not x.startswith("2026-03-10,M1-M6,")) + "\n")
    r = reading(h3, cfg, "futures")
    assert r.sentences[0].text == "The M1-M6 spread and its share of the front-month price are not available."
    assert r.problems == ("Not available: futures_curve_shape.csv has no row for M1-M6 on 2026-03-10.",)


def test_missing_rolling_percentile_also_removes_the_comparison(h3, cfg):
    path = h3 / "futures_extremity.csv"
    path.write_text(path.read_text().replace("2026-03-10,M1-M6,rolling,15.0,1260,0.95,",
                                             "2026-03-10,M1-M6,rolling,15.0,1260,,"))
    r = reading(h3, cfg, "futures")
    assert r.sentences[1].text == "The rolling percentile of the M1-M6 spread is not available."
    assert r.sentences[2].text == "The expanding-window percentile of the M1-M6 spread is not available."
    assert r.problems == ("Not available: futures_extremity.csv percentile is blank or not a number for M1-M6 "
                          "rolling on 2026-03-10.",)


def test_missing_positioning_percentile(h3, cfg):
    path = h3 / "positioning_futonly_percentiles.csv"
    path.write_text("\n".join(x for x in path.read_text().splitlines()
                              if not x.startswith(f"{P},2026-03-09,pct_oi_m_money_net,26,")) + "\n")
    r = reading(h3, cfg, "positioning")
    assert r.sentences[2].text == ("The 1-week and 26-week changes of managed money's net position are not "
                                   "available.")
    assert r.problems == ("Not available: positioning_futonly_percentiles.csv has no row for pct_oi_m_money_net "
                          "horizon 26 on 2026-03-03.",)
    assert [s.text for s in r.sentences[3:5]] == POSITIONING[3:5]


def test_failed_weeks_ago_check_makes_the_change_sentence_not_available(h3, cfg):
    positioning_files(h3, chg_offset=1e-6)
    add_percentiles(h3, [("pct_oi_m_money_net", "1", "0.3"), ("pct_oi_m_money_net", "26", "0.07"),
                         ("open_interest", "4", "0.5")])
    r = reading(h3, cfg, "positioning")
    assert r.sentences[2].text.endswith("are not available.")
    assert any(p.startswith("Not available: Managed money 1 week ago:") for p in r.problems)


def test_no_card_date(tmp_path, cfg):
    empty = tmp_path / "p"
    empty.mkdir()
    for key, n in (("futures", 5), ("positioning", 6)):
        r = reading(empty, cfg, key)
        assert len(r.sentences) == n and all(s.text.endswith("not available.") for s in r.sentences)
        assert r.problems == (f"Not available: the {key} card has no as-of date.",)


# --- on the page ----------------------------------------------------------------------

def pages(folder, cfg):
    p = page.build_page(folder, cfg, TODAY)
    ds = detail.build_details(folder, cfg, p)
    return render.render_all(p, ds, cfg, summary.build_summaries(folder, cfg, p))


def test_page_order_reading_howto_table_list_closed(h3, cfg):
    out = pages(h3, cfg)
    for key in ("futures", "positioning"):
        doc = out[f"{key}.html"]
        order = [doc.index(x) for x in ("<h1>", '<section class="reading">', '<section class="howto">',
                                        '<section class="key-table">', '<section class="tenth">',
                                        '<details class="section">', "<footer")]
        assert order == sorted(order)


def test_page_shows_each_sentence_with_its_sources(h3, cfg):
    doc = pages(h3, cfg)["futures.html"]
    part = doc.split('<section class="reading">')[1].split("</section>")[0]
    items = re.findall(r"<li>(.*?)</li>", part, re.S)
    assert len(items) == 5
    for item, text, src in zip(items, FUTURES, FUTURES_SOURCES):
        assert item.startswith(html.escape(text) + " ")
        assert f'<span class="source">Source: {", ".join(src)}</span>' in item


def test_page_howto_box(h3, cfg):
    doc = pages(h3, cfg)["positioning.html"]
    part = doc.split('<section class="howto">')[1].split("</section>")[0]
    assert "<h2>How to read this</h2>" in part
    assert [html.unescape(x) for x in re.findall(r"<p>(.*?)</p>", part)] == list(HOWTO)


def test_page_shows_reading_problems(h3, cfg):
    (h3 / "futures_spread_momentum.csv").unlink()
    part = pages(h3, cfg)["futures.html"].split('<section class="reading">')[1].split("</section>")[0]
    assert '<p class="problem">Not available: futures_spread_momentum.csv not found.</p>' in part


def test_index_unchanged_and_no_script(h3, tmp_path, cfg):
    out = tmp_path / "dash"
    assert build.main(["--processed", str(h3), "--out", str(out), "--today", "2026-03-12"]) == 0
    p = page.build_page(h3, cfg, TODAY)
    assert (out / "index.html").read_text() == render.index_html(p, cfg)
    for name in ("futures.html", "positioning.html"):
        doc = (out / name).read_text()
        assert '<section class="reading">' in doc and "<script" not in doc


# --- the word scan --------------------------------------------------------------------

def test_reading_scan_clean(h3, cfg):
    p = page.build_page(h3, cfg, TODAY)
    assert notes.scan_summaries(summary.build_summaries(h3, cfg, p)) == []


@pytest.mark.parametrize("key, field", [("futures", "headline"), ("futures", "disagree"), ("positioning", "oi_moved"),
                                        ("positioning", "missing_change")])
def test_templates_are_scanned(h3, cfg, key, field):
    if field == "missing_change":
        (h3 / "positioning_futonly_percentiles.csv").unlink()
    cfg["summary"][key]["reading"][field] = "A bullish " + cfg["summary"][key]["reading"][field]
    p = page.build_page(h3, cfg, TODAY)
    assert any("bullish" in h.lower() for h in notes.scan_summaries(summary.build_summaries(h3, cfg, p)))


def test_howto_and_titles_are_scanned(h3, cfg):
    cfg["summary"]["howto"][0] = "Percentiles predict."
    cfg["summary"]["reading_title"] = "The bearish reading"
    p = page.build_page(h3, cfg, TODAY)
    hits = notes.scan_summaries(summary.build_summaries(h3, cfg, p))
    assert any("predict" in h for h in hits) and any("bear" in h for h in hits)


def test_indicator_text_in_a_sentence_is_masked(h3, cfg):
    path = h3 / "futures_curve_shape.csv"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(x + "bullish label" if x.startswith("2026-03-10,M1-M6,") else x for x in lines) + "\n")
    p = page.build_page(h3, cfg, TODAY)
    s = summary.build_summaries(h3, cfg, p)
    assert "bullish label" in s["futures"].reading.sentences[5].text
    assert notes.scan_summaries(s) == []


# --- round 2 (reviewer): status note, inclusive bands, the 4-week branch, nan, two headline rows ----

def test_status_other_than_ok_is_noted(h3, cfg):
    write_rows(h3 / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "status": "data missing", "value": "", "percentile": "", "flag": "",
                 "percentile_rolling": "", "percentile_expanding": "", "change_since_last_period": ""}])
    r = reading(h3, cfg, "futures")
    assert r.sentences[0].text == "The M1-M6 spread and its share of the front-month price are not available."
    assert r.sentences[-1].text == "Note: the headline file's status is data missing."
    assert "Not available: futures_headline.csv value is blank or not a number for M1-M6 on 2026-03-10." in r.problems


def set_pct(d, measure, h, q):
    path = d / "positioning_futonly_percentiles.csv"
    text, n = re.subn(rf"^({P},2026-03-09,{measure},{h},rolling260,[^,]*,260,)[^,]*,", rf"\g<1>{q},",
                      path.read_text(), flags=re.M)
    assert n == 1, (measure, h)
    path.write_text(text)


def test_bands_are_inclusive_in_the_sentences(h3, cfg):
    set_pct(h3, "pct_oi_m_money_net", "26", "0.1")
    set_pct(h3, "pct_oi_swap_net", "0", "0.9")
    set_pct(h3, "open_interest", "1", "0.4")
    set_pct(h3, "open_interest", "4", "0.1")
    s = [x.text for x in reading(h3, cfg, "positioning").sentences]
    assert s[2].endswith("(from 11.25% on 2 Sep 2025; rolling percentile 0.10, in the bottom tenth).")
    assert s[3].startswith("Open interest itself moved a lot: -100,000 contracts on the week (rolling percentile "
                           "0.40) and -250,000 over 4 weeks (0.10),")
    assert s[4] == ("Three other trader groups' net positions are in the top or bottom tenth of their last five years: "
                    "producer/merchant at -20.00% of open interest (rolling percentile 0.03), swap dealers at 12.00% "
                    "(rolling percentile 0.90) and other reportables at 1.50% (rolling percentile 1.00).")


def test_rolling_percentile_exactly_at_a_band(h3, cfg):
    path = h3 / "futures_extremity.csv"
    path.write_text(path.read_text().replace("2026-03-10,M1-M6,rolling,15.0,1260,0.95,",
                                             "2026-03-10,M1-M6,rolling,15.0,1260,0.9,"))
    assert reading(h3, cfg, "futures").sentences[1].text.endswith("at rolling percentile 0.90 against the previous "
                                                                  "1,260 ICE trading days (about 5 years), in the top "
                                                                  "tenth.")


def test_nan_percentile_is_not_available(h3, cfg):
    set_pct(h3, "pct_oi_m_money_net", "1", "nan")
    r = reading(h3, cfg, "positioning")
    assert r.sentences[2].text.endswith("are not available.")
    assert ("Not available: positioning_futonly_percentiles.csv percentile is blank or not a number for "
            "pct_oi_m_money_net horizon 1 on 2026-03-03.") in r.problems


def test_nan_in_the_key_table_is_not_available(h3, cfg):
    set_pct(h3, "pct_oi_swap_net", "0", "nan")
    p = page.build_page(h3, cfg, TODAY)
    t = summary.build_summaries(h3, cfg, p)["positioning"].key_table
    assert t.rows[1][-1] == "not available"


def test_two_headline_rows(h3, cfg):
    """The card is then not available (model.py), so every sentence reads its missing text; nothing is
    taken from either row."""
    write_rows(h3 / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS, [POSITIONING_HEADLINE] * 2)
    r = reading(h3, cfg, "positioning")
    assert all(x.text.endswith("not available.") for x in r.sentences) and len(r.sentences) == 6
    assert r.problems == ("Not available: the positioning card has no as-of date.",)


def test_source_label_is_scanned(h3, cfg):
    cfg["summary"]["source_label"] = "Bullish source"
    p = page.build_page(h3, cfg, TODAY)
    assert any("Bull" in h for h in notes.scan_summaries(summary.build_summaries(h3, cfg, p)))


def test_positioning_known_issue_is_a_seventh_note(h3, cfg):
    """Max, 21 Nov 2026: a known issue on the positioning headline row adds a 7th "Note:" sentence."""
    write_rows(h3 / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "known_issue": "SYNTHETIC label"}])
    r = reading(h3, cfg, "positioning")
    assert [x.text for x in r.sentences[:6]] == POSITIONING
    assert len(r.sentences) == 7
    assert r.sentences[6].text == "Note: the headline file labels this week: SYNTHETIC label."
    assert r.sentences[6].sources == ("positioning_headline.csv",)


def test_positioning_known_issue_text_is_masked(h3, cfg):
    write_rows(h3 / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "known_issue": "bullish label"}])
    p = page.build_page(h3, cfg, TODAY)
    s = summary.build_summaries(h3, cfg, p)
    assert "bullish label" in s["positioning"].reading.sentences[6].text
    assert notes.scan_summaries(s) == []


def test_other_groups_sentence_adds_only_its_own_problems(h3, cfg):
    """Every weeks-ago check fails (Producer/merchant included) and the swap row's percentile is missing:
    the other-groups sentence adds the swap problem, not the other rows' weeks-ago problems."""
    positioning_files(h3, chg_offset=1e-6)
    add_percentiles(h3, [("pct_oi_m_money_net", "1", "0.3"), ("pct_oi_m_money_net", "26", "0.07"),
                         ("open_interest", "4", "0.5")])
    path = h3 / "positioning_futonly_percentiles.csv"
    path.write_text("\n".join(x for x in path.read_text().splitlines()
                              if not x.startswith(f"{P},2026-03-09,pct_oi_swap_net,0,rolling260")) + "\n")
    r = reading(h3, cfg, "positioning")
    assert r.sentences[4].text == "The other trader groups' positions in their history are not available."
    assert ("Not available: positioning_futonly_percentiles.csv has no row for pct_oi_swap_net on 2026-03-03."
            in r.problems)
    assert not any(p.startswith("Not available: Producer/merchant") for p in r.problems)


def test_since_dropped_when_the_first_date_is_not_a_date(h3, cfg, tmp_path):
    path = h3 / "futures_extremity.csv"
    text = path.read_text().replace("2026-03-09,M1-M6,expanding,", "2026-02-30,M1-M6,expanding,")
    path.write_text(text.replace("2026-03-10,M1-M6,expanding,15.0,1260,", "2026-03-10,M1-M6,expanding,15.0,1,"))
    assert reading(h3, cfg, "futures").sentences[2].text.startswith(
        "Against all 1 earlier ICE trading days (the expanding window) it is at 0.01,")
    assert build.main(["--processed", str(h3), "--out", str(tmp_path / "d"), "--today", "2026-03-12"]) == 0
