"""Dashboard Details pages: one layout that any indicator's Details page uses (block h, A140).

- collapsed(summary, body): one closed <details class="section"> block with a plain-word summary.
- count(section, r): the count a section's title carries: "<n> rows" (rows), "<n> fields"
  (record), "<n> lines" (text), the link label (link) or the not-available label; the words come
  from config [render].
- section_block(section, r): one detail.Section as a closed block: the title with its count, the
  file line (a link to ../<file> when the file was read, its plain name otherwise), the caveat
  and the section's content, every value the file's own text.
- reading_block(r): a summary.Reading as an open section: the title, one list item per
  sentence with its source files, the problem lines.
- howto_block(r): the reading's two fixed "how to read this" lines.
- key_table_block(t): a summary.KeyTable as an open section: title, table, notes, problems.
- tenth_block(t): a summary.TenthList as an open section: title, intro, one closed line per group
  that opens to its rows, the count of the lines not shown, the fixed notes, problems.
- chart_block(c, lo, hi): a summary.Chart as an open section: the title, an inline SVG (no script,
  no external resource) of the points over a 0 to 1 axis with dashed lines at lo and hi and the
  last point marked, the caption and the source line; or the problem lines instead of the SVG.
  Points are spaced evenly by row; a blank point is a gap, never filled.
- detail_body(...): a Details page body: back button, title, the top blocks (filled by later
  steps), the closed blocks in the given order, the footer.
HTML only: reads no file, recomputes nothing and names no indicator, so a new indicator's page
needs only its config sections. Every value is escaped. CSS is the Details-page CSS, added after
the page's shared CSS on Details pages only, so index.html is unchanged.
"""
from __future__ import annotations

from html import escape

CSS = """
details.section { background: var(--card); border: 1px solid var(--line); border-radius: 8px; margin: 12px 0;
                  padding: 0 14px; }
details.section > summary { cursor: pointer; padding: 10px 0; font-weight: 600; }
details.section[open] > summary { border-bottom: 1px solid var(--line); margin-bottom: 8px; }
details.section .card { border: none; box-shadow: none; padding: 8px 0; }
section.reading li { margin: 6px 0; }
span.source { color: var(--muted); font-size: 12px; }
section.howto { border-left: 4px solid var(--line); padding: 2px 14px; margin: 16px 0; color: var(--muted); }
section.howto h2 { font-size: 15px; margin: 8px 0 4px; } section.howto p { margin: 4px 0; }
svg.chart-svg { width: 100%; height: auto; max-width: 720px; display: block; }
.chart-line { fill: none; stroke: var(--ink); stroke-width: 1.5; }
.chart-band { stroke: var(--muted); stroke-width: 1; stroke-dasharray: 5 4; }
.chart-tenth { fill: var(--grey-bg); }
.chart-axis { stroke: var(--line); stroke-width: 1; }
.chart-today { fill: var(--ink); }
.chart-label { font-size: 11px; fill: var(--muted); }
.chart-today-label { font-size: 12px; font-weight: 600; fill: var(--ink); paint-order: stroke;
                     stroke: var(--card); stroke-width: 4px; stroke-linejoin: round; }
section.reading, section.key-table, section.tenth, section.chart { background: var(--card); border: 1px solid var(--line); border-radius: 8px;
                                   margin: 16px 0; padding: 4px 16px 12px; }
section.key-table td, section.key-table th { white-space: nowrap; }
details.tenth-line { margin: 6px 0; }
details.tenth-line > summary { cursor: pointer; }
details.tenth-line table { margin: 6px 0 10px; }
"""


def collapsed(summary: str, body: str) -> str:
    return f'<details class="section">\n<summary>{escape(summary)}</summary>\n{body}</details>\n'


def count(s, r: dict) -> str:
    if s.problem:
        return r["count_not_available"]
    if s.kind == "not_built":
        return r["count_not_built"]
    if s.kind == "link":
        return r["count_link"]
    if s.kind == "text":
        n, words = len(s.text.splitlines()), r["count_lines"]
    else:
        n, words = len(s.rows), r["count_fields" if s.kind == "record" else "count_rows"]
    return f"{n:,} {words[0] if n == 1 else words[1]}"


