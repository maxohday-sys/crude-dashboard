"""V3 (dashboard presentation, A123 decisions 1 and 6): styling, coloured labels, buttons.

SYNTHETIC files: the `full` folder from test_detail_d5.py. Plain CSS in the page only: no
external font, script or stylesheet. Display only; no number or text changes.
"""
import re
from datetime import date

import pytest

from .conftest import (FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS, POSITIONING_HEADLINE,
                       POSITIONING_HEADLINE_COLUMNS, write_rows)
from .test_detail_d5 import full  # noqa: F401  (fixture)
from .test_render_d6 import pages

CLASSES = ("label-current", "label-stale", "label-na", "label-flag", "label-none", "label-ok", "label-warn")


def card_section(doc, key):
    start = doc.index(f'id="card-{key}"')
    return doc[start:doc.index("</section>", start)]


def label(cls, word):
    return f'<span class="label {cls}">{word}</span>'


def test_status_labels(full, cfg):
    _, _, out = pages(full, cfg)  # 12 Mar 2026: both current
    assert label("label-current", "current") in card_section(out["index.html"], "futures")
    _, _, out = pages(full, cfg, date(2026, 3, 16))  # futures stale, positioning current
    assert label("label-stale", "stale") in card_section(out["index.html"], "futures")
    assert label("label-current", "current") in card_section(out["index.html"], "positioning")


@pytest.mark.parametrize("pct, flag, cls, word", [
    ("0.95", "high", "label-flag", "high"), ("0.05", "low", "label-flag", "low"),
    ("0.5", "", "label-none", "none"), ("0.85", "high", "label-na", "not available"),
    ("", "", "label-na", "not available (no percentile yet)")])
def test_flag_labels(full, cfg, pct, flag, cls, word):
    write_rows(full / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "percentile": pct, "flag": flag}])
    _, _, out = pages(full, cfg)
    assert label(cls, word) in card_section(out["index.html"], "futures")


def test_file_status_labels(full, cfg):
    _, _, out = pages(full, cfg)
    assert label("label-ok", "ok") in card_section(out["index.html"], "futures")
    write_rows(full / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "value": "", "percentile": "", "flag": "", "status": "data missing"}])
    _, _, out = pages(full, cfg)
    assert label("label-warn", "data missing") in card_section(out["index.html"], "positioning")


def test_dates_table_uses_the_same_labels(full, cfg):
    _, _, out = pages(full, cfg, date(2026, 3, 16))
    dates = out["index.html"][out["index.html"].index('id="dates"'):]
    assert label("label-stale", "stale") in dates and label("label-current", "current") in dates
    assert dates.count(label("label-ok", "ok")) == 3   # inventory from I6.1


def test_headline_number_is_large(full, cfg):
    _, _, out = pages(full, cfg)
    assert '<span class="headline-value">+12.50 $/bbl</span>' in card_section(out["index.html"], "futures")
    size = re.search(r"\.headline-value \{[^}]*font-size: (\d+)px", out["index.html"])
    assert size and int(size.group(1)) >= 24


def test_css_defines_every_label_width_and_phone_rule(full, cfg):
    _, _, out = pages(full, cfg)
    doc = out["index.html"]
    for cls in CLASSES:
        assert re.search(r"\." + cls + r" \{[^}]*background: ", doc), cls
    assert re.search(r"main \{[^}]*max-width: \d+px", doc)
    assert re.search(r"@media \(max-width: \d+px\)", doc)
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in doc


def test_flag_colour_is_not_the_status_colours(full, cfg):
    """High and low share one colour, distinct from current (green) and stale (amber), choice (1)."""
    _, _, out = pages(full, cfg)
    css = out["index.html"]
    bg = {c: re.search(r"\." + c + r" \{[^}]*background: ([^;]+);", css).group(1) for c in CLASSES}
    assert bg["label-flag"] not in (bg["label-current"], bg["label-stale"], bg["label-none"])
    assert bg["label-none"] == bg["label-na"] == bg["label-ok"]  # grey
    assert bg["label-stale"] == bg["label-warn"]  # amber


def test_details_and_back_are_buttons(full, cfg):
    _, _, out = pages(full, cfg)
    for key in ("futures", "positioning"):
        assert f'<a class="button" href="{key}.html">Details</a>' in card_section(out["index.html"], key)
        assert '<a class="button" href="index.html">Back to the dashboard</a>' in out[f"{key}.html"]
    assert re.search(r"a\.button \{[^}]*border", out["index.html"])


def test_placeholders_have_no_label(full, cfg):
    _, _, out = pages(full, cfg)
    for block in re.findall(r'<section class="card placeholder">.*?</section>', out["index.html"], re.S):
        assert "label" not in block


def test_no_external_resources(full, cfg):
    _, _, out = pages(full, cfg)
    assert set(out) == {"index.html", "futures.html", "positioning.html", "inventory.html"}
    for name, doc in out.items():
        for bad in ("http", "<script", "<link", "@import", "url("):
            assert bad not in doc, (name, bad)


def test_not_available_card_status_is_grey_and_file_status_amber(full, cfg):
    """Choice (7) and (2): a card with no freshness shows status "not available" in grey, and its
    file status "not available" in amber, on the card and in the dates table."""
    (full / "positioning_headline.csv").unlink()
    _, _, out = pages(full, cfg)
    doc = out["index.html"]
    sec = card_section(doc, "positioning")
    assert label("label-na", "not available") in sec and label("label-warn", "not available") in sec
    dates = doc[doc.index('id="dates"'):]
    assert label("label-na", "not available") in dates and label("label-warn", "not available") in dates
