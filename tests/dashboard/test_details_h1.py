"""H1: the Details pages layout (block h, A140): the card and every section inside closed
<details> blocks in the current order, titles with row counts, file links (plain names when
the file is missing), Details-page CSS only on the Details pages, and index.html unchanged.

SYNTHETIC files: the `full` folder from test_detail_d5.py. The index SHA-256 below was taken
from the code before any H1 change (21 Nov 2026), so any byte change to index.html fails here;
the real-data twin is test_real_details_h1.py.
"""
import hashlib
import html
import re
from pathlib import Path

import pytest

from crude_dashboard.dashboard import build, detail, layout, notes, page, render

from .test_detail_d5 import F_DATE, TODAY, full  # noqa: F401  (fixture)
from .test_render_d6 import pages, visible

# index.html from the SYNTHETIC `full` folder with today 12 Mar 2026, before any H1 code.
# Re-pinned at I6.1 J1 (A152): index.html changes by design when inventory is built (its card, the dates row,
# the strip, the panel, the footer); before I6.1: 9e4fd1d807674216445e2326e42fd11c3d09a09fc0c9b6647c6e077b32343e84.
# The unchanged card fragments are checked in test_real_inventory_card.py.
INDEX_SYNTHETIC_SHA256 = "19c82900f0696b49550e8ae58590e1fd03d86c94de0f407c786d73c1f3e5e27b"

SECTION = re.compile(r'<details class="section">\s*<summary>(.*?)</summary>(.*?)</details>\n(?=<details class="section">|<footer)',
                     re.S)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def blocks(doc: str) -> list:
    """(summary text, body) of each top-level section block, in page order."""
    return [(html.unescape(s), b) for s, b in SECTION.findall(doc)]


def expected_count(s, r: dict) -> str:
    """The count each section's title carries, written out again here (the same rule as layout.count, so
    not independent: the fixed titles in test_counts_on_known_sections are the independent check)."""
    if s.problem:
        return r["count_not_available"]
    if s.kind == "link":
        return r["count_link"]
    if s.kind == "text":
        n, words = len(s.text.splitlines()), r["count_lines"]
    elif s.kind == "record":
        n, words = len(s.rows), r["count_fields"]
    else:
        n, words = len(s.rows), r["count_rows"]
    return f"{n:,} {words[0] if n == 1 else words[1]}"


# --- index.html stays byte-identical ---------------------------------------------------

def test_index_synthetic_is_byte_identical_to_before_h1(full, cfg):
    _, _, out = pages(full, cfg)
    assert sha(out["index.html"]) == INDEX_SYNTHETIC_SHA256


def test_index_css_is_the_old_css_only(full, cfg):
    _, _, out = pages(full, cfg)
    assert f"<style>{render.CSS}</style>" in out["index.html"]
    assert render.DETAIL_CSS not in out["index.html"] and "<details" not in out["index.html"]


def test_details_css_only_on_details_pages(full, cfg):
    _, _, out = pages(full, cfg)
    for key in ("futures", "positioning"):
        assert f"<style>{render.CSS}{render.DETAIL_CSS}</style>" in out[f"{key}.html"]
    assert "details.section" in render.DETAIL_CSS and "summary" in render.DETAIL_CSS


# --- the card first, then every section, all closed, in order --------------------------

def test_card_first_then_every_section_in_order_all_closed(full, cfg):
    p, ds, out = pages(full, cfg)
    r = cfg["render"]
    cards = {c.key: c for c in p.cards}
    for key in ("futures", "positioning"):
        doc = out[f"{key}.html"]
        assert " open" not in "".join(re.findall(r"<details[^>]*>", doc))
        got = blocks(doc)
        want = [r["card_section"]] + [f"{s.title} ({expected_count(s, r)})" for s in ds[key]]
        assert [t for t, _ in got] == want
        assert render.card_html(cards[key], cfg, link=False) in got[0][1]
        assert doc.index("<details") > doc.index("<h1>") and doc.rindex("</details>") < doc.index("<footer")


def test_counts_on_known_sections(full, cfg):
    _, ds, out = pages(full, cfg)
    titles = [t for t, _ in blocks(out["futures.html"])] + [t for t, _ in blocks(out["positioning.html"])]
    for want in ("Headline file, as written (21 fields)",                      # positioning headline columns
                 "Group 1 of 6, curve shape: spreads near minus far (1 row)",   # one row on F_DATE
                 "Assessments report, as written (3 lines)",                     # REPORT has three lines
                 "Validation report (file link)"):
        assert want in titles, want


def test_no_rows_on_the_date_counts_zero(full, cfg):
    (full / "futures_curvature.csv").write_text("date,a_column,known_issue\n2026-03-09,x,\n")
    _, _, out = pages(full, cfg)
    assert "Group 4 of 6, curvature: butterflies (0 rows)" in [t for t, _ in blocks(out["futures.html"])]


def test_titles_are_escaped(full, cfg):
    cfg["detail"]["futures"][1]["title"] = "Curve <shape> & co"
    _, _, out = pages(full, cfg)
    assert "<summary>Curve &lt;shape&gt; &amp; co (1 row)</summary>" in out["futures.html"]


# --- file links ----------------------------------------------------------------------