def _file(s) -> str:
    # detail.section sets `modified` only when the file exists and may be shown (never for the
    # A112 readout), so only then is the name a link.
    name = escape(s.file)
    return f'<a href="../{name}">{name}</a>' if s.modified else name


def section_block(s, r: dict) -> str:
    if s.kind == "not_built":  # a step not built yet (A152): no file
        return collapsed(f"{s.title} ({count(s, r)})", f"<p>{escape(s.text)}</p>\n")
    meta = f"{escape(r['file'])}: {_file(s)}"
    if s.modified:
        meta += f". {escape(r['modified'])}: {escape(s.modified)}"
    if s.as_of:
        meta += f". {escape(r['rows_as_of'])}: {escape(s.as_of)}"
    h = f'<p class="muted">{meta}.</p>\n'
    if s.caveat:
        h += f"<p>{escape(s.caveat)}</p>\n"
    if s.problem:
        h += f'<p class="problem">{escape(s.problem)}</p>\n'
    elif s.kind == "link":
        h += f'<p><a href="../{escape(s.file)}">{escape(s.file)}</a></p>\n'
    elif s.kind == "text":
        h += f"<pre>{escape(s.text)}</pre>\n"
    else:
        if s.empty:
            h += f"<p>{escape(s.empty)}</p>\n"
        if s.rows:
            h += '<div class="wrap"><table>\n<tr>' + "".join(f"<th>{escape(c)}</th>" for c in s.columns) + "</tr>\n"
            h += "".join("<tr>" + "".join(f"<td>{escape(v)}</td>" for v in row) + "</tr>\n" for row in s.rows)
            h += "</table></div>\n"
    return collapsed(f"{s.title} ({count(s, r)})", h)


def _table(header, rows) -> str:
    h = '<div class="wrap"><table>\n<tr>' + "".join(f"<th>{escape(c)}</th>" for c in header) + "</tr>\n"
    h += "".join("<tr>" + "".join(f"<td>{escape(v)}</td>" for v in row) + "</tr>\n" for row in rows)
    return h + "</table></div>\n"


def _paras(texts, cls: str | None = None) -> str:
    attr = f' class="{cls}"' if cls else ""
    return "".join(f"<p{attr}>{escape(t)}</p>\n" for t in texts if t)


def reading_block(r) -> str:
    h = f'<section class="reading">\n<h2>{escape(r.title)}</h2>\n<ul>\n'
    for x in r.sentences:
        h += (f'<li>{escape(x.text)} <span class="source">{escape(r.source_label)}: '
              f'{escape(", ".join(x.sources))}</span></li>\n')
    return h + "</ul>\n" + _paras(r.problems, "problem") + "</section>\n"


def howto_block(r) -> str:
    return f'<section class="howto">\n<h2>{escape(r.howto_title)}</h2>\n' + _paras(r.howto) + "</section>\n"


def key_table_block(t) -> str:
    h = f'<section class="key-table">\n<h2>{escape(t.title)}</h2>\n'
    if t.rows:
        h += _table(t.header, t.rows)
    return h + _paras(t.notes, "muted") + _paras(t.problems, "problem") + "</section>\n"


def tenth_block(t) -> str:
    h = f'<section class="tenth">\n<h2>{escape(t.title)}</h2>\n' + _paras([t.intro])
    for line in t.lines:
        h += (f'<details class="tenth-line">\n<summary>{escape(line.text)}</summary>\n'
              f"{_table(line.header, line.rows)}</details>\n")
    h += _paras([t.more]) + _paras(t.notes, "muted") + _paras(t.problems, "problem")
    return h + "</section>\n"


# the plot box inside a 720 x 240 view box: x from X0 to X1, percentile 1 at Y0, 0 at Y1
X0, X1, Y0, Y1 = 56.0, 704.0, 16.0, 200.0


def _y(q: float) -> float:
    return Y1 - (Y1 - Y0) * q


def _day(text: str) -> str:
    y, m, d = text.split("-")
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{int(d)} {months[int(m) - 1]} {y}"


