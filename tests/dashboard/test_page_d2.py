"""D2: current or stale (A115), the header, and the "what changed" strip (A117).

SYNTHETIC files from conftest.py: futures 9 and 10 Mar 2026 (usable from 11 Mar), with the
M1-M6 rolling percentile 0.85 then 0.95 (flag none then high), curve state tightening then
neutral, dislocations 1 then 2; positioning 24 Feb and 3 Mar 2026 (usable from 9 Mar),
rolling-260 percentile 0.5 both weeks (no flag either week).
"""
from datetime import date, timedelta

import pandas as pd
import pytest

from crude_dashboard.dashboard import model, page

from .conftest import (ASSESSMENT_COLUMNS, EXTREMITY_COLUMNS, PERCENTILE_COLUMNS, POSITIONING_HEADLINE,
                       POSITIONING_HEADLINE_COLUMNS, assessment_rows, extremity_rows, percentile_rows,
                       write_rows)

FUT_AF, POS_AF = date(2026, 3, 11), date(2026, 3, 9)
TODAY = date(2026, 3, 12)  # futures 1 day after usable-from, positioning 3 days: both current


def build(processed, cfg, today=TODAY):
    return page.build_page(processed, cfg, today)


def cards(p):
    return {c.key: c for c in p.cards}


# --- stale rule --------------------------------------------------------------------

@pytest.mark.parametrize("key, n", [("futures", 4), ("positioning", 8)])
def test_stale_rule_boundaries(cfg, key, n):
    assert cfg[key]["stale_days"] == n
    af = date(2026, 3, 9)
    assert page.freshness(af, af, n) == "current"
    assert page.freshness(af, af + timedelta(days=n), n) == "current"
    assert page.freshness(af, af + timedelta(days=n + 1), n) == "stale"
    assert page.freshness(None, af, n) is None
    with pytest.raises(page.LookAheadError):
        page.freshness(af, af - timedelta(days=1), n)


def test_stale_boundaries_on_the_page(processed, cfg):
    """Futures usable from 11 Mar (N 4), positioning from 9 Mar (N 8)."""
    for today, fut, pos in ((date(2026, 3, 15), "current", "current"), (date(2026, 3, 16), "stale", "current"),
                            (date(2026, 3, 17), "stale", "current"), (date(2026, 3, 18), "stale", "stale")):
        c = cards(build(processed, cfg, today))
        assert (c["futures"].freshness, c["positioning"].freshness) == (fut, pos), today


def test_freshness_is_beside_the_file_status(processed, cfg):
    p = build(processed, cfg, FUT_AF + timedelta(days=5))
    f = cards(p)["futures"]
    assert f.freshness == "stale" and f.status_text == "ok"  # the status is shown unchanged


def test_today_before_an_available_from_stops_the_build(processed, cfg):
    with pytest.raises(page.LookAheadError, match="futures"):
        build(processed, cfg, FUT_AF - timedelta(days=1))


def test_look_ahead_guard_for_positioning_alone(processed, cfg):
    """Positioning usable from 13 Mar, futures from 11 Mar: 12 Mar trips positioning only."""
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "available_from": "2026-03-13"}])
    with pytest.raises(page.LookAheadError, match="positioning"):
        build(processed, cfg, date(2026, 3, 12))
    assert cards(build(processed, cfg, date(2026, 3, 13)))["positioning"].freshness == "current"


def test_blank_available_from_is_not_available_not_skipped(processed, cfg):
    from .conftest import FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "available_from": ""}])
    c = cards(build(processed, cfg))["futures"]
    assert c.status_text == "not available" and c.freshness is None
    assert c.problems == ("Not available: futures_headline.csv has no available_from.",)


def test_not_available_card_has_no_freshness(processed, cfg):
    (processed / "positioning_headline.csv").unlink()
    c = cards(build(processed, cfg))["positioning"]
    assert c.freshness is None and c.status_text == "not available"


def test_placeholders_have_no_freshness(processed, cfg):
    assert all(c.freshness is None for c in build(processed, cfg).cards if not c.built)


# --- header ------------------------------------------------------------------------

