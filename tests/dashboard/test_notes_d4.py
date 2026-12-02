"""D4: one-line notes from fixed templates, the evidence status, and the word scan (A118).

SYNTHETIC files from conftest.py: futures +12.5 $/bbl at rolling percentile 0.95 (high),
5-day change -1.25, data 10 Mar 2026 usable 11 Mar; positioning 6.25% of OI at 0.5 (none),
change -0.75 pp, data 3 Mar usable 9 Mar.
"""
from datetime import date

import pytest

from crude_dashboard.dashboard import model, notes, page

from .conftest import (ASSESSMENT_COLUMNS, FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS, POSITIONING_HEADLINE,
                       POSITIONING_HEADLINE_COLUMNS, assessment_rows, write_rows)

TODAY = date(2026, 3, 12)
FUT = ("The M1-M6 spread is +12.50 $/bbl; as a share of the front-month price it is in the top tenth of the last "
       "five years (rolling percentile 0.95); it changed -1.25 $/bbl over 5 ICE trading days.")
POS = ("Managed money's net position is 6.25% of open interest, within the usual range of the last 260 weeks "
       "(rolling percentile 0.50); it changed -0.75 percentage points on the week.")


def build(processed, cfg, today=TODAY):
    return page.build_page(processed, cfg, today)


def card(p, key):
    return {c.key: c for c in p.cards}[key]


def set_futures(processed, **kw):
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS, [{**FUTURES_HEADLINE, **kw}])


def set_positioning(processed, **kw):
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS, [{**POSITIONING_HEADLINE, **kw}])


# --- notes -------------------------------------------------------------------------

def test_notes_current(processed, cfg):
    p = build(processed, cfg)
    assert card(p, "futures").note == FUT
    assert card(p, "positioning").note == POS


def test_stale_prefix(processed, cfg):
    p = build(processed, cfg, date(2026, 3, 16))
    assert card(p, "futures").note == "Data from 10 Mar 2026 (stale). " + FUT
    assert card(p, "positioning").note == POS


def test_low_phrase(processed, cfg):
    set_positioning(processed, percentile="0.05", flag="low")
    assert card(build(processed, cfg), "positioning").note == POS.replace(
        "within the usual range", "in the bottom tenth").replace("0.50", "0.05")


def test_no_percentile(processed, cfg):
    set_futures(processed, percentile="", flag="")
    assert card(build(processed, cfg), "futures").note == (
        "The M1-M6 spread is +12.50 $/bbl; as a share of the front-month price it is with no percentile yet; "
        "it changed -1.25 $/bbl over 5 ICE trading days.")


def test_flag_not_available(processed, cfg):
    set_futures(processed, percentile="0.85", flag="high")  # fails the D3 check
    assert card(build(processed, cfg), "futures").note == (
        "The M1-M6 spread is +12.50 $/bbl; as a share of the front-month price it is with its flag not available "
        "(see the card); it changed -1.25 $/bbl over 5 ICE trading days.")


def test_no_change(processed, cfg):
    set_positioning(processed, change_since_last_period="")
    assert card(build(processed, cfg), "positioning").note == POS.replace(
        "it changed -0.75 percentage points on the week", "no change is available")


def test_missing_file_note(processed, cfg):
    (processed / "positioning_headline.csv").unlink()
    assert card(build(processed, cfg), "positioning").note == "Not available: positioning_headline.csv not found."


def test_missing_column_note(processed, cfg):
    write_rows(processed / "futures_headline.csv", [c for c in FUTURES_HEADLINE_COLUMNS if c != "value"],
               [{k: v for k, v in FUTURES_HEADLINE.items() if k != "value"}])
    assert card(build(processed, cfg), "futures").note == "Not available: futures_headline.csv has no column value."


def test_data_missing_note(processed, cfg):
    set_futures(processed, value="", percentile="", flag="", status="data missing")
    assert card(build(processed, cfg), "futures").note == \
        "M1-M6 spread: data missing on 2026-03-10 (status in futures_headline.csv)."


def test_placeholders_have_no_note(processed, cfg):
    assert all(c.note is None and c.evidence is None for c in build(processed, cfg).cards if not c.built)


def test_templates_come_from_config(processed, cfg):
    cfg["notes"]["phrase_high"] = "SYNTHETIC phrase"
    cfg["notes"]["futures"]["change"] = "SYNTHETIC change {change}"
    assert card(build(processed, cfg), "futures").note == (
        "The M1-M6 spread is +12.50 $/bbl; as a share of the front-month price it is SYNTHETIC phrase of the last "
        "five years (rolling percentile 0.95); SYNTHETIC change -1.25.")


# --- evidence status ---------------------------------------------------------------

def test_evidence_status_from_the_files(processed, cfg):
    p = build(processed, cfg)
    assert card(p, "futures").evidence == "no evidence: H1 not supported"
    assert card(p, "positioning").evidence == "not tested for prediction"


