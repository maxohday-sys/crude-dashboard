"""D1: the card model, filled only from the indicators' output files (A114, A116, A117).

SYNTHETIC files from conftest.py; real-data tests skip when data/processed/ is absent.
"""
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.dashboard import model

from .conftest import (ASSESSMENT_COLUMNS, FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS, POSITIONING_HEADLINE,
                       POSITIONING_HEADLINE_COLUMNS, assessment_rows, write_rows)


def card(processed, cfg, key):
    return {c.key: c for c in model.build_cards(processed, cfg)}[key]


# --- layout --------------------------------------------------------------------------

def test_eight_slots_built_first_then_placeholders(processed, cfg):
    cards = model.build_cards(processed, cfg)
    assert len(cards) == 8 == cfg["page"]["slots"]
    assert [c.key for c in cards[:3]] == ["futures", "positioning", "inventory"]   # inventory built in I6.1 (A152)
    assert [c.name for c in cards[3:]] == ["Options", "Production", "Refinery runs and products",
                                           "Demand", "Spot price"]
    for c in cards[3:]:
        assert not c.built and c.status_text == "not built"
        assert c.value is None and c.as_of_date is None and c.problems == ()


def test_spot_price_is_a_not_built_placeholder_and_its_files_are_not_read(processed, cfg):
    (processed / "spot_price_daily.csv").write_text("not,a,valid,file\n")
    spot = card(processed, cfg, "spot_price")
    assert spot.name == "Spot price" and not spot.built and spot.status_text == "not built"
    assert spot.sources == ()


def test_too_many_cards_for_the_slots(processed, cfg):
    cfg["page"]["slots"] = 7
    with pytest.raises(ValueError, match="slots"):
        model.build_cards(processed, cfg)


# --- futures card ---------------------------------------------------------------------

def test_futures_card_fields_from_files(processed, cfg):
    c = card(processed, cfg, "futures")
    assert c.built and c.name == "Brent futures curve (ICE, via Bloomberg)"
    assert c.as_of_date == date(2026, 3, 10) and c.available_from == date(2026, 3, 11)
    assert c.status_text == "ok"
    assert c.headline_label == "M1-M6 spread (front month minus sixth month)"  # A123 decision 3
    assert cfg["futures"]["percentile_note"] == "ranked as a share of the front-month price"  # beside the percentile
    assert c.value == 12.5 and c.value_unit == "$/bbl"
    assert c.percentile == 0.95 and c.window == "rolling"
    assert c.window_label == "rolling, last 1,260 ICE trading days, about 5 years"
    assert c.flag == "high"
    assert c.change == -1.25 and c.change_unit == "$/bbl over 5 ICE trading days, rolled M1-M6"
    assert c.change_note is None
    assert c.sources == ("futures_headline.csv", "futures_assessments.csv")
    assert c.problems == ()


def test_futures_secondary_lines_from_the_latest_assessments(processed, cfg):
    c = card(processed, cfg, "futures")
    cs, rv = c.secondary
    assert (cs.label, cs.reading, cs.value, cs.percentile, cs.status) == ("curve state", "neutral", 1.5, 0.5, "ok")
    assert cs.items == "M1-M6, 20-day change +0.50 $/bbl since 2026-02-10"
    assert (rv.label, rv.reading, rv.value, rv.percentile) == ("relative value", "dislocations", 2.0, None)
    assert rv.items == "A unusual: high (pass); B unusual: low (fails liquidity)"
    assert cs.problem is None and rv.problem is None


def test_futures_contracts_note_shown_when_set(processed, cfg):
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "contracts_note": "SYNTHETIC: contracts differ in the window"}])
    assert card(processed, cfg, "futures").change_note == "SYNTHETIC: contracts differ in the window"


