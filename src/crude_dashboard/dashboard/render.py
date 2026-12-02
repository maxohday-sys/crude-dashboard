"""Dashboard page v1, display: HTML from the page model only (A114). Recomputes nothing.

render_all(page, details, cfg) returns {file name: HTML}: index.html, in Max's order (A123):
the title and build date; the card grid, two columns, eight slots, with "not built"
placeholders; the "what changed" strip; the contradictions panel, differences only; the
data-dates table with each indicator's data date and current / stale status; the footer;
and one detail page per built indicator, linked from its card.
Every value is escaped. Numbers are the card values formatted for display (notes.fmt_pct,
notes.fmt_change and each card's value_format); there are no arrows, scores or
recommendations. Labels and headings come from config [render]; the footer from [footer].
Built by: PYTHONPATH=src python -m crude_dashboard.dashboard.build
"""
from __future__ import annotations

from html import escape

from crude_dashboard.dashboard import layout, model, notes
from crude_dashboard.dashboard.notes import day

# Plain CSS, inline (A123 decision 1): no external font, script or stylesheet. Label colours:
# current green, stale amber (Max); flag high and low one strong blue, none grey (Max: "clearly
# visible", "grey"; one colour for both so it says "flagged", not a direction: choice 1);
# not available grey, file status ok grey, anything else amber (choices 2, 7, 8). Buttons use
# the ink colour, so blue means "flagged" only.
CSS = """
:root { --ink: #1d232a; --muted: #5b6570; --line: #d5dae0; --card: #ffffff; --bg: #f4f6f8; --warn: #8a4b00;
        --green-bg: #dff3e4; --green-ink: #1e6b34; --amber-bg: #fdecc8; --amber-ink: #7a4a00;
        --grey-bg: #e8ebee; --grey-ink: #4a525a; --flag-bg: #1f4e8c; --flag-ink: #ffffff; }
* { box-sizing: border-box; }
body { margin: 0; padding: 24px 16px; background: var(--bg); color: var(--ink);
       font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }
main { max-width: 1080px; margin: 0 auto; }
h1 { font-size: 24px; margin: 0 0 4px; } h2 { font-size: 18px; margin: 32px 0 12px; } h3 { font-size: 16px; margin: 0 0 8px; }
.muted { color: var(--muted); }
table { border-collapse: collapse; width: 100%; background: var(--card); font-size: 13px; }
th, td { border: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: var(--grey-bg); }
.wrap { overflow-x: auto; }
.grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 16px 18px;
        box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04); }
.card p { margin: 6px 0; } .card ul { margin: 6px 0; padding-left: 18px; }
.card p.headline { margin: 10px 0; }
.headline-value { display: inline-block; font-size: 30px; font-weight: 700; line-height: 1.2; }
.placeholder { color: var(--muted); background: transparent; border-style: dashed; box-shadow: none; }
.label { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 13px; font-weight: 600; }
.label-current { background: var(--green-bg); color: var(--green-ink); }
.label-stale { background: var(--amber-bg); color: var(--amber-ink); }
.label-warn { background: var(--amber-bg); color: var(--amber-ink); }
.label-flag { background: var(--flag-bg); color: var(--flag-ink); }
.label-none { background: var(--grey-bg); color: var(--grey-ink); }
.label-na { background: var(--grey-bg); color: var(--grey-ink); }
.label-ok { background: var(--grey-bg); color: var(--grey-ink); }
a.button { display: inline-block; margin-top: 8px; padding: 5px 14px; border: 1px solid var(--ink); border-radius: 6px;
           color: var(--ink); background: var(--card); font-weight: 600; text-decoration: none; }
a.button:hover { background: var(--ink); color: var(--card); }
.problem { color: var(--warn); }
pre { white-space: pre-wrap; background: var(--card); border: 1px solid var(--line); padding: 8px; font-size: 12px; }
footer { margin-top: 36px; border-top: 1px solid var(--line); padding-top: 10px; color: var(--muted); font-size: 13px; }
@media (max-width: 700px) { body { padding: 16px 10px; } .grid { grid-template-columns: minmax(0, 1fr); }
                            .headline-value { font-size: 26px; } }
"""

# Details pages only (block h, A140): added after CSS, so index.html keeps exactly the CSS above.
DETAIL_CSS = layout.CSS

FRESH = {"current": "label-current", "stale": "label-stale"}
FLAGS = {"high": "label-flag", "low": "label-flag", "none": "label-none"}


def _label(text: str, cls: str) -> str:
    return f'<span class="label {cls}">{escape(text)}</span>'


def _fresh(freshness) -> str:
    return _label(freshness or model.NOT_AVAILABLE, FRESH.get(freshness, "label-na"))


