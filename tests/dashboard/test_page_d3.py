"""D3: the flag consistency check (A116) and the contradictions panel (differences only).

SYNTHETIC files from conftest.py: futures flag high at rolling percentile 0.95 (usable from
11 Mar 2026), positioning blank flag at 0.5 (usable from 9 Mar 2026).
"""
from datetime import date

import pytest

from crude_dashboard.dashboard import model, page

from .conftest import (FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS, POSITIONING_HEADLINE,
                       POSITIONING_HEADLINE_COLUMNS, write_rows)

TODAY = date(2026, 3, 12)
FUT_WINDOW = "rolling, last 1,260 ICE trading days, about 5 years; data from 10 Mar 2026, current"
POS_WINDOW = "rolling, last 260 weeks, about 5 years; data from 3 Mar 2026, current"
INV_WINDOW = "rolling, last 260 weeks, about 5 years; data from 6 Mar 2026, current"   # I6.1 (A152)
SHARED = (
    "Futures headline (M1-M6 spread) and Futures curve state count once: both are built from the M1-M6 "
    "spread (futures A103).",
    "Positioning headline (managed-money net, % of open interest) and Positioning analog episodes (detail "
    "view) count once: both are built from managed-money net as % of open interest (A42).",
)


def build(processed, cfg, today=TODAY):
    return page.build_page(processed, cfg, today)


def card(p, key):
    return {c.key: c for c in p.cards}[key]


def set_futures(processed, **kw):
    write_rows(processed / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS, [{**FUTURES_HEADLINE, **kw}])


def set_positioning(processed, **kw):
    write_rows(processed / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS, [{**POSITIONING_HEADLINE, **kw}])


# --- flag consistency check --------------------------------------------------------

@pytest.mark.parametrize("pct, flag", [("0.95", "high"), ("0.90", "high"), ("0.10", "low"), ("0.5", ""),
                                       ("0.8999", ""), ("0.1001", ""), ("", "")])
def test_consistent_flags_are_kept(processed, cfg, pct, flag):
    set_futures(processed, percentile=pct, flag=flag)
    c = card(build(processed, cfg), "futures")
    assert c.flag == (flag or ("none" if pct else model.NO_PERCENTILE)) and c.problems == ()


@pytest.mark.parametrize("pct, flag, shown, rule", [
    ("0.85", "high", "high", "none"), ("0.95", "", "none", "high"), ("0.95", "low", "low", "high"),
    ("0.05", "", "none", "low"),
])
def test_inconsistent_flag_is_not_available(processed, cfg, pct, flag, shown, rule):
    set_futures(processed, percentile=pct, flag=flag)
    c = card(build(processed, cfg), "futures")
    assert c.flag == model.NOT_AVAILABLE
    assert c.problems == (f"Not available: futures_headline.csv flag {shown} does not match the page rule "
                          f"for percentile {pct}; the rule gives: {rule}.",)


def test_flag_without_percentile_is_not_available(processed, cfg):
    set_positioning(processed, percentile="", flag="high")
    c = card(build(processed, cfg), "positioning")
    assert c.flag == model.NOT_AVAILABLE
    assert c.problems == ("Not available: positioning_headline.csv flag high does not match the page rule for "
                          "percentile blank; the rule gives: not available (no percentile yet).",)


def test_inconsistent_flag_gives_no_strip_flag_item(processed, cfg):
    set_futures(processed, percentile="0.85", flag="high")
    assert not any(c.text.startswith("Futures flag:") for c in build(processed, cfg).changes)


# --- contradictions panel ----------------------------------------------------------

def test_flagged_and_not_flagged(processed, cfg):
    k = build(processed, cfg).contradictions
    assert k.flagged == (f"Futures: high ({FUT_WINDOW}).",)
    assert k.not_flagged == (f"Positioning (managed money): none ({POS_WINDOW}).",
                             "Inventory: none (%s)." % INV_WINDOW)   # I6.1 (A152)
    assert k.flag_not_available == ()


def test_both_flagged(processed, cfg):
    set_positioning(processed, percentile="0.05", flag="low")
    k = build(processed, cfg).contradictions
    assert k.flagged == (f"Futures: high ({FUT_WINDOW}).", f"Positioning (managed money): low ({POS_WINDOW}).")
    assert k.not_flagged == ("Inventory: none (%s)." % INV_WINDOW,)   # I6.1 (A152)


def test_flag_not_available_listed(processed, cfg):
    set_positioning(processed, percentile="")
    k = build(processed, cfg).contradictions
    assert k.flag_not_available == ("Positioning (managed money): not available (no percentile yet).",)
    assert all("Positioning" not in x for x in k.flagged + k.not_flagged)


