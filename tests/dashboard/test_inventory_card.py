"""I6.1 J1: the inventory card and its effects on the index page (A152), on SYNTHETIC files.

conftest.py: inventory headline for the week to 6 Mar 2026, usable from 11 Mar 2026, deviation
-1500.4 thousand barrels, rolling percentile 0.5 (260 prior), expanding 0.4 (2,000), change +250.
"""
import re
from datetime import date

import pytest

from crude_dashboard.dashboard import model, notes, page, render

from .conftest import INVENTORY_HEADLINE, INVENTORY_HEADLINE_COLUMNS, inventory_extremity_rows, write_rows, \
    INV_EXTREMITY_COLUMNS

TODAY = date(2026, 3, 12)
NOTE = ("US commercial crude stocks are 1,500 thousand barrels below the average of the same week in the "
        "previous 5 years, within the usual range of the last 260 weeks (rolling percentile 0.50); they changed "
        "+250 thousand barrels on the week.")
FOOTER_1 = ("No signal on this page has been shown to predict price: the futures signals were not supported in a "
            "pre-registered backtest, and positioning and inventory have not been tested for prediction.")
OLD_FOOTER_1 = ("No signal on this page has been shown to predict price: the futures signals were not supported in "
                "a pre-registered backtest, and positioning has not been tested for prediction.")


def build(processed, cfg, today=TODAY):
    return page.build_page(processed, cfg, today)


def inv(p):
    return next(c for c in p.cards if c.key == "inventory")


def card_section(html, key):
    return re.search(r'<section class="card" id="card-%s">.*?</section>\n' % key, html, re.S).group(0)


def test_grid_order_and_placeholders(processed, cfg):
    p = build(processed, cfg)
    assert [c.key for c in p.cards][:3] == ["futures", "positioning", "inventory"]
    assert [c.name for c in p.cards if not c.built] == ["Options", "Production", "Refinery runs and products",
                                                        "Demand", "Spot price"]


def test_card_fields(processed, cfg):
    c = inv(build(processed, cfg))
    assert c.built and c.name == "Inventory: US commercial crude oil stocks (EIA weekly, excluding SPR)"
    assert (c.as_of_date, c.available_from, c.freshness, c.status_text) == \
        (date(2026, 3, 6), date(2026, 3, 11), "current", "ok")
    assert c.value == -1500.4 and c.percentile == 0.5 and c.flag == "none" and c.change == 250.0
    assert c.window_label == "rolling, last 260 weeks, about 5 years"
    assert c.scope == "US only" and c.evidence == "not tested for prediction"
    assert c.sample == "Sample: 260 earlier weeks (rolling); 2,000 (expanding, percentile 0.40); average of 5 years"
    assert c.note == NOTE and c.sources == ("inventory_headline.csv",)


def test_card_html(processed, cfg):
    p = build(processed, cfg)
    h = card_section(render.index_html(p, cfg), "inventory")
    for s in ["<h3>Inventory: US commercial crude oil stocks (EIA weekly, excluding SPR)</h3>",
              "Data date: 6 Mar 2026. Usable from: 11 Mar 2026.",
              "Difference from the average of the same week in the previous 5 years: "
              '<span class="headline-value">-1,500 thousand barrels</span>',
              "(rolling, last 260 weeks, about 5 years, rolling percentile 0.50)",
              "<p>Sample: 260 earlier weeks (rolling); 2,000 (expanding, percentile 0.40); average of 5 years</p>",
              "<p>Change: +250 thousand barrels, change in the level over 1 week (the weekly build or draw)</p>",
              "<p>Scope: US only</p>", "<p>Evidence: not tested for prediction</p>", NOTE,
              "Files: inventory_headline.csv", 'href="inventory.html"']:
        assert s in h, s


def test_stale_after_nine_days(processed, cfg):
    assert inv(build(processed, cfg, date(2026, 3, 20))).freshness == "current"
    assert inv(build(processed, cfg, date(2026, 3, 21))).freshness == "stale"


def test_missing_file_is_not_available(processed, cfg):
    (processed / "inventory_headline.csv").unlink()
    p = build(processed, cfg)
    c = inv(p)
    assert c.status_text == model.NOT_AVAILABLE and "inventory_headline.csv not found" in c.problems[0]
    assert "Inventory is not available and is not compared." in p.contradictions.not_compared


def test_change_unit_mismatch(processed, cfg):
    write_rows(processed / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS,
               [{**INVENTORY_HEADLINE, "change_unit": "barrels"}])
    c = inv(build(processed, cfg))
    assert c.change is None and c.change_unit == model.NOT_AVAILABLE


def test_data_missing(processed, cfg):
    write_rows(processed / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS,
               [{**INVENTORY_HEADLINE, "value": "", "percentile": "", "status": "data missing"}])
    c = inv(build(processed, cfg))
    assert c.status_text == "data missing" and c.value is None


def test_flag_must_match_the_page_rule(processed, cfg):
    write_rows(processed / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS,
               [{**INVENTORY_HEADLINE, "flag": "high"}])
    assert inv(build(processed, cfg)).flag == model.NOT_AVAILABLE