def _file_status(status_text: str) -> str:
    return _label(status_text, "label-ok" if status_text == "ok" else "label-warn")


def _doc(title: str, body: str, extra_css: str = "") -> str:
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{escape(title)}</title>\n<style>{CSS}{extra_css}</style>\n</head>\n<body>\n<main>\n{body}</main>\n"
            "</body>\n</html>\n")


def _p(text: str, cls: str | None = None) -> str:
    return f'<p class="{cls}">{escape(text)}</p>\n' if cls else f"<p>{escape(text)}</p>\n"


def indicator_strings(page, cfg: dict) -> list:
    """Strings on the index page that an indicator wrote (or that are exempt exactly), for the
    end-to-end word scan in the tests (P7, P8, P10)."""
    out = list(cfg["scan"]["exempt"])
    for c in page.cards:
        out += [s.reading for s in c.secondary] + [s.items for s in c.secondary]
        out += [c.change_note, c.prediction]
        if c.key == "futures" and c.evidence:
            out += c.evidence.split(": ", 1)
        for pr in c.problems + tuple(s.problem for s in c.secondary if s.problem):
            out += list(model.problem_values(pr))
    for ch in page.changes:
        out += list(ch.slots)
    return [s for s in out if s]


def _secondary(s, r: dict, sides: dict, cfg: dict) -> str:
    if s.problem:
        return f'<li class="problem">{escape(s.label)}: {escape(s.problem)}</li>\n'
    pct = ""
    if s.percentile is not None:  # rounded only on the side its reading stands for, else shown in full
        shown = notes.fmt_pct(s.percentile, sides[s.reading], cfg) if s.reading in sides else repr(s.percentile)
        pct = f" (rolling percentile {escape(shown)})"
    items = f": {escape(s.items)}" if s.items else ""
    return f"<li>{escape(r['secondary'])}, {escape(s.label)}: {escape(s.reading)}{items}{pct}</li>\n"


def card_html(c, cfg: dict, link: bool = True) -> str:
    r = cfg["render"]
    if not c.built:
        return f'<section class="card placeholder">\n<h3>{escape(c.name)}</h3>\n{_p(c.status_text)}</section>\n'
    h = f'<section class="card" id="card-{escape(c.key)}">\n<h3>{escape(c.name)}</h3>\n'
    if c.as_of_date:
        h += _p(f"{r['data_date']}: {day(c.as_of_date)}. {r['usable_from']}: {day(c.available_from)}.", "muted")
    h += f"<p>{escape(r['status'])}: {_fresh(c.freshness)} ({escape(r['file_status'])}: {_file_status(c.status_text)})</p>\n"
    if c.value is not None:
        value = notes.fmt_value(c, cfg)
        h += (f'<p class="headline">{escape(c.headline_label)}: '
              f'<span class="headline-value">{escape(value)} {escape(c.value_unit)}</span></p>\n')
    else:
        h += _p(f"{c.headline_label}: {model.NOT_AVAILABLE}")
    if c.flag is not None:
        pct = (f", rolling percentile {notes.fmt_pct(c.percentile, c.flag, cfg)}"
               if c.percentile is not None and c.flag in ("high", "low", "none") else "")
        if pct and cfg[c.key].get("percentile_note"):  # next to the percentile (A123 decision 3)
            pct += f", {cfg[c.key]['percentile_note']}"
        h += (f"<p>{escape(r['flag'])}: {_label(c.flag, FLAGS.get(c.flag, 'label-na'))} "
              f"({escape(c.window_label)}{escape(pct)})</p>\n")
    if c.sample:  # inventory only (A152)
        h += _p(c.sample)
    change = (f"{notes.fmt_card_change(c, cfg)} {c.change_unit}" if c.change is not None else model.NOT_AVAILABLE)
    h += _p(f"{r['change']}: {change}")
    if c.change_note and not link:  # the rank-based comparison: detail page only (A123 decision 4)
        h += _p(c.change_note, "muted")
    if c.scope:  # inventory only (A152)
        h += _p(f"{r['scope']}: {c.scope}")
    summary = notes.evidence_summary(c.evidence, cfg) if c.key == "futures" and link else None
    h += _p(f"{r['evidence']}: {summary or c.evidence}")  # full evidence on the detail page (A123 decision 5)
    if c.note:
        h += _p(c.note)
    if c.secondary:
        sides = cfg[c.key].get("curve_state_sides", {})
        h += "<ul>\n" + "".join(_secondary(s, r, sides, cfg) for s in c.secondary) + "</ul>\n"
    for pr in c.problems:
        if pr != c.note:
            h += _p(pr, "problem")
    h += _p(f"{r['files']}: {', '.join(c.sources)}", "muted")
    if link:
        h += f'<p><a class="button" href="{escape(c.key)}.html">{escape(r["details"])}</a></p>\n'
    return h + "</section>\n"