def test_futures_assessments_on_another_date_are_not_shown(processed, cfg):
    write_rows(processed / "futures_assessments.csv", ASSESSMENT_COLUMNS, assessment_rows("2026-03-09", "2026-03-10"))
    c = card(processed, cfg, "futures")
    assert c.value == 12.5  # the headline still shows
    for line in c.secondary:
        assert line.reading is None
        assert line.problem == ("Not available: futures_assessments.csv has no curve state row for 2026-03-10."
                                if line.label == "curve state" else
                                "Not available: futures_assessments.csv has no relative value row for 2026-03-10.")


def test_futures_secondary_data_missing_row(processed, cfg):
    rows = assessment_rows()
    rows[0] = {**rows[0], "reading": "", "value": "", "percentile": "", "items": "", "status": "data missing"}
    write_rows(processed / "futures_assessments.csv", ASSESSMENT_COLUMNS, rows)
    cs = card(processed, cfg, "futures").secondary[0]
    assert cs.reading is None and cs.status == "data missing"
    assert cs.problem == "curve state: data missing on 2026-03-10 (status in futures_assessments.csv)."


# --- positioning card -----------------------------------------------------------------

def test_positioning_card_fields_from_file(processed, cfg):
    c = card(processed, cfg, "positioning")
    assert c.built and "managed money" in c.name.lower()
    assert c.name == "Positioning: managed money (ICE Brent COT, futures only)"
    assert c.as_of_date == date(2026, 3, 3) and c.available_from == date(2026, 3, 9)
    assert c.headline_label == "Managed-money net position, % of open interest"
    assert c.value == 6.25 and c.value_unit == "% of open interest"
    assert c.percentile == 0.5 and c.window == "rolling260"
    assert c.window_label == "rolling, last 260 weeks, about 5 years"
    assert c.flag == "none"  # blank flag with a percentile
    assert c.change == -0.75 and c.change_unit == "percentage points of open interest, change over 1 week"
    assert c.secondary == () and c.sources == ("positioning_headline.csv",)
    assert c.status_text == "ok" and c.prediction == "not tested for prediction"
    assert c.problems == ()


# --- flags: blank means "none" only with a percentile (A116) --------------------------

@pytest.mark.parametrize("flag, pct, shown", [
    ("high", "0.95", "high"), ("low", "0.05", "low"), ("", "0.5", "none"),
    ("", "", "not available (no percentile yet)"),
])
def test_flag_display(processed, cfg, flag, pct, shown):
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "flag": flag, "percentile": pct}])
    c = card(processed, cfg, "positioning")
    assert c.flag == shown
    assert c.percentile == (None if pct == "" else float(pct))


def test_unknown_flag_value_is_not_available(processed, cfg):
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "flag": "unusual"}])
    c = card(processed, cfg, "futures")
    assert c.flag == "not available"
    assert "Not available: futures_headline.csv flag 'unusual' is not high, low or blank." in c.problems


def test_unknown_window_is_not_available(processed, cfg):
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "percentile_window": "weekly"}])
    c = card(processed, cfg, "futures")
    assert c.window_label == "not available"
    assert "Not available: futures_headline.csv window 'weekly' is not one the page knows." in c.problems


# --- not available: missing file, missing column, data missing row ---------------------

def test_missing_file(processed, cfg):
    (processed / "positioning_headline.csv").unlink()
    c = card(processed, cfg, "positioning")
    assert c.built and c.value is None and c.as_of_date is None
    assert c.status_text == "not available"
    assert c.problems == ("Not available: positioning_headline.csv not found.",)
    assert card(processed, cfg, "futures").value == 12.5  # the rest of the page still builds


def test_missing_column(processed, cfg):
    cols = [c for c in POSITIONING_HEADLINE_COLUMNS if c != "flag_window"]
    write_rows(processed / "positioning_headline.csv", cols,
               [{k: v for k, v in POSITIONING_HEADLINE.items() if k != "flag_window"}])
    c = card(processed, cfg, "positioning")
    assert c.status_text == "not available" and c.value is None
    assert c.problems == ("Not available: positioning_headline.csv has no column flag_window.",)


