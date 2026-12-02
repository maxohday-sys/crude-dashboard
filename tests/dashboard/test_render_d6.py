"""D6: the HTML page, the footer and the build command (A114-A118).

SYNTHETIC files: the `full` folder from test_detail_d5.py (every file the page reads).
Display only: render.py turns the page model into HTML and recomputes nothing.
"""
import html
import re
from datetime import date

import pytest

from crude_dashboard.dashboard import build, detail, model, notes, page, render

from .conftest import ASSESSMENT_COLUMNS, assessment_rows, write_rows
from .test_detail_d5 import full  # noqa: F401  (fixture)

TODAY = date(2026, 3, 12)
ARROWS = "↑↓▲▼→←⇧⇩⬆⬇"
ZSCORE_ALLOWED = ["Group 2 of 6, extremity: percentiles and z-scores of each spread",
                  "Group 5 of 6, relative value: residual z-scores", "zscore_expanding", "zscore_rolling", "zscore"]
FOOTER = [
    "No signal on this page has been shown to predict price: the futures signals were not supported in a "
    "pre-registered backtest, and positioning has not been tested for prediction.",
    "Percentiles compare each reading with that indicator's own history only, not with other indicators.",
    "A flag (high or low) means the reading is in the top or bottom tenth of its last five years. These "
    "readings trend, so flags appear often: read them as labels, not alerts."]


def pages(folder, cfg, today=TODAY):
    p = page.build_page(folder, cfg, today)
    ds = detail.build_details(folder, cfg, p)
    return p, ds, render.render_all(p, ds, cfg)


def visible(doc: str) -> str:
    """The text a reader sees: tags removed, entities decoded."""
    return html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", " ", doc, flags=re.S)))


# --- the index page ------------------------------------------------------------------

def test_files_written_by_render_all(full, cfg):
    _, _, out = pages(full, cfg)
    assert set(out) == {"index.html", "futures.html", "positioning.html", "inventory.html"}
    for doc in out.values():
        assert doc.startswith("<!doctype html>") and '<meta charset="utf-8">' in doc


def test_every_card_field_is_shown(full, cfg):
    p, _, out = pages(full, cfg)
    text = visible(out["index.html"])
    for c in p.cards:
        assert c.name in text
        if not c.built:
            continue
        shown = notes.evidence_summary(c.evidence, cfg) if c.key == "futures" else None
        for v in (c.headline_label, c.window_label, c.change_unit, shown or c.evidence, c.note, c.flag, c.freshness,
                  c.status_text, notes.day(c.as_of_date), notes.day(c.available_from)):
            assert v in text, (c.key, v)
        detail = visible(out[f"{c.key}.html"])  # the full evidence and the rank-based note: detail page (A123)
        for v in (c.evidence, c.change_note):
            assert v is None or v in detail, (c.key, v)
    for s in p.cards[0].secondary:
        assert s.label in text and s.reading in text and s.items in text
    assert "Files: futures_headline.csv, futures_assessments.csv" in text
    assert "Files: positioning_headline.csv" in text


def test_numbers_are_the_card_values_formatted(full, cfg):
    _, _, out = pages(full, cfg)
    text = visible(out["index.html"])
    assert "+12.50 $/bbl" in text and "6.25 % of open interest" in text
    assert "-1.25 $/bbl over 5 ICE trading days, rolled M1-M6" in text
    assert "-0.75 percentage points of open interest, change over 1 week" in text
    assert "rolling percentile 0.95" in text and "rolling percentile 0.50" in text


def test_layout_order_and_grid(full, cfg):
    _, _, out = pages(full, cfg)
    doc = out["index.html"]
    order = [doc.index(f'id="{x}"') for x in ("header", "grid", "changes", "contradictions", "dates", "footer")]
    assert order == sorted(order)
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in doc
    assert doc.count('class="card') == 8
    assert doc.count('class="card placeholder"') == 5   # inventory built from I6.1 (A152)
    assert visible(doc).count("not built") >= 5


def test_header_lists_each_indicator(full, cfg):
    p, _, out = pages(full, cfg)
    text = visible(out["index.html"])
    assert "Built on 12 Mar 2026" in text
    for h in p.header:
        assert h.name in text and notes.day(h.as_of_date) in text and h.freshness in text


def test_strip_and_contradictions_are_shown(full, cfg):
    p, _, out = pages(full, cfg, date(2026, 3, 16))
    text = visible(out["index.html"])
    for ch in p.changes:
        assert ch.text in text
    k = p.contradictions
    for line in k.flagged + k.not_flagged + k.shared + k.not_compared:
        assert line in text


