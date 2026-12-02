"""H4: one inline SVG chart per Details page (block h, A140 Q1, item 4): the headline's rolling
percentile over its rolling window, lines at 0.10 and 0.90, today marked, drawn by the build from
an existing history file only. No script. A caption says what the lines mean and names the CSV.
Missing data or too few points: a problem line instead of the chart; nothing is filled.

SYNTHETIC history: the h3 folder, with futures_extremity.csv and positioning_futonly_percentiles.csv
given a short history ending on the card's as-of date (plus a row after it, which must never be
drawn), and the window shortened in config so the files stay small.
"""
import html
import re
from datetime import date, timedelta

import pytest

from crude_dashboard.dashboard import build, detail, layout, notes, page, render, summary

from .conftest import (EXTREMITY_COLUMNS, FUTURES_HEADLINE, FUTURES_HEADLINE_COLUMNS, PERCENTILE_COLUMNS,
                       write_rows)
from .test_summary_h2 import F, P, TODAY, futures_files, positioning_files

N = 30  # SYNTHETIC window (config points), min_points 15


def weekdays_to(end: str, n: int) -> list:
    d, out = date.fromisoformat(end), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return out[::-1]


def f_pcts(n=N + 5):  # SYNTHETIC: i/40 for older days, the card's 0.85 and 0.95 on the last two
    return [f"{(i % 40) / 40}" for i in range(n - 2)] + ["0.85", "0.95"]


def write_futures_history(d, pcts, dates=None, extra_after=True):
    dates = dates or weekdays_to(F, len(pcts))
    rows = []
    for day_, q in zip(dates, pcts):
        for pair in ("M1-M2", "M1-M6"):
            for w in ("expanding", "rolling"):
                rows.append({"date": day_, "pair": pair, "window": w, "value": "15.0", "n_prior": "1260",
                             "percentile": q if (pair, w) == ("M1-M6", "rolling") else "0.5", "zscore": "0",
                             "price_available_from": "x"})
    if extra_after:  # a later row: never drawn (no look-ahead)
        rows.append({"date": "2026-03-11", "pair": "M1-M6", "window": "rolling", "value": "1", "n_prior": "1260",
                     "percentile": "0.01", "zscore": "0", "price_available_from": "x"})
    write_rows(d / "futures_extremity.csv", EXTREMITY_COLUMNS, rows)
    return dates


def p_pcts(n=N + 5):
    return [f"{(i % 20) / 20}" for i in range(n - 2)] + ["0.5", "0.5"]


def write_positioning_history(d, pcts, dates=None, labels=None):
    labels = labels or {}
    dates = dates or [(date.fromisoformat(P) - timedelta(weeks=len(pcts) - 1 - i)).isoformat() for i in range(len(pcts))]
    rows = [{"as_of_date": day_, "available_from": "x", "measure": "pct_oi_m_money_net", "horizon": "0",
             "window": "rolling260", "value": "6", "n_prior": "260", "percentile": q, "zscore": "0",
             "known_issue": labels.get(i, "")} for i, (day_, q) in enumerate(zip(dates, pcts))]
    rows += [{"as_of_date": day_, "available_from": "x", "measure": "pct_oi_m_money_net", "horizon": "1",
              "window": "rolling260", "value": "6", "n_prior": "260", "percentile": "0.01", "zscore": "0",
              "known_issue": ""} for day_ in dates]  # another horizon: never drawn
    rows += [{"as_of_date": day_, "available_from": "x", "measure": "pct_oi_m_money_net", "horizon": "0",
              "window": "expanding", "value": "6", "n_prior": "400", "percentile": "0.01", "zscore": "0",
              "known_issue": ""} for day_ in dates]
    write_rows(d / "positioning_futonly_percentiles.csv", PERCENTILE_COLUMNS, rows)
    return dates


@pytest.fixture
def h4(processed, cfg):
    futures_files(processed)
    positioning_files(processed)
    for key in ("futures", "positioning"):
        cfg["summary"][key]["chart"]["points"] = N
        cfg["summary"][key]["chart"]["min_points"] = 15
    return processed


