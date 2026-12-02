"""V2 (dashboard presentation, A123 decisions 3, 4, 5): card wording.

SYNTHETIC files: the `full` folder from test_detail_d5.py; the directional assessment rows
below are SYNTHETIC. Display only; no number changes.
"""
import pytest

from crude_dashboard.dashboard import notes

from .conftest import (ASSESSMENT_COLUMNS, FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS, assessment_rows,
                       write_rows)
from .test_detail_d5 import full  # noqa: F401  (fixture)
from .test_render_d6 import pages, visible

SEVEN = "; ".join(f"H{i} not supported" for i in range(1, 8))
SUMMARY = "none of 7 pre-registered tests supported"


def text(doc):
    return " ".join(visible(doc).split())


def set_directional(folder, items, reading="no evidence"):
    rows = assessment_rows()
    rows[2] = {**rows[2], "reading": reading, "items": items}
    write_rows(folder / "futures_assessments.csv", ASSESSMENT_COLUMNS,
               assessment_rows("2026-03-09", "2026-03-10") + rows)


# --- decision 3: headline label and the percentile note --------------------------------

def test_futures_headline_line_reads_as_max_decided(full, cfg):
    _, _, out = pages(full, cfg)
    t = text(out["index.html"])
    assert "M1-M6 spread (front month minus sixth month): +12.50 $/bbl" in t
    assert "ranked as a share of the front-month price:" not in t  # no longer part of the label


def test_percentile_note_sits_next_to_the_percentile(full, cfg):
    _, _, out = pages(full, cfg)
    t = text(out["index.html"])
    assert ("Flag: high (rolling, last 1,260 ICE trading days, about 5 years, rolling percentile 0.95, "
            "ranked as a share of the front-month price)") in t
    assert "Flag: none (rolling, last 260 weeks, about 5 years, rolling percentile 0.50)" in t  # positioning: no note


def test_no_percentile_no_note(full, cfg):
    write_rows(full / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "percentile": "", "flag": ""}])
    _, _, out = pages(full, cfg)
    assert "ranked as a share of the front-month price" not in text(out["index.html"])


# --- decision 4: only the rolled change on the card ---------------------------------------

def test_rank_based_comparison_moves_to_the_detail_page(full, cfg):
    note = "contracts differ in the 5-day window: rolled change -1.25 $/bbl, rank-based difference -0.40 $/bbl"
    write_rows(full / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS, [{**FUTURES_HEADLINE, "contracts_note": note}])
    _, _, out = pages(full, cfg)
    index, detail = text(out["index.html"]), text(out["futures.html"])
    assert "Change: -1.25 $/bbl over 5 ICE trading days, rolled M1-M6" in index
    assert note not in index and "rank-based" not in index
    assert note in detail


# --- decision 5: the evidence summary -----------------------------------------------------

def test_seven_not_supported_is_summarised_on_the_card(full, cfg):
    set_directional(full, SEVEN)
    _, _, out = pages(full, cfg)
    index, detail = text(out["index.html"]), text(out["futures.html"])
    assert f"Evidence: {SUMMARY}" in index
    assert "H1 not supported" not in index
    assert f"Evidence: no evidence: {SEVEN}" in detail  # the full list, verbatim, on the detail page


@pytest.mark.parametrize("items, reading", [
    ("; ".join(f"H{i} not supported" if i != 3 else "H3 supported" for i in range(1, 8)), "no evidence"),
    (SEVEN.replace("H3 not supported", "H3 not supported in-sample, supported out-of-sample"), "no evidence"),
    (SEVEN.replace("H3 not supported", " H3 not supported"), "no evidence"),
    ("; ".join(f"H{i} not supported" for i in (1, 2, 4, 5, 6, 7, 8)), "no evidence"),       # H3 missing
    ("; ".join(f"H{i} not supported" for i in (1, 2, 2, 4, 5, 6, 7)), "no evidence"),       # H2 twice
    ("; ".join(f"H{i} not supported" for i in (2, 1, 3, 4, 5, 6, 7)), "no evidence"),       # out of order
    ("; ".join(f"H{i} not supported" for i in range(1, 7)), "no evidence"),                 # 6 items
    ("; ".join(f"H{i} not supported" for i in range(1, 9)), "no evidence"),                 # 8 items
    (SEVEN, "evidence"),
    (SEVEN, "no evidence yet"),
    ("H1 not supported", "no evidence"),
])
def test_anything_else_shows_the_full_evidence(full, cfg, items, reading):
    set_directional(full, items, reading)
    _, _, out = pages(full, cfg)
    index = text(out["index.html"])
    assert SUMMARY not in index
    assert f"Evidence: {reading}: {' '.join(items.split())}" in index


def test_summary_function_rule(cfg):
    f = notes.evidence_summary
    assert f(f"no evidence: {SEVEN}", cfg) == SUMMARY
    assert f(None, cfg) is None and f("not available", cfg) is None and f("no evidence", cfg) is None
    cfg["futures"]["evidence_hypotheses"] = 6
    assert f(f"no evidence: {SEVEN}", cfg) is None


def test_new_page_texts_are_scanned(full, cfg):
    set_directional(full, SEVEN)
    p, _, _ = pages(full, cfg)
    assert notes.scan(p, cfg) == []
    for key, bad in (("percentile_note", "ranked as a share of the front-month price, a bullish sign"),
                     ("evidence_summary", "none of {n} tests predict price")):
        c = {**cfg, "futures": {**cfg["futures"], key: bad}}
        p, _, _ = pages(full, c)
        assert notes.scan(p, c), key


def test_positioning_evidence_still_scanned_when_it_has_a_percentile_note(full, cfg):
    """Regression (V2 review): adding a percentile note must not stop the evidence scan."""
    from .conftest import POSITIONING_HEADLINE, POSITIONING_HEADLINE_COLUMNS
    write_rows(full / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "prediction": "a bullish signal"}])
    for note in (None, "SYNTHETIC note beside the percentile"):
        c = {**cfg, "positioning": {**cfg["positioning"], **({"percentile_note": note} if note else {})}}
        p, _, _ = pages(full, c)
        hits = notes.scan(p, c)
        assert any(h.startswith("positioning evidence") for h in hits), (note, hits)


def test_futures_evidence_added_once_with_its_slots(full, cfg):
    c = {**cfg, "futures": {k: v for k, v in cfg["futures"].items() if k != "percentile_note"}}
    p, _, _ = pages(full, c)
    ev = [t for t in notes.own_text(p, c) if t[0] == "futures evidence"]
    assert len(ev) == 1 and ev[0][2]  # once, with the reading and items masked as slots
