"""Helpers for inventory tests.

Everything built here is SYNTHETIC test data (made-up stocks on real calendar dates, a
made-up index page, Table 4 file and PDF in EIA's layouts), never EIA data.
"""
from __future__ import annotations

import zlib
from datetime import date, timedelta

import pytest
import xlrd

from crude_dashboard.core import paths

RAW_WPSR = paths.raw_dir("eia_wpsr")
RAW_CHECKS = paths.raw_dir("eia_wpsr_checks")
requires_raw = pytest.mark.skipif(
    not (RAW_WPSR / "pet_stoc_wstk_dcu_nus_w.xls").is_file(),
    reason="data/raw/eia_wpsr/ not present (data/ is gitignored)")

E, T, N, D = (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_TEXT, xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE)
EPOCH = date(1899, 12, 30)  # xlrd datemode 0


def xl(d: date) -> float:
    return float((d - EPOCH).days)


def contents_rows(title="Test Stocks", release="11/18/2026", latest="11/13/2026", n=2):
    """SYNTHETIC Contents sheet, 16 x 7, EIA's cell positions."""
    rows = [[(E, "")] * 7 for _ in range(16)]
    put = {(1, 1): (T, "Workbook Contents"), (2, 1): (T, title), (5, 1): (T, "Worksheet Name"),
           (5, 2): (T, "Description"), (5, 3): (T, "# Of Series"), (5, 4): (T, "Frequency"),
           (5, 5): (T, "Latest Data for"), (6, 1): (T, "Data 1"), (6, 2): (T, title),
           (6, 3): (N, float(n)), (6, 4): (T, "Weekly"), (6, 5): (T, latest),
           (8, 1): (T, "Release Date:"), (8, 2): (T, release)}
    for (r, c), v in put.items():
        rows[r] = list(rows[r])
        rows[r][c] = v
    return rows


def data_rows(title, ids, names, weeks, values):
    """SYNTHETIC Data 1 sheet. values[i][j] is the value of ids[j] in weeks[i] (None = blank)."""
    w = 1 + len(ids)
    rows = [[(T, "Back to Contents"), (T, f"Data 1: {title} ")] + [(E, "")] * (w - 2),
            [(T, "Sourcekey")] + [(T, i) for i in ids],
            [(T, "Date")] + [(T, n) for n in names]]
    for d, vals in zip(weeks, values):
        rows.append([(D, xl(d))] + [(E, "") if v is None else (N, float(v)) for v in vals])
    return rows


def fridays(start: date, n: int) -> list[date]:
    return [start + timedelta(days=7 * k) for k in range(n)]


# ---- issue index (SYNTHETIC page in the layout of EIA's archive page)

def _pair(release: date | None, week_text: str = "", data_folder: date | None = None, ext="php"):
    if release is None:
        return "<td>&nbsp;</td>\n<td>&nbsp;</td>\n"
    folder = data_folder or release
    sfx = "_data" if data_folder else ""
    f = f"{folder.year}_{folder.month:02d}_{folder.day:02d}{sfx}"
    href = f"/petroleum/supply/weekly/archive/{folder.year}/{f}/wpsr_{f}.{ext}"
    return f'<td><a href="{href}">{release.day}</a></td>\n<td>{week_text}</td>\n'


def index_block(years: list, rows: list, *, drop_tr_on_row: int | None = None) -> str:
    """rows: [(month label or "", [pair cells ...])], pair cells from index_pair()."""
    ycells = "".join(f'<td colspan="2"><strong>{y}</strong></td>' if y else
                     '<td colspan="2"><!--strong>2099</strong--></td>' for y in years)
    head = "".join("<td>Release date</td><td>Data ending</td>" if y else
                   "<td><!--Release date--></td><td><!--Data ending--></td>" for y in years)
    out = [f'<thead id="{years[0]}"><tr><th colspan="5"><a name="x"></a>{years[0]}</th></tr></thead>',
           f"<tr><td></td>{ycells}</tr>", f"<tr><td></td>{head}</tr>"]
    for k, (label, pairs) in enumerate(rows):
        body = f"<td>{label}</td>\n" + "".join(pairs)
        out.append(body + "</tr>" if k == drop_tr_on_row else f"<tr>{body}</tr>")
    return "\n".join(out)


def index_pair(release, week_text="", data_folder=None, ext="php"):
    return _pair(release, week_text, data_folder, ext)