def charts(folder, cfg):
    p = page.build_page(folder, cfg, TODAY)
    s = summary.build_summaries(folder, cfg, p)
    return s["futures"].chart, s["positioning"].chart


# --- the series ----------------------------------------------------------------------

def test_futures_series_is_the_last_window_up_to_the_as_of_date(h4, cfg):
    pcts = f_pcts()
    dates = write_futures_history(h4, pcts)
    c, _ = charts(h4, cfg)
    assert c.problems == ()
    assert [d for d, _ in c.points] == dates[-N:]
    assert [q for _, q in c.points] == [float(x) for x in pcts[-N:]]
    assert c.points[-1] == ("2026-03-10", 0.95)
    assert "2026-03-11" not in [d for d, _ in c.points]  # a later row is never drawn
    assert c.today_label == "10 Mar 2026: 0.95"


def test_positioning_series(h4, cfg):
    pcts = p_pcts()
    dates = write_positioning_history(h4, pcts)
    _, c = charts(h4, cfg)
    assert c.problems == ()
    assert [d for d, _ in c.points] == dates[-N:] and c.points[-1] == ("2026-03-03", 0.5)
    assert [q for _, q in c.points] == [float(x) for x in pcts[-N:]]
    assert c.today_label == "3 Mar 2026: 0.50"


def test_captions_and_titles(h4, cfg):
    dates = write_futures_history(h4, f_pcts())
    pdates = write_positioning_history(h4, p_pcts())
    f, p = charts(h4, cfg)
    d0 = date.fromisoformat(dates[-N])
    assert f.title == "History: rolling percentile of the M1-M6 spread"
    assert f.caption == (
        f"Rolling percentile of the M1-M6 spread (ranked as a share of the front-month price) on each of the last "
        f"{N} ICE trading days, {d0.day} {d0:%b %Y} to 10 Mar 2026; each day is ranked against its own previous "
        f"1,260 days. The dashed lines mark 0.10 and 0.90; the shaded area on or below the lower line is the bottom "
        f"tenth, on or above the upper line the top tenth. The latest reading is the marked point.")
    assert f.source == "Source: futures_extremity.csv (pair M1-M6, window rolling)."
    q0 = date.fromisoformat(pdates[-N])
    assert p.title == "History: rolling percentile of managed money's net position"
    assert p.caption == (
        f"Rolling percentile of managed money's net position (% of open interest) in each of the last {N} weeks, "
        f"{q0.day} {q0:%b %Y} to 3 Mar 2026; each week is ranked against its own previous 260 weeks. The dashed "
        f"lines mark 0.10 and 0.90; the shaded area on or below the lower line is the bottom tenth, on or above the "
        f"upper line the top tenth. The latest reading is the marked point.")
    assert p.source == ("Source: positioning_futonly_percentiles.csv (measure pct_oi_m_money_net, horizon 0, "
                        "window rolling260).")


def test_shorter_history_draws_what_exists(h4, cfg):
    write_futures_history(h4, f_pcts(20))
    c, _ = charts(h4, cfg)
    assert len(c.points) == 20 and c.problems == ()
    assert "last 20 ICE trading days" in c.caption


# --- problems instead of a chart ------------------------------------------------------

def test_too_few_points(h4, cfg):
    write_futures_history(h4, f_pcts(14))
    c, _ = charts(h4, cfg)
    assert c.points == ()
    assert c.problems == ("Not available: the chart needs at least 15 points from futures_extremity.csv "
                          "(pair M1-M6, window rolling); it has 14.",)


def test_blank_points_are_gaps_and_do_not_count(h4, cfg):
    pcts = f_pcts()
    pcts[-10] = ""
    write_futures_history(h4, pcts)
    c, _ = charts(h4, cfg)
    assert len(c.points) == N and c.points[-10][1] is None  # kept as a gap, never filled
    assert c.problems == ()
    pcts = f_pcts(17)
    pcts[3] = pcts[4] = pcts[5] = ""
    write_futures_history(h4, pcts)
    c, _ = charts(h4, cfg)
    assert c.problems == ("Not available: the chart needs at least 15 points from futures_extremity.csv "
                          "(pair M1-M6, window rolling); it has 14.",)