def test_each_present_file_is_linked_in_its_own_block(full, cfg):
    _, ds, out = pages(full, cfg)
    for key in ("futures", "positioning"):
        bodies = [b for _, b in blocks(out[f"{key}.html"])][1:]
        assert len(bodies) == len(ds[key])
        for s, body in zip(ds[key], bodies):
            link = f'<a href="../{html.escape(s.file)}">{html.escape(s.file)}</a>'
            assert link in body, s.file
            others = [f for f in {x.file for x in ds[key]} if f != s.file]
            assert not any(f'href="../{html.escape(f)}"' in body for f in others), s.file


def test_present_file_with_a_problem_is_still_linked(full, cfg):
    (full / "futures_curve_shape.csv").write_text("date,known_issue\n2026-03-10,\n")  # no a_column: a problem
    cfg["detail"]["futures"][1]["columns"] = ["a_column"]
    _, _, out = pages(full, cfg)
    body = dict(blocks(out["futures.html"]))["Group 1 of 6, curve shape: spreads near minus far (not available)"]
    assert '<a href="../futures_curve_shape.csv">futures_curve_shape.csv</a>' in body
    assert "Not available: futures_curve_shape.csv has no column a_column." in visible(body)


def test_counts_use_a_thousands_separator(cfg):
    r = cfg["render"]
    rows = detail.Section(title="t", kind="rows", file="f.csv", columns=("a",), rows=(("1",),) * 1234,
                          modified="2026-03-14 10:00")
    assert layout.count(rows, r) == "1,234 rows"
    assert layout.count(detail.Section(title="t", kind="rows", file="f.csv", rows=(("1",),)), r) == "1 row"


def test_missing_file_is_plain_text_and_not_available(full, cfg):
    (full / "futures_curve_shape.csv").unlink()
    _, _, out = pages(full, cfg)
    doc = out["futures.html"]
    body = dict(blocks(doc))["Group 1 of 6, curve shape: spreads near minus far (not available)"]
    assert 'href="../futures_curve_shape.csv"' not in doc
    assert "futures_curve_shape.csv" in visible(body)
    assert "Not available: futures_curve_shape.csv not found." in visible(body)


def test_readout_is_never_linked(full, cfg):
    cfg["detail"]["positioning"].append({"title": "Readout", "kind": "text", "file": "positioning_readout.md"})
    _, _, out = pages(full, cfg)
    doc = out["positioning.html"]
    assert 'href="../positioning_readout.md"' not in doc and "SYNTHETIC readout" not in doc
    body = dict(blocks(doc))["Readout (not available)"]
    assert "Not available: positioning_readout.md is not shown (A112)." in visible(body)


# --- a fresh checkout ----------------------------------------------------------------

def test_fresh_checkout_builds_with_not_available(tmp_path, cfg):
    empty = tmp_path / "processed"
    empty.mkdir()
    out = tmp_path / "dash"
    assert build.main(["--processed", str(empty), "--out", str(out), "--today", "2026-03-12"]) == 0
    r = cfg["render"]
    for key in ("futures", "positioning"):
        doc = (out / f"{key}.html").read_text()
        got = blocks(doc)
        assert [t for t, _ in got][1:] == [f"{x['title']} ({r['count_not_available']})" for x in cfg["detail"][key]]
        for spec in cfg["detail"][key]:
            assert f"Not available: {spec['file']} not found." in visible(doc)
            assert f'href="../{spec["file"]}"' not in doc


# --- reusable and scanned ------------------------------------------------------------

def test_layout_names_no_indicator():
    src = Path(layout.__file__).read_text()
    for word in ("futures", "positioning", "inventory", "M1-M6", "m_money"):
        assert word not in src, word


def test_layout_renders_any_indicator_sections(cfg):
    sections = (detail.Section(title="Stocks, weekly", kind="rows", file="inventory_weekly.csv",
                               columns=("date", "value"), rows=(("2026-03-06", "1.5"), ("2026-03-13", "2.5")),
                               modified="2026-03-14 10:00"),
                detail.Section(title="Report", kind="text", file="inventory_report.txt", text="a\nb\n",
                               modified="2026-03-14 10:00"),
                detail.Section(title="Missing", kind="rows", file="inventory_other.csv",
                               problem="Not available: inventory_other.csv not found."))
    doc = "".join(layout.section_block(s, cfg["render"]) for s in sections) + "<footer"
    assert [t for t, _ in blocks(doc)] == ["Stocks, weekly (2 rows)", "Report (2 lines)", "Missing (not available)"]
    assert '<a href="../inventory_weekly.csv">' in doc and 'href="../inventory_other.csv"' not in doc


@pytest.mark.parametrize("key", ["card_section", "count_link", "count_not_available"])
def test_new_labels_are_scanned(full, cfg, key):
    cfg["render"][key] = "Bullish label"
    p = page.build_page(full, cfg, TODAY)
    assert any(h.startswith(f"render {key}") for h in notes.scan(p, cfg))


def test_count_words_are_scanned(full, cfg):
    cfg["render"]["count_rows"] = ["row", "signal rows"]
    p = page.build_page(full, cfg, TODAY)
    assert any("count_rows" in h for h in notes.scan(p, cfg))