def _label(x, y, text, anchor="middle", cls="chart-label") -> str:
    return f'<text class="{cls}" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}">{escape(text)}</text>\n'


def chart_block(c, lo: float, hi: float) -> str:
    h = f'<section class="chart">\n<h2>{escape(c.title)}</h2>\n'
    if not c.points:
        return h + _paras(c.problems, "problem") + "</section>\n"
    n = len(c.points)
    xs = [X0 + (X1 - X0) * i / (n - 1) if n > 1 else X0 for i in range(n)]
    g = (f'<svg class="chart-svg" viewBox="0 0 720 240" role="img" aria-label="{escape(c.title)}">\n'
         f"<title>{escape(c.title)}</title>\n")
    g += f'<rect class="chart-tenth" x="{X0:.1f}" y="{Y0:.1f}" width="{X1 - X0:.1f}" height="{_y(hi) - Y0:.1f}"/>\n'
    g += f'<rect class="chart-tenth" x="{X0:.1f}" y="{_y(lo):.1f}" width="{X1 - X0:.1f}" height="{Y1 - _y(lo):.1f}"/>\n'
    for y in (Y0, Y1):
        g += f'<line class="chart-axis" x1="{X0:.1f}" y1="{y:.1f}" x2="{X1:.1f}" y2="{y:.1f}"/>\n'
    for q in (lo, hi):
        g += f'<line class="chart-band" x1="{X0:.1f}" y1="{_y(q):.1f}" x2="{X1:.1f}" y2="{_y(q):.1f}"/>\n'
    for q, text in ((1.0, "1"), (hi, f"{hi:.2f}"), (0.5, "0.50"), (lo, f"{lo:.2f}"), (0.0, "0")):
        g += _label(X0 - 8, _y(q) + 4, text, "end")
    g += _label(X0, 220, _day(c.points[0][0]), "start") + _label(X1, 220, _day(c.points[-1][0]), "end")
    # Every year the chart covers is labelled once, on its own line below the end labels (Max, H5): the
    # first point's year ends at the left edge of the plot; each later year starts at a tick on its first
    # row, or ends there when the tick is within 30 px of the right edge, so labels never overlap or clip.
    g += _label(X0, 234, c.points[0][0][:4], "end")
    for i in range(1, n):
        if c.points[i][0][:4] != c.points[i - 1][0][:4]:
            g += f'<line class="chart-axis" x1="{xs[i]:.1f}" y1="{Y1:.1f}" x2="{xs[i]:.1f}" y2="{Y1 + 4:.1f}"/>\n'
            g += _label(xs[i], 234, c.points[i][0][:4], "end" if xs[i] > X1 - 30 else "start")
    segment = []
    for x, (_, q) in zip(xs + [None], c.points + ((None, None),)):
        if q is None:
            if segment:
                g += f'<polyline class="chart-line" points="{" ".join(segment)}"/>\n'
            segment = []
        else:
            segment.append(f"{x:.1f},{_y(q):.1f}")
    cx, cy = xs[-1], _y(c.points[-1][1])
    g += f'<circle class="chart-today" cx="{cx:.1f}" cy="{cy:.1f}" r="4"/>\n'
    ty = cy - 10 if cy > 40 else cy + 18
    g += _label(cx - 8, ty, c.today_label, "end", "chart-today-label") + "</svg>\n"
    h += g + _paras([c.caption]) + _paras(c.notes, "muted") + _paras([c.source], "muted")
    return h + _paras(c.problems, "problem") + "</section>\n"


def detail_body(back_href: str, back_label: str, heading: str, top: list, blocks: list, footer: list) -> str:
    """top: HTML blocks shown open above the closed ones; blocks: closed blocks, in page order;
    footer: the footer sentences."""
    b = f'<p><a class="button" href="{escape(back_href)}">{escape(back_label)}</a></p>\n<h1>{escape(heading)}</h1>\n'
    b += "".join(top) + "".join(blocks)
    return b + '<footer id="footer">\n' + "".join(f"<p>{escape(s)}</p>\n" for s in footer) + "</footer>\n"