def test_header_rows(processed, cfg):
    p = build(processed, cfg)
    assert p.today == TODAY
    assert [(h.name, h.as_of_date, h.available_from, h.freshness, h.status_text) for h in p.header] == [
        ("Brent futures curve (ICE, via Bloomberg)", date(2026, 3, 10), FUT_AF, "current", "ok"),
        ("Positioning: managed money (ICE Brent COT, futures only)", date(2026, 3, 3), POS_AF, "current", "ok"),
        ("Inventory: US commercial crude oil stocks (EIA weekly, excluding SPR)", date(2026, 3, 6),
         date(2026, 3, 11), "current", "ok"),   # I6.1 (A152)
    ]


# --- previous readings -------------------------------------------------------------

def test_previous_readings_from_the_history_files(processed, cfg):
    p = build(processed, cfg)
    fp, pp = p.previous["futures"], p.previous["positioning"]
    assert fp.date == date(2026, 3, 9) and fp.percentile == 0.85 and fp.flag == "none"
    assert fp.curve_state == "tightening" and fp.dislocations == 1.0 and fp.problem is None
    assert pp.date == date(2026, 2, 24) and pp.percentile == 0.5 and pp.flag == "none" and pp.problem is None


@pytest.mark.parametrize("pct, flag", [("0.90", "high"), ("0.8999", "none"), ("0.10", "low"), ("0.1001", "none"),
                                       ("", "not available (no percentile yet)")])
def test_previous_flag_uses_the_page_rule_inclusive(processed, cfg, pct, flag):
    write_rows(processed / "futures_extremity.csv", EXTREMITY_COLUMNS, extremity_rows(prev_pct=pct))
    assert build(processed, cfg).previous["futures"].flag == flag


def test_previous_is_the_latest_earlier_date_only(processed, cfg):
    """A later row (not yet usable) is never read as the previous reading."""
    rows = extremity_rows() + [{**extremity_rows()[-1], "date": "2026-03-11", "percentile": "0.01"}]
    write_rows(processed / "futures_extremity.csv", EXTREMITY_COLUMNS, rows)
    assert build(processed, cfg).previous["futures"].date == date(2026, 3, 9)


def test_previous_missing_file(processed, cfg):
    (processed / "futures_extremity.csv").unlink()
    p = build(processed, cfg)
    assert p.previous["futures"].problem == "Not available: futures_extremity.csv not found."
    assert "Futures: previous reading not available. Not available: futures_extremity.csv not found." in \
        [c.text for c in p.changes]


def test_previous_missing_column(processed, cfg):
    write_rows(processed / "positioning_futonly_percentiles.csv",
               [c for c in PERCENTILE_COLUMNS if c != "percentile"],
               [{k: v for k, v in r.items() if k != "percentile"} for r in percentile_rows()])
    assert build(processed, cfg).previous["positioning"].problem == \
        "Not available: positioning_futonly_percentiles.csv has no column percentile."


def test_no_earlier_reading(processed, cfg):
    write_rows(processed / "positioning_futonly_percentiles.csv", PERCENTILE_COLUMNS,
               [r for r in percentile_rows() if r["as_of_date"] == "2026-03-03"])
    assert build(processed, cfg).previous["positioning"].problem == \
        "Not available: positioning_futonly_percentiles.csv has no reading before 2026-03-03."


def test_blank_dates_in_a_history_file_are_never_a_reading(processed, cfg):
    rows = [r for r in extremity_rows() if r["date"] == "2026-03-10"]
    rows.append({**rows[-1], "date": ""})  # the only "earlier" row has a blank date
    write_rows(processed / "futures_extremity.csv", EXTREMITY_COLUMNS, rows)
    p = build(processed, cfg)
    assert p.previous["futures"].problem == "Not available: futures_extremity.csv has no reading before 2026-03-10."
    assert "Futures: previous reading not available. Not available: futures_extremity.csv has no reading " \
           "before 2026-03-10." in [c.text for c in p.changes]


def test_previous_without_percentile_is_not_compared(processed, cfg):
    write_rows(processed / "futures_extremity.csv", EXTREMITY_COLUMNS, extremity_rows(prev_pct=""))
    texts = [c.text for c in build(processed, cfg).changes]
    assert not any(t.startswith("Futures flag:") for t in texts)
    assert texts[0] == "Futures curve state: tightening on 9 Mar 2026, neutral on 10 Mar 2026."