def test_missing_file(h4, cfg):
    (h4 / "positioning_futonly_percentiles.csv").unlink()
    _, c = charts(h4, cfg)
    assert c.points == () and c.problems == ("Not available: positioning_futonly_percentiles.csv not found.",)


def test_no_row_on_the_as_of_date(h4, cfg):
    dates = weekdays_to("2026-03-09", N + 5)
    write_futures_history(h4, f_pcts(), dates=dates, extra_after=False)
    c, _ = charts(h4, cfg)
    assert c.points == ()
    assert c.problems == ("Not available: futures_extremity.csv has no row for pair M1-M6, window rolling on "
                          "2026-03-10, so the chart is not drawn.",)


def test_blank_on_the_as_of_date(h4, cfg):
    pcts = f_pcts()
    pcts[-1] = ""
    write_futures_history(h4, pcts)
    c, _ = charts(h4, cfg)
    assert c.points == ()
    assert c.problems == ("Not available: futures_extremity.csv has no percentile for pair M1-M6, window rolling "
                          "on 2026-03-10, so the chart is not drawn.",)


def test_repeated_date(h4, cfg):
    dates = weekdays_to(F, N + 5)
    dates[-5] = dates[-6]
    write_futures_history(h4, f_pcts(), dates=dates)
    c, _ = charts(h4, cfg)
    assert c.points == ()
    assert c.problems == (f"Not available: futures_extremity.csv has 2 rows for pair M1-M6, window rolling on "
                          f"{dates[-6]}, so the chart is not drawn.",)


def test_value_that_is_not_a_number(h4, cfg):
    pcts = f_pcts()
    pcts[-7] = "x"
    write_futures_history(h4, pcts)
    c, _ = charts(h4, cfg)
    assert c.points == ()
    assert c.problems[0].startswith("Not available: futures_extremity.csv percentile 'x' is not a number")


def test_no_card_date(tmp_path, cfg):
    empty = tmp_path / "p"
    empty.mkdir()
    f, p = charts(empty, cfg)
    assert f.points == () and f.problems == ("Not available: the futures card has no as-of date.",)
    assert p.points == () and p.problems == ("Not available: the positioning card has no as-of date.",)


# --- the SVG --------------------------------------------------------------------------

def svg_of(folder, cfg, key="futures"):
    p = page.build_page(folder, cfg, TODAY)
    ds = detail.build_details(folder, cfg, p)
    doc = render.render_all(p, ds, cfg, summary.build_summaries(folder, cfg, p))[f"{key}.html"]
    part = doc.split('<section class="chart">')[1].split("</section>")[0]
    return doc, part


def y_of(q):  # layout's plot box, written out again: y = 200 - 184 * q
    return 200 - 184 * q


def test_svg_points_map_back_to_the_file(h4, cfg):
    pcts = f_pcts()
    write_futures_history(h4, pcts)
    _, part = svg_of(h4, cfg)
    lines = re.findall(r'<polyline class="chart-line" points="([^"]+)"', part)
    assert len(lines) == 1
    pts = [tuple(map(float, p.split(","))) for p in lines[0].split()]
    assert len(pts) == N
    xs = [x for x, _ in pts]
    assert xs == sorted(xs) and xs[0] == 56.0 and xs[-1] == 704.0
    for (_, y), q in zip(pts, pcts[-N:]):
        assert abs((200 - y) / 184 - float(q)) <= 0.0005
    cx, cy = (float(v) for v in re.search(r'<circle class="chart-today" cx="([\d.]+)" cy="([\d.]+)"', part).groups())
    assert (cx, cy) == pts[-1]