def test_footer_exact(full, cfg):
    _, _, out = pages(full, cfg)
    doc = out["index.html"]
    footer = doc[doc.index('id="footer"'):]
    assert cfg["footer"]["sentences"] == FOOTER  # pinned to the A118 text, all three sentences
    index_footer = [FOOTER[0].replace("and positioning has not", "and positioning and inventory have not")] + FOOTER[1:]
    assert cfg["footer"]["pages"]["index.html"] == index_footer   # Max, I6.1 Q1 (A152)
    for sentence in index_footer:
        assert f"<p>{html.escape(sentence)}</p>" in footer
    assert not re.search(r"\d", cfg["footer"]["sentences"][2])  # no hard-coded figures


def test_futures_change_is_not_called_the_change_since_the_previous_reading(full, cfg):
    _, _, out = pages(full, cfg)
    text = visible(out["index.html"])
    assert "Change: -1.25 $/bbl over 5 ICE trading days, rolled M1-M6" in text
    assert "Change: -0.75 percentage points of open interest, change over 1 week" in text
    assert not re.search(r"since the previous reading: [-+]", text)


def test_the_strip_names_its_files(full, cfg):
    _, _, out = pages(full, cfg)
    text = visible(out["index.html"])
    assert ("Previous readings read from: futures_extremity.csv, futures_assessments.csv; "
            "positioning_futonly_percentiles.csv; inventory_extremity.csv.") in text   # inventory from I6.1


def test_curve_state_percentile_uses_the_rounding_rule(full, cfg):
    rows = assessment_rows()
    rows[0] = {**rows[0], "reading": "tightening", "percentile": "0.9421357913246851"}
    write_rows(full / "futures_assessments.csv", ASSESSMENT_COLUMNS, assessment_rows("2026-03-09", "2026-03-10") + rows)
    _, _, out = pages(full, cfg)
    assert "curve state: tightening: M1-M6, 20-day change +0.50 $/bbl since 2026-02-10 (rolling percentile 0.94)" in \
        visible(out["index.html"])
    rows[0] = {**rows[0], "reading": "neutral", "percentile": "0.8996"}
    write_rows(full / "futures_assessments.csv", ASSESSMENT_COLUMNS, assessment_rows("2026-03-09", "2026-03-10") + rows)
    _, _, out = pages(full, cfg)
    assert "(rolling percentile 0.8996)" in visible(out["index.html"])


def test_cards_link_to_their_detail_page(full, cfg):
    _, _, out = pages(full, cfg)
    assert 'href="futures.html"' in out["index.html"] and 'href="positioning.html"' in out["index.html"]
    for key in ("futures", "positioning"):
        assert 'href="index.html"' in out[f"{key}.html"]


def test_no_arrows_score_or_recommendation(full, cfg):
    for today in (TODAY, date(2026, 3, 16)):
        _, _, out = pages(full, cfg, today)
        for doc in out.values():
            assert not any(a in doc for a in ARROWS)
            t = visible(doc).lower()
            # a z-score is a statistic the indicators report, allowed only in its fixed places:
            # the two detail titles that name it and the files' own column names
            for allowed in ZSCORE_ALLOWED:
                t = t.replace(allowed.lower(), " ")
            for word in (r"\bscore", r"\brecommend", r"\bbullish", r"\bbearish"):
                assert not re.search(word, t), word


PAYLOAD = "<b>&\"'"


def test_every_shown_field_is_escaped(full, cfg):
    """A markup payload in each kind of indicator-written field never reaches a page raw."""
    from .conftest import FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS, POSITIONING_HEADLINE, \
        POSITIONING_HEADLINE_COLUMNS
    write_rows(full / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "contracts_note": PAYLOAD + " note"}])
    write_rows(full / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS,
               [{**POSITIONING_HEADLINE, "prediction": PAYLOAD + " prediction", "flag": PAYLOAD}])
    rows = assessment_rows()
    rows[0] = {**rows[0], "reading": PAYLOAD + " reading"}
    write_rows(full / "futures_assessments.csv", ASSESSMENT_COLUMNS, assessment_rows("2026-03-09", "2026-03-10") + rows)
    write_rows(full / "futures_curvature.csv", ["date", "a_column"], [{"date": "2026-03-10", "a_column": PAYLOAD + " cell"}])
    (full / "futures_backtest_report.txt").write_text(PAYLOAD + " report\n")
    _, _, out = pages(full, cfg)
    for name, doc in out.items():
        assert "<b>" not in doc, name
    esc = html.escape(PAYLOAD)
    for name, what in (("futures.html", " note"), ("index.html", " prediction"), ("index.html", " reading"),
                       ("futures.html", " cell"), ("futures.html", " report"),
                       ("positioning.html", " prediction")):
        assert esc + what in out[name], (name, what)
    assert html.escape(repr(PAYLOAD)) in out["index.html"]  # the flag value inside its problem text