def test_previous_unparseable_percentile(processed, cfg):
    write_rows(processed / "futures_extremity.csv", EXTREMITY_COLUMNS, extremity_rows(prev_pct="x"))
    assert build(processed, cfg).previous["futures"].problem == \
        "Not available: futures_extremity.csv percentile 'x' is not a number."


# --- what changed ------------------------------------------------------------------

def test_strip_lists_each_change_with_both_dates(processed, cfg):
    assert [c.text for c in build(processed, cfg).changes] == [
        "Futures flag: none on 9 Mar 2026, high on 10 Mar 2026.",
        "Futures curve state: tightening on 9 Mar 2026, neutral on 10 Mar 2026.",
        "Futures dislocations: 1 on 9 Mar 2026, 2 on 10 Mar 2026.",
        "Positioning (managed money): no change of state from 24 Feb 2026 to 3 Mar 2026.",
        "Inventory: no change of state from 27 Feb 2026 to 6 Mar 2026.",   # I6.1 (A152)
    ]


@pytest.mark.parametrize("prev, cur, text", [
    ("0.95", "0.50", "Futures flag: high on 9 Mar 2026, none on 10 Mar 2026."),           # cleared
    ("0.05", "0.95", "Futures flag: low on 9 Mar 2026, high on 10 Mar 2026."),            # switched side
])
def test_flag_cleared_and_switched(processed, cfg, prev, cur, text):
    from .conftest import FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS
    flag = {"0.50": "", "0.95": "high"}[cur]
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "percentile": cur, "flag": flag}])
    write_rows(processed / "futures_extremity.csv", EXTREMITY_COLUMNS, extremity_rows(prev_pct=prev, cur_pct=cur))
    assert text in [c.text for c in build(processed, cfg).changes]


def test_no_change_for_futures(processed, cfg):
    write_rows(processed / "futures_extremity.csv", EXTREMITY_COLUMNS, extremity_rows(prev_pct="0.95"))
    write_rows(processed / "futures_assessments.csv", ASSESSMENT_COLUMNS,
               assessment_rows("2026-03-09", "2026-03-10") + assessment_rows())
    texts = [c.text for c in build(processed, cfg).changes]
    assert texts[0] == "Futures: no change of state from 9 Mar 2026 to 10 Mar 2026."


def test_positioning_flag_appeared(processed, cfg):
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "percentile": "0.05", "flag": "low"}])
    write_rows(processed / "positioning_futonly_percentiles.csv", PERCENTILE_COLUMNS,
               percentile_rows(prev_pct="0.5", cur_pct="0.05"))
    assert "Positioning (managed money) flag: none on 24 Feb 2026, low on 3 Mar 2026." in \
        [c.text for c in build(processed, cfg).changes]


def test_stale_is_listed(processed, cfg):
    texts = [c.text for c in build(processed, cfg, date(2026, 3, 16)).changes]
    assert "Futures is stale: latest data 10 Mar 2026, usable from 11 Mar 2026, more than 4 days before " \
           "16 Mar 2026." in texts
    assert not any(t.startswith("Positioning (managed money) is stale") for t in texts)


def test_not_available_is_listed(processed, cfg):
    (processed / "positioning_headline.csv").unlink()
    texts = [c.text for c in build(processed, cfg).changes]
    assert "Positioning (managed money): not available. Not available: positioning_headline.csv not found." in texts


def test_curve_state_not_compared_when_a_line_is_missing(processed, cfg):
    write_rows(processed / "futures_assessments.csv", ASSESSMENT_COLUMNS, assessment_rows())  # no 9 Mar rows
    p = build(processed, cfg)
    assert p.previous["futures"].curve_state is None
    assert not any("curve state:" in c.text and "on 9 Mar" in c.text for c in p.changes)


def test_strip_has_no_arrow_characters(processed, cfg):
    for c in build(processed, cfg).changes:
        assert not any(ch in c.text for ch in "↑↓▲▼→←")