def test_futures_evidence_follows_the_file(processed, cfg):
    rows = assessment_rows()
    rows[2] = {**rows[2], "reading": "SYNTHETIC reading", "items": "SYNTHETIC items"}
    write_rows(processed / "futures_assessments.csv", ASSESSMENT_COLUMNS, rows)
    assert card(build(processed, cfg), "futures").evidence == "SYNTHETIC reading: SYNTHETIC items"


def test_futures_evidence_missing_row(processed, cfg):
    write_rows(processed / "futures_assessments.csv", ASSESSMENT_COLUMNS, assessment_rows()[:2])
    c = card(build(processed, cfg), "futures")
    assert c.evidence == model.NOT_AVAILABLE
    assert "Not available: futures_assessments.csv has no directional row for 2026-03-10." in c.problems


def test_positioning_evidence_blank(processed, cfg):
    set_positioning(processed, prediction="")
    assert card(build(processed, cfg), "positioning").evidence == model.NOT_AVAILABLE


# --- word scan on the page's own text (P7, P8, P10; A118) --------------------------

def test_word_scan_clean(processed, cfg):
    for today in (TODAY, date(2026, 3, 16)):
        assert notes.scan(build(processed, cfg, today), cfg) == []


def test_word_scan_catches_a_direction_word_in_a_template(processed, cfg):
    cfg["notes"]["phrase_high"] = "bullish"
    hits = notes.scan(build(processed, cfg), cfg)
    assert hits and all("bullish" in h for h in hits)


def test_word_scan_catches_page_labels(processed, cfg):
    cfg["futures"]["headline_label"] = "M1-M6 spread, a tightening market"
    assert notes.scan(build(processed, cfg), cfg) != []


def test_indicator_written_values_are_exempt(processed, cfg):
    """P8: the curve state reading is the indicator's own word, shown in the strip."""
    rows = assessment_rows()
    rows[0] = {**rows[0], "reading": "tightening"}
    write_rows(processed / "futures_assessments.csv", ASSESSMENT_COLUMNS,
               assessment_rows("2026-03-09", "2026-03-10", curve="loosening") + rows)
    p = build(processed, cfg)
    assert "Futures curve state: loosening on 9 Mar 2026, tightening on 10 Mar 2026." in [c.text for c in p.changes]
    assert notes.scan(p, cfg) == []


def test_exemption_is_only_the_exact_string(processed, cfg):
    """P10: the positioning evidence status is exempt only as the file's exact value."""
    assert notes.scan(build(processed, cfg), cfg) == []
    cfg["positioning"]["headline_label"] = "not tested for prediction"  # the same words, page-written
    assert notes.scan(build(processed, cfg), cfg) != []


def test_direction_pattern_is_the_a111_list():
    for word in ("bullish", "Bearish", "buy", "sell", "neutral", "direction", "upside", "downside", "signal",
                 "predict", "forecast", "expect", "tighten", "loosen", "crowd", "overbought", "oversold",
                 "go long", "go short", "squeeze", "contrarian", "rally", "rise", "falls", "risk-on", "risk off",
                 "bias", "capitulation", "reversal", "stretched", "cover"):
        assert notes.DIRECTION.search(word), word
    for word in ("m_money_long", "high", "low", "none", "stale", "current", "usual range", "top tenth"):
        assert not notes.DIRECTION.search(word), word


def test_positioning_evidence_other_than_the_exempt_string_is_scanned(processed, cfg):
    set_positioning(processed, prediction="expected to rise")
    hits = notes.scan(build(processed, cfg), cfg)
    assert any("positioning evidence" in h for h in hits)
    assert cfg["scan"]["exempt"][0] == "not tested for prediction"
    assert cfg["scan"]["exempt"][1:3] == cfg["footer"]["sentences"][:2]  # the footer's first two sentences (D6)
    assert cfg["scan"]["exempt"][3:] == cfg["footer"]["pages"]["index.html"][:1]  # I6.1's footer sentence (A152 Q1)


# --- round 2: every template for every state, both indicators ----------------------

F_TAIL = "; it changed -1.25 $/bbl over 5 ICE trading days."
P_TAIL = "; it changed -0.75 percentage points on the week."
F_RANK = "The M1-M6 spread is +12.50 $/bbl; as a share of the front-month price it is "
P_RANK = "Managed money's net position is 6.25% of open interest, "