def test_svg_band_lines_and_labels(h4, cfg):
    write_futures_history(h4, f_pcts())
    _, part = svg_of(h4, cfg)
    for q in (0.1, 0.9):
        y = f"{y_of(q):.1f}"
        assert f'<line class="chart-band" x1="56.0" y1="{y}" x2="704.0" y2="{y}"' in part
    labels = [html.unescape(t) for t in re.findall(r"<text[^>]*>([^<]+)</text>", part)]
    for want in ("0", "0.10", "0.50", "0.90", "1", "10 Mar 2026: 0.95"):
        assert want in labels, want
    d0 = date.fromisoformat(weekdays_to(F, N + 5)[-N])
    assert f"{d0.day} {d0:%b %Y}" in labels and "10 Mar 2026" in labels
    assert part.count('role="img"') == 1 and "<title>History: rolling percentile of the M1-M6 spread</title>" in part


def test_svg_gap_splits_the_line(h4, cfg):
    pcts = f_pcts()
    pcts[-10] = ""
    write_futures_history(h4, pcts)
    _, part = svg_of(h4, cfg)
    lines = re.findall(r'<polyline class="chart-line" points="([^"]+)"', part)
    assert [len(x.split()) for x in lines] == [N - 10, 9]


def test_svg_has_no_script_or_external_resource(h4, cfg):
    write_futures_history(h4, f_pcts())
    doc, part = svg_of(h4, cfg)
    for bad in ("<script", "url(", "http", "@import", "<link", "onload", "onclick", "<image", "href"):
        assert bad not in part, bad
    assert "<svg" in part and 'xmlns="http' not in part


def test_caption_and_source_on_the_page(h4, cfg):
    write_futures_history(h4, f_pcts())
    _, part = svg_of(h4, cfg)
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", part.split("</svg>")[1])).split())
    assert "The dashed lines mark 0.10 and 0.90" in text
    assert "Source: futures_extremity.csv (pair M1-M6, window rolling)." in text


def test_problem_line_instead_of_the_chart(h4, cfg):
    write_futures_history(h4, f_pcts(14))
    _, part = svg_of(h4, cfg)
    assert "<svg" not in part
    assert ('<p class="problem">Not available: the chart needs at least 15 points from futures_extremity.csv '
            '(pair M1-M6, window rolling); it has 14.</p>') in part


def test_page_order_and_index_unchanged(h4, cfg, tmp_path):
    write_futures_history(h4, f_pcts())
    write_positioning_history(h4, p_pcts())
    doc, _ = svg_of(h4, cfg)
    order = [doc.index(x) for x in ('<section class="tenth">', '<section class="chart">', '<details class="section">')]
    assert order == sorted(order)
    p = page.build_page(h4, cfg, TODAY)
    assert "<svg" not in render.index_html(p, cfg)


def test_layout_chart_names_no_indicator():
    from pathlib import Path
    src = Path(layout.__file__).read_text()
    assert "def chart_block" in src
    for word in ("futures", "positioning", "inventory", "M1-M6", "m_money"):
        assert word not in src, word


def test_build_byte_identical_rerun(h4, tmp_path, monkeypatch, cfg):
    from crude_dashboard.dashboard import model
    write_futures_history(h4, f_pcts())
    write_positioning_history(h4, p_pcts())
    monkeypatch.setattr(model, "load_config", lambda path=model.CONFIG_PATH: cfg)
    a, b = tmp_path / "a", tmp_path / "b"
    assert build.main(["--processed", str(h4), "--out", str(a), "--today", "2026-03-12"]) == 0
    assert build.main(["--processed", str(h4), "--out", str(b), "--today", "2026-03-12"]) == 0
    for name in ("futures.html", "positioning.html"):
        assert (a / name).read_bytes() == (b / name).read_bytes()
        assert '<section class="chart">' in (a / name).read_text() and "<svg" in (a / name).read_text()


# --- the word scan --------------------------------------------------------------------