def test_values_are_escaped(full, cfg):
    rows = assessment_rows()
    rows[0] = {**rows[0], "items": "<script>alert(1)</script> & more"}
    write_rows(full / "futures_assessments.csv", ASSESSMENT_COLUMNS, assessment_rows("2026-03-09", "2026-03-10") + rows)
    _, _, out = pages(full, cfg)
    for doc in out.values():
        assert "<script>" not in doc
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; more" in out["index.html"]


def test_word_scan_on_the_whole_index_page(full, cfg):
    """End to end: the visible index text, with every indicator-written value removed, has no
    listed word (P7, P8, P10)."""
    for today in (TODAY, date(2026, 3, 16)):
        p, _, out = pages(full, cfg, today)
        text = visible(out["index.html"])
        for m in sorted(render.indicator_strings(p, cfg), key=len, reverse=True):
            text = text.replace(m, " ")
        assert notes.DIRECTION.findall(text) == []


def test_render_labels_and_footer_are_scanned(full, cfg):
    p, ds, _ = pages(full, cfg)
    assert notes.scan(p, cfg) == []
    cfg["render"]["strip_heading"] = "What changed: the direction since the previous reading"
    assert any(h.startswith("render") for h in notes.scan(p, cfg))
    cfg["render"]["strip_heading"] = "What changed since the previous reading"
    cfg["footer"]["sentences"][2] = "Flags are a signal."
    assert any(h.startswith("footer") for h in notes.scan(p, cfg))


# --- detail pages --------------------------------------------------------------------

def test_detail_pages_show_every_section(full, cfg):
    _, ds, out = pages(full, cfg)
    for key in ("futures", "positioning"):
        doc = out[f"{key}.html"]
        text = visible(doc)
        for s in ds[key]:
            assert s.title in text and s.file in text
            if s.caveat:
                assert s.caveat in text
            if s.kind == "text":
                assert f"<pre>{html.escape(s.text)}</pre>" in doc
            for r in s.rows:
                for cell in r:
                    assert html.escape(cell) in doc


def test_detail_link_section(full, cfg):
    _, _, out = pages(full, cfg)
    assert 'href="../futures_validation_report.txt"' in out["futures.html"]


# --- build command -------------------------------------------------------------------

def run(full, tmp_path, *extra):
    out = tmp_path / "dash"
    return build.main(["--processed", str(full), "--out", str(out), *extra]), out


def test_build_writes_the_three_files(full, tmp_path):
    code, out = run(full, tmp_path, "--today", "2026-03-12")
    assert code == 0
    assert sorted(f.name for f in out.iterdir()) == ["futures.html", "index.html", "inventory.html",
                                                     "positioning.html"]


def test_build_is_byte_identical(full, tmp_path):
    run(full, tmp_path / "a", "--today", "2026-03-12")
    run(full, tmp_path / "b", "--today", "2026-03-12")
    for name in ("index.html", "futures.html", "positioning.html"):
        assert (tmp_path / "a" / "dash" / name).read_bytes() == (tmp_path / "b" / "dash" / name).read_bytes()


def test_build_refuses_a_today_before_the_data(full, tmp_path, capsys):
    code, out = run(full, tmp_path, "--today", "2026-03-10")
    assert code == 1 and not out.exists()
    assert "BUILD FAILED" in capsys.readouterr().err


def test_build_refuses_a_page_with_a_listed_word(full, tmp_path, capsys, monkeypatch):
    bad = model.load_config()
    bad["render"]["title"] = "Bullish dashboard"
    monkeypatch.setattr(model, "load_config", lambda path=model.CONFIG_PATH: bad)
    code, out = run(full, tmp_path, "--today", "2026-03-12")
    assert code == 1 and not out.exists()
    assert "word scan" in capsys.readouterr().err


def test_build_with_a_missing_file_still_writes(full, tmp_path):
    (full / "positioning_headline.csv").unlink()
    code, out = run(full, tmp_path, "--today", "2026-03-12")
    assert code == 0
    assert "Not available: positioning_headline.csv not found." in visible((out / "index.html").read_text())


def test_no_tmp_files_left(full, tmp_path):
    _, out = run(full, tmp_path, "--today", "2026-03-12")
    assert not list(out.glob("*.tmp"))