def footer_for(page_name: str, cfg: dict) -> list:
    """The page's footer sentences: config [footer.pages] for that page, else [footer] sentences
    (futures.html and positioning.html keep the original, A152 Q1)."""
    return cfg["footer"].get("pages", {}).get(page_name, cfg["footer"]["sentences"])


def _list(items) -> str:
    return "<ul>\n" + "".join(f"<li>{escape(x)}</li>\n" for x in items) + "</ul>\n" if items else ""


def index_html(page, cfg: dict) -> str:
    r = cfg["render"]
    b = f'<header id="header">\n<h1>{escape(r["title"])}</h1>\n{_p(r["built_on"] + " " + day(page.today), "muted")}'
    b += "</header>\n"
    b += f'<section id="grid">\n<h2>{escape(r["grid_heading"])}</h2>\n<div class="grid">\n'
    b += "".join(card_html(c, cfg) for c in page.cards) + "</div>\n</section>\n"
    files = "; ".join(", ".join(f for f in (cfg[k].get("extremity_file"), cfg[k].get("assessments_file"),
                                             cfg[k].get("percentiles_file")) if f)
                      for k in ("futures", "positioning", "inventory"))
    b += f'<section id="changes">\n<h2>{escape(r["strip_heading"])}</h2>\n{_list([c.text for c in page.changes])}'
    b += _p(f"{r['previous_files']}: {files}.", "muted") + "</section>\n"
    k = page.contradictions
    b += f'<section id="contradictions">\n<h2>{escape(r["contradictions_heading"])}</h2>\n'
    b += f"<h3>{escape(r['flagged_heading'])}</h3>\n{_list(k.flagged + k.not_flagged + k.flag_not_available)}"
    b += f"<h3>{escape(r['shared_heading'])}</h3>\n{_list(k.shared)}"
    b += f"<h3>{escape(r['not_compared_heading'])}</h3>\n{_list(k.not_compared)}"
    if k.all_current:
        b += _p(k.all_current)
    b += "</section>\n"
    b += f'<section id="dates">\n<h2>{escape(r["header_heading"])}</h2>\n<div class="wrap"><table>\n'
    b += "<tr>" + "".join(f"<th>{escape(r[k])}</th>" for k in ("indicator_column", "data_date", "usable_from",
                                                              "status", "file_status")) + "</tr>\n"
    for h in page.header:
        cells = [escape(x) for x in (h.name, day(h.as_of_date) if h.as_of_date else model.NOT_AVAILABLE,
                                     day(h.available_from) if h.available_from else model.NOT_AVAILABLE)]
        cells += [_fresh(h.freshness), _file_status(h.status_text)]
        b += "<tr>" + "".join(f"<td>{x}</td>" for x in cells) + "</tr>\n"
    b += "</table></div>\n</section>\n"
    b += '<footer id="footer">\n' + "".join(_p(s) for s in footer_for("index.html", cfg)) + "</footer>\n"
    return _doc(r["title"], b)


def detail_html(card, sections, cfg: dict, summary=None) -> str:
    """A Details page in the shared layout (block h, A140): the key table and the top-or-bottom-
    tenth list (when given), then the card first and every section in config order, each in a
    closed block with its count; nothing is dropped or reordered."""
    r = cfg["render"]
    top = []
    if summary:
        if summary.reading:
            top += [layout.reading_block(summary.reading),
                    layout.howto_block(summary.reading)]
        top += [layout.key_table_block(summary.key_table), layout.tenth_block(summary.tenth)]
        if summary.chart:
            top.append(layout.chart_block(summary.chart, cfg["page"]["flag_low"], cfg["page"]["flag_high"]))
    blocks = [layout.collapsed(r["card_section"], card_html(card, cfg, link=False))]
    blocks += [layout.section_block(s, r) for s in sections]
    body = layout.detail_body("index.html", r["back"], card.name, top, blocks, footer_for(f"{card.key}.html", cfg))
    return _doc(f"{r['title']}: {card.name}", body, DETAIL_CSS)


def render_all(page, details: dict, cfg: dict, summaries: dict | None = None) -> dict:
    cards = {c.key: c for c in page.cards}
    out = {"index.html": index_html(page, cfg)}
    for key, sections in details.items():
        out[f"{key}.html"] = detail_html(cards[key], sections, cfg, (summaries or {}).get(key))
    return out