@pytest.mark.parametrize("field", ["title", "caption", "source", "today_label"])
def test_chart_texts_are_scanned(h4, cfg, field):
    write_futures_history(h4, f_pcts())
    cfg["summary"]["futures"]["chart"][field] = "Bullish " + cfg["summary"]["futures"]["chart"][field]
    p = page.build_page(h4, cfg, TODAY)
    assert any("Bull" in h for h in notes.scan_summaries(summary.build_summaries(h4, cfg, p)))


def test_chart_scan_clean(h4, cfg):
    write_futures_history(h4, f_pcts())
    write_positioning_history(h4, p_pcts())
    p = page.build_page(h4, cfg, TODAY)
    assert notes.scan_summaries(summary.build_summaries(h4, cfg, p)) == []



# --- round 2 (reviewer): known issues, values outside 0 to 1, year labels, colours, placement ------

def test_known_issue_points_are_noted(h4, cfg):
    pcts = p_pcts()
    first = len(pcts) - N  # the first drawn row
    dates = write_positioning_history(h4, pcts, labels={first: "SYNTHETIC label", first + 1: "SYNTHETIC label",
                                                        first + 2: "SYNTHETIC label", 0: "outside the window"})
    _, c = charts(h4, cfg)
    d0, d2 = (date.fromisoformat(dates[first + i]) for i in (0, 2))
    assert c.notes == (f"3 of the points ({d0.day} {d0:%b %Y} to {d2.day} {d2:%b %Y}) carry the file's known-issue "
                       f"label: SYNTHETIC label.",)
    _, part = svg_of(h4, cfg, "positioning")
    assert "carry the file&#x27;s known-issue label: SYNTHETIC label" in part


def test_known_issue_text_is_masked_in_the_scan(h4, cfg):
    write_positioning_history(h4, p_pcts(), labels={len(p_pcts()) - 1: "bullish label"})
    p = page.build_page(h4, cfg, TODAY)
    s = summary.build_summaries(h4, cfg, p)
    assert "bullish label" in s["positioning"].chart.notes[0]
    assert notes.scan_summaries(s) == []


def test_no_known_issue_column_no_note(h4, cfg):
    write_futures_history(h4, f_pcts())
    c, _ = charts(h4, cfg)
    assert c.notes == ()


@pytest.mark.parametrize("bad", ["1.5", "-0.1", "nan", "inf"])
def test_values_outside_0_to_1_are_problems(h4, cfg, bad):
    pcts = f_pcts()
    pcts[-7] = bad
    write_futures_history(h4, pcts)
    c, _ = charts(h4, cfg)
    assert c.points == ()
    assert c.problems[0].startswith(f"Not available: futures_extremity.csv percentile {bad!r} is not a number from 0 "
                                    f"to 1 on ")


def test_year_labels_at_the_first_row_of_each_year(h4, cfg):
    dates = weekdays_to(F, N + 50)  # crosses 31 Dec 2025 at row ...
    pcts = [f"{(i % 40) / 40}" for i in range(len(dates) - 2)] + ["0.85", "0.95"]
    cfg["summary"]["futures"]["chart"]["points"] = len(dates)
    write_futures_history(h4, pcts, dates=dates)
    _, part = svg_of(h4, cfg)
    i = next(k for k in range(1, len(dates)) if dates[k][:4] != dates[k - 1][:4])
    x = 56 + 648 * i / (len(dates) - 1)
    m = re.search(r'<text class="chart-label" x="([\d.]+)" y="([\d.]+)" text-anchor="start">2026</text>', part)
    assert m and abs(float(m.group(1)) - x) <= 0.05 and float(m.group(2)) == 234.0


def test_a_year_label_near_the_start_is_kept(h4, cfg):
    dates = weekdays_to(F, 50)  # 31 Dec 2025, then 1 Jan 2026 at row 1: x about 69, next to the start label
    pcts = [f"{(i % 40) / 40}" for i in range(len(dates) - 2)] + ["0.85", "0.95"]
    cfg["summary"]["futures"]["chart"]["points"] = len(dates)
    write_futures_history(h4, pcts, dates=dates)
    _, part = svg_of(h4, cfg)
    assert re.search(r'text-anchor="start">2026</text>', part)
    assert '<text class="chart-label" x="56.0" y="234.0" text-anchor="end">2025</text>' in part