NOTE_CASES = [
    # (key, headline overrides, today, expected note)
    ("futures", {}, TODAY, FUT),
    ("futures", {"percentile": "0.05", "flag": "low"}, TODAY,
     F_RANK + "in the bottom tenth of the last five years (rolling percentile 0.05)" + F_TAIL),
    ("futures", {"percentile": "0.5", "flag": ""}, TODAY,
     F_RANK + "within the usual range of the last five years (rolling percentile 0.50)" + F_TAIL),
    ("futures", {"percentile": "", "flag": ""}, TODAY, F_RANK + "with no percentile yet" + F_TAIL),
    ("futures", {"percentile": "0.85", "flag": "high"}, TODAY,
     F_RANK + "with its flag not available (see the card)" + F_TAIL),
    ("futures", {"change_since_last_period": ""}, TODAY,
     F_RANK + "in the top tenth of the last five years (rolling percentile 0.95); no change is available."),
    ("futures", {}, date(2026, 3, 16), "Data from 10 Mar 2026 (stale). " + FUT),
    ("futures", {"value": "", "percentile": "", "flag": "", "status": "data missing"}, TODAY,
     "M1-M6 spread: data missing on 2026-03-10 (status in futures_headline.csv)."),
    ("positioning", {"percentile": "0.95", "flag": "high"}, TODAY,
     P_RANK + "in the top tenth of the last 260 weeks (rolling percentile 0.95)" + P_TAIL),
    ("positioning", {"percentile": "0.05", "flag": "low"}, TODAY,
     P_RANK + "in the bottom tenth of the last 260 weeks (rolling percentile 0.05)" + P_TAIL),
    ("positioning", {}, TODAY, POS),
    ("positioning", {"percentile": "", "flag": ""}, TODAY, P_RANK + "with no percentile yet" + P_TAIL),
    ("positioning", {"flag": "high"}, TODAY, P_RANK + "with its flag not available (see the card)" + P_TAIL),
    ("positioning", {"change_since_last_period": ""}, TODAY,
     P_RANK + "within the usual range of the last 260 weeks (rolling percentile 0.50); no change is available."),
    ("positioning", {}, date(2026, 3, 18), "Data from 3 Mar 2026 (stale). " + POS),
    ("positioning", {"value": "", "percentile": "", "flag": "", "status": "data missing"}, TODAY,
     "Managed-money net position: data missing on 2026-03-03 (status in positioning_headline.csv)."),
]


@pytest.mark.parametrize("key, overrides, today, expected", NOTE_CASES)
def test_every_note_state(processed, cfg, key, overrides, today, expected):
    (set_futures if key == "futures" else set_positioning)(processed, **overrides)
    assert card(build(processed, cfg, today), key).note == expected