def test_previous_reading_and_strip(processed, cfg):
    write_rows(processed / "inventory_extremity.csv", INV_EXTREMITY_COLUMNS,
               inventory_extremity_rows(prev_pct="0.95"))
    p = build(processed, cfg)
    assert p.previous["inventory"].date == date(2026, 2, 27) and p.previous["inventory"].flag == "high"
    assert "Inventory flag: high on 27 Feb 2026, none on 6 Mar 2026." in [ch.text for ch in p.changes]


def test_contradictions_and_dates_table(processed, cfg):
    p = build(processed, cfg)
    assert ("Inventory: none (rolling, last 260 weeks, about 5 years; data from 6 Mar 2026, current)."
            in p.contradictions.not_flagged)
    assert any(h.name.startswith("Inventory:") for h in p.header)
    html = render.index_html(p, cfg)
    assert "inventory_extremity.csv" in html.split('id="changes"')[1].split("</section>")[0]


def test_footer_new_on_index_old_on_futures_and_positioning_pages(processed, cfg):
    p = build(processed, cfg)
    html = render.index_html(p, cfg)
    footer = html.split('<footer id="footer">')[1]
    assert FOOTER_1 in footer and OLD_FOOTER_1 not in footer
    cards = {c.key: c for c in p.cards}
    for key in ("futures", "positioning"):
        d = render.detail_html(cards[key], [], cfg)
        assert OLD_FOOTER_1 in d and FOOTER_1 not in d
    assert FOOTER_1 in cfg["scan"]["exempt"] and OLD_FOOTER_1 in cfg["scan"]["exempt"]


def test_word_scan_clean(processed, cfg):
    assert notes.scan(build(processed, cfg), cfg) == []


# ---------------------------------------------------------------- J1 reviewer round 1

def _head(processed, **kw):
    write_rows(processed / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS, [{**INVENTORY_HEADLINE, **kw}])


def test_positive_value_reads_above(processed, cfg):
    _head(processed, value="1500.4")
    c = inv(build(processed, cfg))
    assert c.note.startswith("US commercial crude stocks are 1,500 thousand barrels above the average")
    assert '<span class="headline-value">+1,500 thousand barrels</span>' in card_section(
        render.index_html(build(processed, cfg), cfg), "inventory")


@pytest.mark.parametrize("value", ["0", "-0.4", "0.4"])
def test_zero_after_rounding_reads_equal_and_shows_0(processed, cfg, value):
    _head(processed, value=value)
    p = build(processed, cfg)
    assert inv(p).note.startswith("US commercial crude stocks are at the average of the same week in the previous 5 years, ")
    assert '<span class="headline-value">0 thousand barrels</span>' in card_section(render.index_html(p, cfg),
                                                                                       "inventory")


def test_inventory_details_page_has_the_new_footer(processed, cfg):
    p = build(processed, cfg)
    d = render.detail_html(inv(p), [], cfg)
    assert FOOTER_1 in d and OLD_FOOTER_1 not in d


def test_window_mismatch_is_not_available(processed, cfg):
    _head(processed, percentile_window="expanding")
    c = inv(build(processed, cfg))
    assert c.status_text == model.NOT_AVAILABLE and "differs from flag_window" in c.problems[0]


def test_blank_evidence_status_is_a_problem(processed, cfg):
    _head(processed, evidence_status="")
    c = inv(build(processed, cfg))
    assert c.evidence == model.NOT_AVAILABLE and any("no evidence_status" in pr for pr in c.problems)


@pytest.mark.parametrize("n", ["260.0", "abc", ""])
def test_unreadable_sample_count_is_a_problem_and_no_sample_line(processed, cfg, n):
    _head(processed, n_prior_rolling=n)
    c = inv(build(processed, cfg))
    assert c.sample is None and any("n_prior_rolling" in pr for pr in c.problems)


def test_blank_expanding_percentile_in_the_sample(processed, cfg):
    _head(processed, percentile_expanding="")
    assert inv(build(processed, cfg)).sample == \
        "Sample: 260 earlier weeks (rolling); 2,000 (expanding, percentile not available); average of 5 years"


def test_data_missing_adds_no_sample_problem(processed, cfg):
    _head(processed, value="", percentile="", status="data missing", n_prior_rolling="", n_prior_expanding="",
          baseline_years="")
    c = inv(build(processed, cfg))
    assert c.status_text == "data missing" and not any("n_prior" in pr or "baseline" in pr for pr in c.problems)


def test_value_unit_must_be_the_expected_one(processed, cfg):
    _head(processed, value_unit="million barrels")
    c = inv(build(processed, cfg))
    assert c.status_text == model.NOT_AVAILABLE and "value_unit" in c.problems[0]


def test_scope_and_sample_and_page_footers_are_scanned(processed, cfg):
    _head(processed, scope="US only, bullish")
    assert any("inventory scope" in h for h in notes.scan(build(processed, cfg), cfg))
    _head(processed)
    cfg["inventory"]["sample"] = cfg["inventory"]["sample"] + " (signal)"
    assert any("inventory sample" in h for h in notes.scan(build(processed, cfg), cfg))
    cfg["inventory"]["sample"] = cfg["inventory"]["sample"].replace(" (signal)", "")
    cfg["footer"]["pages"]["inventory.html"] = cfg["footer"]["pages"]["inventory.html"] + ["Stocks look bearish."]
    assert any("footer" in h and "bearish" in h for h in notes.scan(build(processed, cfg), cfg))