def test_missing_assessments_file_keeps_the_headline(processed, cfg):
    (processed / "futures_assessments.csv").unlink()
    c = card(processed, cfg, "futures")
    assert c.value == 12.5 and c.status_text == "ok"
    assert all(line.problem == "Not available: futures_assessments.csv not found." for line in c.secondary)


def test_headline_file_must_have_one_row(processed, cfg):
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS, [FUTURES_HEADLINE, FUTURES_HEADLINE])
    c = card(processed, cfg, "futures")
    assert c.status_text == "not available"
    assert c.problems == ("Not available: futures_headline.csv has 2 rows, expected 1.",)


def test_data_missing_row(processed, cfg):
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "value": "", "percentile": "", "flag": "", "status": "data missing"}])
    c = card(processed, cfg, "futures")
    assert c.value is None and c.status_text == "data missing"
    assert c.as_of_date == date(2026, 3, 10)
    assert c.problems == ("M1-M6 spread: data missing on 2026-03-10 (status in futures_headline.csv).",)


def test_blank_value_with_ok_status_is_not_available(processed, cfg):
    """The file's status is never relabelled: ok with no value is inconsistent (A115)."""
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "value": ""}])
    c = card(processed, cfg, "positioning")
    assert c.value is None and c.status_text == "not available"
    assert c.problems == ("Not available: positioning_headline.csv has status ok but no value.",)


def test_data_missing_status_with_a_value_is_not_available(processed, cfg):
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "status": "data missing"}])
    c = card(processed, cfg, "futures")
    assert c.value is None and c.status_text == "not available"
    assert c.problems == ("Not available: futures_headline.csv has status data missing but a value.",)


@pytest.mark.parametrize("status", ["stale", "OK", ""])
def test_unknown_status_is_not_available(processed, cfg, status):
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "status": status}])
    c = card(processed, cfg, "futures")
    assert c.status_text == "not available" and c.value is None
    assert c.problems == (f"Not available: futures_headline.csv status {status!r} is not ok or data missing.",)


def test_blank_as_of_date_is_not_available(processed, cfg):
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "as_of_date": ""}])
    c = card(processed, cfg, "positioning")
    assert c.status_text == "not available"
    assert c.problems == ("Not available: positioning_headline.csv has no as_of_date.",)


def test_positioning_windows_must_agree(processed, cfg):
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "percentile_window": "expanding"}])
    c = card(processed, cfg, "positioning")
    assert c.status_text == "not available"
    assert c.problems == ("Not available: positioning_headline.csv percentile_window 'expanding' differs "
                          "from flag_window 'rolling260'.",)


# Columns the cards read, pinned here (not taken from the model, so dropping one from the
# model's list cannot also drop its test).
USED_FUTURES = ["value", "percentile", "change_since_last_period", "flag", "as_of_date", "available_from",
                "status", "percentile_window", "contracts_note"]
USED_POSITIONING = ["value", "percentile", "change_since_last_period", "flag", "as_of_date", "available_from",
                    "status", "percentile_window", "flag_window", "change_unit", "prediction"]
USED_ASSESSMENT = ["date", "assessment", "reading", "value", "percentile", "items", "status"]


def test_required_column_lists():
    assert model.FUTURES_COLUMNS == USED_FUTURES
    assert model.POSITIONING_COLUMNS == USED_POSITIONING
    assert model.ASSESSMENT_COLUMNS == USED_ASSESSMENT


@pytest.mark.parametrize("column", FUTURES_HEADLINE_COLUMNS)
def test_any_futures_column_missing_never_crashes(processed, cfg, column):
    cols = [c for c in FUTURES_HEADLINE_COLUMNS if c != column]
    write_rows(processed / "futures_headline.csv", cols,
               [{k: v for k, v in FUTURES_HEADLINE.items() if k != column}])
    c = card(processed, cfg, "futures")
    if column in USED_FUTURES:
        assert c.status_text == "not available"
        assert c.problems == (f"Not available: futures_headline.csv has no column {column}.",)
    else:
        assert c.status_text == "ok" and c.problems == ()


