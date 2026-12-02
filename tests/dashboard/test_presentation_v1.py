"""V1 (dashboard presentation, A123 decisions 2 and 6): section order and table labels.

SYNTHETIC files: the `full` folder from test_detail_d5.py. Display only; no number changes.
"""
from .test_detail_d5 import full  # noqa: F401  (fixture)
from .test_render_d6 import pages, visible

ORDER = ("header", "grid", "changes", "contradictions", "dates", "footer")


def test_sections_in_max_order(full, cfg):
    """Title and "Built on" first, then cards, what changed, differences, data dates, footer."""
    _, _, out = pages(full, cfg)
    doc = out["index.html"]
    assert [doc.index(f'id="{x}"') for x in ORDER] == sorted(doc.index(f'id="{x}"') for x in ORDER)
    assert all(doc.count(f'id="{x}"') == 1 for x in ORDER)


def test_header_holds_title_only_and_dates_hold_the_table(full, cfg):
    _, _, out = pages(full, cfg)
    doc = out["index.html"]
    header = doc[doc.index('id="header"'):doc.index("</header>")]
    dates = doc[doc.index('id="dates"'):doc.index('id="footer"')]
    assert "<table>" not in header and "Crude oil dashboard" in header and "Built on 12 Mar 2026" in visible(header)
    assert "<table>" in dates and "Data dates" in visible(dates)


def test_table_first_column_is_labelled(full, cfg):
    _, _, out = pages(full, cfg)
    doc = out["index.html"]
    dates = doc[doc.index('id="dates"'):]
    assert "<tr><th>Indicator</th><th>Data date</th><th>Usable from</th><th>Status</th><th>File status</th></tr>" in dates
    assert "<th></th>" not in doc


def test_file_status_is_capitalised_on_cards_and_table(full, cfg):
    p, _, out = pages(full, cfg)
    text = visible(out["index.html"])
    assert "file status" not in text
    for c in p.cards:
        if c.built:
            assert f"(File status: {c.status_text} )" in " ".join(text.split()), c.key  # value in a label (V3)


def test_dates_table_lists_each_indicator_in_order(full, cfg):
    """One row per page.header entry: name, data date, usable from, freshness, file status."""
    import html
    import re

    from crude_dashboard.dashboard import model, notes
    p, _, out = pages(full, cfg)
    doc = out["index.html"]
    dates = doc[doc.index('id="dates"'):doc.index('id="footer"')]
    assert dates.count("<tr>") == len(p.header) + 1 and len(p.header) == 3   # inventory from I6.1
    rows = [[re.sub(r"<[^>]+>", "", td) for td in re.findall(r"<td>(.*?)</td>", r)]
            for r in re.findall(r"<tr>(.*?)</tr>", dates)][1:]  # freshness and file status sit in labels (V3)
    assert rows == [[html.escape(x) for x in (h.name, notes.day(h.as_of_date), notes.day(h.available_from),
                                              h.freshness or model.NOT_AVAILABLE, h.status_text)] for h in p.header]