def test_x_is_evenly_spaced(h4, cfg):
    write_futures_history(h4, f_pcts())
    _, part = svg_of(h4, cfg)
    pts = [tuple(map(float, p.split(","))) for p in
           re.search(r'<polyline class="chart-line" points="([^"]+)"', part).group(1).split()]
    for i, (x, _) in enumerate(pts):
        assert abs(x - (56 + 648 * i / (N - 1))) <= 0.05


def test_band_lines_follow_the_page_bounds(h4, cfg):
    cfg["page"]["flag_low"], cfg["page"]["flag_high"] = 0.2, 0.8
    write_futures_history(h4, f_pcts())
    _, part = svg_of(h4, cfg)
    for q in (0.2, 0.8):
        y = f"{y_of(q):.1f}"
        assert f'<line class="chart-band" x1="56.0" y1="{y}" x2="704.0" y2="{y}"' in part


@pytest.mark.parametrize("last, offset", [("0.95", 18), ("0.5", -10)])
def test_today_label_placement(h4, cfg, last, offset):
    """Above the point (10 px), or below it (18 px) when the point is within 24 px of the top (y <= 40)."""
    pcts = f_pcts()
    pcts[-1] = last
    write_futures_history(h4, pcts)
    _, part = svg_of(h4, cfg)
    cy = float(re.search(r'<circle class="chart-today" cx="[\d.]+" cy="([\d.]+)"', part).group(1))
    ty = float(re.search(r'<text class="chart-today-label" x="[\d.]+" y="([\d.]+)"', part).group(1))
    assert cy == round(200 - 184 * float(last), 1) and ty == round(cy + offset, 1)


def test_colours_are_not_the_flag_colour():
    for cls in (".chart-band", ".chart-today {"):
        rule = layout.CSS.split(cls)[1].split("}")[0]
        assert "--flag-bg" not in rule, cls


# --- round 3 (reviewer): the note's template is scanned, two labels, the shaded areas -----------

def test_known_issue_note_template_is_scanned(h4, cfg):
    write_positioning_history(h4, p_pcts(), labels={len(p_pcts()) - 1: "SYNTHETIC label",
                                                    len(p_pcts()) - 2: "SYNTHETIC label"})
    cfg["summary"]["chart_known_note"] = "Bullish " + cfg["summary"]["chart_known_note"]
    p = page.build_page(h4, cfg, TODAY)
    assert any("Bull" in h for h in notes.scan_summaries(summary.build_summaries(h4, cfg, p)))


def test_two_labels_two_lines_in_date_order(h4, cfg):
    pcts = p_pcts()
    first = len(pcts) - N
    dates = write_positioning_history(h4, pcts, labels={first + 5: "second label", first + 1: "first label",
                                                        first + 2: "first label"})
    _, c = charts(h4, cfg)
    d = [date.fromisoformat(dates[first + i]) for i in (1, 2, 5)]
    assert c.notes == (f"2 of the points ({d[0].day} {d[0]:%b %Y} to {d[1].day} {d[1]:%b %Y}) carry the file's "
                       f"known-issue label: first label.",
                       f"1 point ({d[2].day} {d[2]:%b %Y}) carries the file's known-issue label: second label.")


def test_shaded_areas_beyond_the_bands(h4, cfg):
    write_futures_history(h4, f_pcts())
    _, part = svg_of(h4, cfg)
    rects = re.findall(r'<rect class="chart-tenth" x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"/>',
                       part)
    assert [tuple(map(float, r)) for r in rects] == [(56.0, 16.0, 648.0, round(y_of(0.9) - 16, 1)),
                                                     (56.0, round(y_of(0.1), 1), 648.0, round(200 - y_of(0.1), 1))]



# --- H5 (Max, 21 Nov 2026): every year the chart covers is labelled; one-point known-issue wording --------

def year_labels(part):
    return re.findall(r'<text class="chart-label" x="([\d.]+)" y="234.0" text-anchor="(\w+)">(\d{4})</text>', part)