@pytest.mark.parametrize("column", POSITIONING_HEADLINE_COLUMNS)
def test_any_positioning_column_missing_never_crashes(processed, cfg, column):
    cols = [c for c in POSITIONING_HEADLINE_COLUMNS if c != column]
    write_rows(processed / "positioning_headline.csv", cols,
               [{k: v for k, v in POSITIONING_HEADLINE.items() if k != column}])
    c = card(processed, cfg, "positioning")
    if column in USED_POSITIONING:
        assert c.status_text == "not available"
        assert c.problems == (f"Not available: positioning_headline.csv has no column {column}.",)
    else:
        assert c.status_text == "ok" and c.problems == ()


@pytest.mark.parametrize("column", ASSESSMENT_COLUMNS)
def test_any_assessment_column_missing_never_crashes(processed, cfg, column):
    cols = [c for c in ASSESSMENT_COLUMNS if c != column]
    rows = [{k: v for k, v in r.items() if k != column} for r in assessment_rows()]
    write_rows(processed / "futures_assessments.csv", cols, rows)
    c = card(processed, cfg, "futures")
    assert c.value == 12.5 and c.status_text == "ok"
    if column in USED_ASSESSMENT:
        assert [line.problem for line in c.secondary] == [
            f"Not available: futures_assessments.csv has no column {column}."] * 2
    else:
        assert all(line.problem is None for line in c.secondary)


def test_duplicate_assessment_rows_are_not_available(processed, cfg):
    rows = assessment_rows()
    write_rows(processed / "futures_assessments.csv", ASSESSMENT_COLUMNS, rows + rows[:1])
    cs, rv = card(processed, cfg, "futures").secondary
    assert cs.reading is None
    assert cs.problem == "Not available: futures_assessments.csv has 2 curve state rows for 2026-03-10."
    assert rv.reading == "dislocations" and rv.problem is None


def test_assessment_ok_without_reading_is_not_available(processed, cfg):
    rows = assessment_rows()
    rows[1] = {**rows[1], "reading": ""}
    write_rows(processed / "futures_assessments.csv", ASSESSMENT_COLUMNS, rows)
    rv = card(processed, cfg, "futures").secondary[1]
    assert rv.reading is None
    assert rv.problem == "Not available: futures_assessments.csv has status ok but no relative value reading."


def test_positioning_prediction_and_unit_come_from_the_file(processed, cfg):
    assert card(processed, cfg, "positioning").prediction == "not tested for prediction"
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "prediction": "SYNTHETIC prediction text"}])
    c = card(processed, cfg, "positioning")
    assert c.prediction == "SYNTHETIC prediction text"
    assert c.change_unit == "percentage points of open interest, change over 1 week"  # the file's value
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "prediction": ""}])
    assert card(processed, cfg, "positioning").prediction is None


def test_numbers_are_parsed_exactly_from_the_text(processed, cfg):
    """SYNTHETIC: a value pandas' default float parser reads 1 ulp off; the page reads the text exactly."""
    text = "0.9335409019987801"   # SYNTHETIC; pandas' default parser reads it 1 ulp off
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "percentile": text, "value": "14.209999999999999"}])
    c = card(processed, cfg, "futures")
    assert c.percentile == float(text) and repr(c.percentile) == text
    assert repr(c.value) == "14.209999999999999"


def test_unparseable_number_is_not_available(processed, cfg):
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "value": "abc"}])
    c = card(processed, cfg, "positioning")
    assert c.status_text == "not available" and c.value is None
    assert c.problems == ("Not available: positioning_headline.csv value 'abc' is not a number.",)


def test_cards_are_frozen(processed, cfg):
    c = card(processed, cfg, "futures")
    with pytest.raises(Exception):
        c.value = 1.0