def index_page(*blocks: str) -> str:
    return ("<html><body><table class='other'><tr><td>not this table</td></tr></table>"
            '<table class="contable" style="height: 100%;">' + "\n".join(blocks) +
            "</table><p>footer</p></body></html>")


# ---- Table 4 CSV (SYNTHETIC values)

T4_ROWS = [
    "Crude Oil", "Commercial (Excluding SPR)", "East Coast (PADD 1)", "Midwest (PADD 2)",
    "Cushing", "Gulf Coast (PADD 3)", "Rocky Mountain (PADD 4)", "West Coast (PADD 5)",
    "Alaska In-Transit", "SPR", "Total Motor Gasoline", "Reformulated", "Conventional",
    "Blending Components", "Fuel Ethanol", "Kerosene-Type Jet Fuel", "Distillate Fuel Oil",
    "15 ppm sulfur and Under", "> 15 ppm to 500 ppm sulfur", "> 500 ppm sulfur",
    "Residual Fuel Oil", "Propane/Propylene", "Other Oils", "Unfinished Oils",
    "Total Stocks (Including SPR)", "Total Stocks (Excluding SPR)",
]


def table4_text(latest: date, values: dict | None = None, dash_rows=(),
                prev_values: dict | None = None) -> str:
    """SYNTHETIC Table 4 CSV; values in thousand barrels (default 1,000 + row number);
    previous-week values from prev_values (default 1,000)."""
    def md(d):
        return f"{d.month}/{d.day}/{d.year % 100:02d}"
    prev = latest - timedelta(days=7)
    ya, y2 = latest - timedelta(days=364), latest - timedelta(days=728)
    lines = [f'"STUB_1","{md(latest)}","{md(prev)}","Difference","{md(ya)}","Percent Change",'
             f'"{md(y2)}","Percent Change"']
    for k, r in enumerate(T4_ROWS):
        v = (values or {}).get(r, 1000 + k)
        s = "–" if r in dash_rows else f"{v / 1000:,.3f}"
        label = r + " " if r == "Other Oils" else r
        p = f"{(prev_values or {}).get(r, 1000) / 1000:,.3f}"
        lines.append(f'"{label}","{s}","{p}","0.000","1.000","0.000","{s}","0.000"')
    return "\r\n".join(lines) + "\r\n"


# ---- PDF with ToUnicode maps (SYNTHETIC, the structure Chrome writes)

def tiny_pdf(text1: str, text2: str, missing_code=False) -> bytes:
    """Two fonts: F1 one-byte codes (code = ord - 32), F2 two-byte codes (code = ord)."""
    def cmap(width, pairs):
        lo, hi = ("00", "FF") if width == 2 else ("0000", "FFFF")
        body = "".join(f"<{c:0{width}X}> <{ord(ch):04X}>\n" for c, ch in pairs)
        return (f"begincmap\n1 begincodespacerange\n<{lo}> <{hi}>\nendcodespacerange\n"
                f"{len(pairs)} beginbfchar\n{body}endbfchar\nendcmap").encode()
    chars1 = sorted(set(text1))
    if missing_code:
        chars1 = chars1[1:]
    map1 = cmap(2, [(ord(c) - 32, c) for c in chars1])
    map2 = cmap(4, [(ord(c), c) for c in sorted(set(text2))])
    show1 = "".join(f"{ord(c) - 32:02X}" for c in text1)
    show2 = "".join(f"{ord(c):04X}" for c in text2)
    content = f"BT /f-0-0 12 Tf <{show1}> Tj 0 -14 Td /f-1-0 12 Tf [<{show2}> -20 <>] TJ ET".encode()

    def stream(raw):
        z = zlib.compress(raw)
        return b"<</Filter /FlateDecode /Length %d>>\nstream\n" % len(z) + z + b"\nendstream"
    objs = {1: b"<</Type /Catalog>>", 2: b"<</Type /Page /Resources <</Font <</f-0-0 3 0 R /f-1-0 4 0 R>> >> >>",
            3: b"<</Type /Font /Subtype /Type3 /ToUnicode 5 0 R>>",
            4: b"<</Type /Font /Subtype /Type0 /ToUnicode 6 0 R>>",
            5: stream(map1), 6: stream(map2), 7: stream(content)}
    out = b"%PDF-1.4\n"
    for n, body in objs.items():
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    return out + b"%%EOF\n"