def test_the_first_points_year_is_labelled_at_the_start(h4, cfg):
    """A chart starting just after 1 Jan (as the real futures chart does, 4 Jan 2022) still labels that
    year: at the first point, ending at the left edge of the plot."""
    write_futures_history(h4, f_pcts())  # all in 2026
    _, part = svg_of(h4, cfg)
    assert year_labels(part) == [("56.0", "end", "2026")]


def test_every_year_covered_is_labelled_once_in_order(h4, cfg):
    dates = weekdays_to(F, 330)  # Dec 2024 to Mar 2026: 2024, 2025, 2026
    pcts = [f"{(i % 40) / 40}" for i in range(len(dates) - 2)] + ["0.85", "0.95"]
    cfg["summary"]["futures"]["chart"]["points"] = len(dates)
    write_futures_history(h4, pcts, dates=dates)
    _, part = svg_of(h4, cfg)
    got = year_labels(part)
    assert [y for _, _, y in got] == sorted({d[:4] for d in dates})
    assert got[0][:2] == ("56.0", "end") and all(a == "start" for _, a, _ in got[1:])
    xs = [float(x) for x, _, _ in got]
    assert xs == sorted(xs)


def test_a_year_starting_near_the_right_edge_ends_at_its_tick(h4, cfg):
    dates = weekdays_to("2026-01-02", 40)  # 1 Jan 2026 is the second-to-last row: x about 687
    pcts = [f"{(i % 40) / 40}" for i in range(len(dates))]
    write_rows(h4 / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "as_of_date": "2026-01-02", "available_from": "2026-01-05"}])
    cfg["summary"]["futures"]["chart"]["points"] = len(dates)
    write_futures_history(h4, pcts, dates=dates, extra_after=False)
    p = page.build_page(h4, cfg, TODAY)
    c = summary.build_summaries(h4, cfg, p)["futures"].chart
    part = layout.chart_block(c, 0.1, 0.9)
    got = year_labels(part)
    assert got[-1][1:] == ("end", "2026") and float(got[-1][0]) > 704 - 30


def test_one_point_known_issue_wording(h4, cfg):
    pcts = p_pcts()
    dates = write_positioning_history(h4, pcts, labels={len(pcts) - 3: "SYNTHETIC label"})
    _, c = charts(h4, cfg)
    d = date.fromisoformat(dates[-3])
    assert c.notes == (f"1 point ({d.day} {d:%b %Y}) carries the file's known-issue label: SYNTHETIC label.",)


def test_one_point_wording_is_scanned(h4, cfg):
    write_positioning_history(h4, p_pcts(), labels={len(p_pcts()) - 1: "SYNTHETIC label"})
    cfg["summary"]["chart_known_note_one"] = "Bullish " + cfg["summary"]["chart_known_note_one"]
    p = page.build_page(h4, cfg, TODAY)
    assert any("Bull" in h for h in notes.scan_summaries(summary.build_summaries(h4, cfg, p)))


def test_a_year_more_than_30_px_from_the_right_edge_starts_at_its_tick(h4, cfg):
    """The 30 px boundary pinned from the other side: a tick at about x 665 keeps its label left-aligned."""
    dates = weekdays_to("2026-01-09", 100)  # 1 Jan 2026 at row 93: x about 664.7
    pcts = [f"{(i % 40) / 40}" for i in range(len(dates))]
    write_rows(h4 / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS,
               [{**FUTURES_HEADLINE, "as_of_date": "2026-01-09", "available_from": "2026-01-12"}])
    cfg["summary"]["futures"]["chart"]["points"] = len(dates)
    write_futures_history(h4, pcts, dates=dates, extra_after=False)
    c = summary.build_summaries(h4, cfg, page.build_page(h4, cfg, TODAY))["futures"].chart
    got = year_labels(layout.chart_block(c, 0.1, 0.9))
    assert got[-1][1:] == ("start", "2026") and 704 - 60 < float(got[-1][0]) < 704 - 30