@pytest.mark.parametrize("key, name, cols, row", [
    ("futures", "futures_headline.csv", FUTURES_HEADLINE_COLUMNS, FUTURES_HEADLINE),
    ("positioning", "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS, POSITIONING_HEADLINE)])
def test_missing_file_and_column_notes_both_indicators(processed, cfg, key, name, cols, row):
    write_rows(processed / name, [c for c in cols if c != "value"], [{k: v for k, v in row.items() if k != "value"}])
    assert card(build(processed, cfg), key).note == f"Not available: {name} has no column value."
    (processed / name).unlink()
    assert card(build(processed, cfg), key).note == f"Not available: {name} not found."


# --- round 2: a rounded number never crosses a flag bound --------------------------

@pytest.mark.parametrize("pct, flag, shown", [
    ("0.8996", "", "0.8996"), ("0.1004", "", "0.1004"), ("0.89999", "", "0.89999"), ("0.90", "high", "0.90"),
    ("0.904", "high", "0.90"), ("0.10", "low", "0.10"), ("0.5", "", "0.50"), ("0.9374761294016039", "high", "0.94"),
])
def test_percentile_display_stays_on_the_flag_side(processed, cfg, pct, flag, shown):
    set_futures(processed, percentile=pct, flag=flag)
    assert f"(rolling percentile {shown})" in card(build(processed, cfg), "futures").note


@pytest.mark.parametrize("change, shown", [("-0.001", "-0.001"), ("0.0004", "+0.0004"), ("0", "+0.00"),
                                           ("2.139999999999999", "+2.14"), ("-1.25", "-1.25")])
def test_change_display_never_shows_a_false_zero(processed, cfg, change, shown):
    set_futures(processed, change_since_last_period=change)
    assert f"it changed {shown} $/bbl" in card(build(processed, cfg), "futures").note


# --- round 2: the positioning change unit is checked, the prediction reason recorded ---

def test_positioning_change_unit_must_be_the_expected_one(processed, cfg):
    set_positioning(processed, change_unit="contracts, change over 1 week")
    c = card(build(processed, cfg), "positioning")
    assert c.change is None and c.change_unit == model.NOT_AVAILABLE
    assert ("Not available: positioning_headline.csv change_unit 'contracts, change over 1 week' is not the unit the "
            "page expects ('percentage points of open interest, change over 1 week').") in c.problems
    assert c.note.endswith("; no change is available.")


def test_blank_prediction_records_the_reason(processed, cfg):
    set_positioning(processed, prediction="")
    assert "Not available: positioning_headline.csv has no prediction." in card(build(processed, cfg),
                                                                               "positioning").problems


# --- round 2: the scan covers every page-written text and exempts only exact strings ---

@pytest.mark.parametrize("path, word, where", [
    (("futures", "short"), "Futures signal", "strip"),
    (("futures", "short"), "Futures signal", "contradictions"),
    (("futures", "window_labels", "rolling"), "rolling, a rally window", "futures window"),
    (("page", "not_built"), "not built yet, expected soon", "options status"),   # inventory is built (I6.1)
    (("notes", "stale_prefix"), "Data from {date} (stale, bearish). ", "futures note"),
    (("futures", "name"), "Brent futures, bullish view", "futures name"),
    (("notes", "futures", "change"), "it changed {change}, expect more", "futures note"),
])
def test_scan_covers_each_page_text_source(processed, cfg, path, word, where):
    node = cfg
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = word
    hits = notes.scan(build(processed, cfg, date(2026, 3, 16)), cfg)
    assert any(h.startswith(where) for h in hits), (path, where, hits)


def test_apostrophes_in_a_template_never_mask_page_words(processed, cfg):
    cfg["notes"]["positioning"]["rank"] = "{phrase} of the last 260 bullish weeks, which isn't odd (rolling percentile {pct})"
    hits = notes.scan(build(processed, cfg), cfg)
    assert any(h.startswith("positioning note") and "bullish" in h for h in hits)


def test_a_quoted_page_phrase_in_the_strip_is_scanned(processed, cfg):
    cfg["futures"]["short"] = "Futures 'signal'"
    hits = notes.scan(build(processed, cfg, date(2026, 3, 16)), cfg)
    assert any(h.startswith("strip") and "signal" in h for h in hits)


def test_problem_texts_carry_their_file_values(processed, cfg):
    set_futures(processed, flag="bullish")
    pr = card(build(processed, cfg), "futures").problems[0]
    assert pr == "Not available: futures_headline.csv flag 'bullish' is not high, low or blank."
    assert pr.values == ("'bullish'",)


def test_scan_covers_shared_sources(processed, cfg):
    cfg["contradictions"]["shared"][0]["source"] = "both point to the same direction"
    assert any("contradictions" in h for h in notes.scan(build(processed, cfg), cfg))


def test_scan_covers_secondary_problems(processed, cfg):
    cfg["futures"]["secondary"] = ["signal strength", "relative value"]  # page-written label, no such row
    hits = notes.scan(build(processed, cfg), cfg)
    assert any("secondary" in h and "signal" in h for h in hits)


def test_exempt_words_in_a_page_written_strip_line_are_caught(processed, cfg):
    cfg["futures"]["short"] = "Futures not tested for prediction"
    hits = notes.scan(build(processed, cfg, date(2026, 3, 16)), cfg)
    assert any(h.startswith("strip") for h in hits)


def test_positioning_evidence_is_exempt_only_by_equality(processed, cfg):
    set_positioning(processed, prediction="neutral")  # equals the futures curve state reading
    assert any("positioning evidence" in h for h in notes.scan(build(processed, cfg), cfg))


def test_file_values_quoted_in_problems_are_indicator_text(processed, cfg):
    set_futures(processed, flag="bullish")  # an indicator-written value, quoted in the problem
    p = build(processed, cfg)
    assert "Not available: futures_headline.csv flag 'bullish' is not high, low or blank." in card(p, "futures").problems
    assert notes.scan(p, cfg) == []


def test_header_and_flag_display_are_scanned(processed, cfg):
    texts = [t for _, t, _ in notes.own_text(build(processed, cfg))]
    assert "current" in texts and "none" in texts and "high" in texts


# --- A120: one rounding rule for the card and its note ---------------------------------

@pytest.mark.parametrize("key, value", [("futures", "12.345"), ("positioning", "5.645932232120347"),
                                        ("positioning", "-0.004")])
def test_note_and_card_show_the_same_figure(processed, cfg, key, value):
    """Both use the card's value_format (config), so the note never rounds differently."""
    from crude_dashboard.dashboard import render
    (set_futures if key == "futures" else set_positioning)(processed, value=value)
    p = build(processed, cfg)
    c = card(p, key)
    shown = cfg[key]["value_format"].format(value=c.value)
    assert f" {shown} " in render.card_html(c, cfg) or f">{shown} " in render.card_html(c, cfg)
    assert f"is {shown}" in c.note


def test_one_value_format_drives_both(processed, cfg):
    cfg["positioning"]["value_format"] = "{value:.3f}"
    c = card(build(processed, cfg), "positioning")
    assert c.note.startswith("Managed money's net position is 6.250% of open interest")