def test_shared_sources_from_config(processed, cfg):
    assert build(processed, cfg).contradictions.shared == SHARED


def test_shared_sources_follow_the_config_exactly(processed, cfg):
    cfg["contradictions"]["shared"] = [
        {"readings": ["A", "B", "C"], "source": "SYNTHETIC source one"},
        {"readings": ["D", "E"], "source": "SYNTHETIC source two"}]
    assert build(processed, cfg).contradictions.shared == (
        "A and B and C count once: SYNTHETIC source one.", "D and E count once: SYNTHETIC source two.")
    cfg["contradictions"]["shared"] = []
    assert build(processed, cfg).contradictions.shared == ()
    del cfg["contradictions"]
    assert build(processed, cfg).contradictions.shared == ()


def test_inconsistent_flag_is_listed_as_not_available(processed, cfg):
    set_futures(processed, percentile="0.85", flag="high")
    p = build(processed, cfg)
    k = p.contradictions
    assert k.flag_not_available == ("Futures: not available.",)
    assert all(not x.startswith("Futures") for x in k.flagged + k.not_flagged)
    assert "does not match the page rule" in card(p, "futures").problems[0]


def test_flag_from_another_window_is_not_available(processed, cfg):
    set_futures(processed, percentile_window="expanding")
    c = card(build(processed, cfg), "futures")
    assert c.flag == model.NOT_AVAILABLE
    assert c.problems == ("Not available: futures_headline.csv flag window 'expanding' is not the rolling window the "
                          "page rule uses (rolling).",)


def test_data_missing_card_is_listed_as_data_missing(processed, cfg):
    set_positioning(processed, value="", percentile="", flag="", status="data missing")
    k = build(processed, cfg).contradictions
    assert k.flag_not_available == ("Positioning (managed money): data missing on 3 Mar 2026.",)


def test_stale_flag_line_says_stale(processed, cfg):
    k = build(processed, cfg, date(2026, 3, 16)).contradictions
    assert k.flagged == ("Futures: high (rolling, last 1,260 ICE trading days, about 5 years; data from 10 Mar 2026, "
                         "stale).",)


def test_all_current(processed, cfg):
    k = build(processed, cfg).contradictions
    assert k.not_compared == ()
    assert k.all_current == "Every built indicator is current: Futures data from 10 Mar 2026; Positioning " \
                            "(managed money) data from 3 Mar 2026; Inventory data from 6 Mar 2026."   # I6.1


def test_stale_is_not_compared(processed, cfg):
    k = build(processed, cfg, date(2026, 3, 16)).contradictions  # futures stale, positioning current
    assert k.all_current is None
    assert k.not_compared == (
        "Futures is stale (data from 10 Mar 2026, usable from 11 Mar 2026) and is not compared with the current "
        "indicators: Positioning (managed money) (data from 3 Mar 2026); Inventory (data from 6 Mar 2026).",)


def test_all_stale(processed, cfg):
    k = build(processed, cfg, date(2026, 3, 21)).contradictions   # 21 Mar: inventory (9 days) stale too (I6.1)
    assert k.not_compared == (
        "Futures is stale (data from 10 Mar 2026, usable from 11 Mar 2026) and is not compared with the current "
        "indicators: none.",
        "Positioning (managed money) is stale (data from 3 Mar 2026, usable from 9 Mar 2026) and is not compared "
        "with the current indicators: none.",
        "Inventory is stale (data from 6 Mar 2026, usable from 11 Mar 2026) and is not compared "
        "with the current indicators: none.")


def test_not_available_card_is_not_compared(processed, cfg):
    (processed / "positioning_headline.csv").unlink()
    k = build(processed, cfg).contradictions
    assert k.not_compared == ("Positioning (managed money) is not available and is not compared.",)
    assert k.all_current is None
    assert all("Positioning" not in x for x in k.flagged + k.not_flagged + k.flag_not_available)


def test_panel_text_is_differences_only(processed, cfg):
    """No direction or combined reading: only the lists above (the word scan itself is D4)."""
    k = build(processed, cfg, date(2026, 3, 16)).contradictions
    text = " ".join(k.flagged + k.not_flagged + k.flag_not_available + k.shared + k.not_compared)
    for word in ("bullish", "bearish", "score", "overall", "agree", "confirm"):
        assert word not in text.lower()


def test_positioning_flag_from_another_window_is_not_available(processed, cfg):
    set_positioning(processed, percentile_window="expanding", flag_window="expanding")
    c = card(build(processed, cfg), "positioning")
    assert c.flag == model.NOT_AVAILABLE
    assert c.problems == ("Not available: positioning_headline.csv flag window 'expanding' is not the rolling window "
                          "the page rule uses (rolling260).",)
