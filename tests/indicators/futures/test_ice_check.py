"""ICE daily market report PDFs: reader and M1/M2 comparison, on SYNTHETIC PDFs.

The synthetic files copy the text layout of ICE's "Futures Daily Market Report for ICE
Brent Futures" (one Tm + Tj per cell, FlateDecode streams) with made-up numbers: every
settlement is an invented 50.xx figure, not a real price (A121).
"""
import zlib
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import ice_check

TITLE = "Futures Daily Market Report for ICE Brent Futures"
HEAD = [(130.99, "MONTH"), (377.06, "SETTLE"), (185.03, "OPEN#"), (306.64, "CLOSE#"),
        (354.08, "PRICE"), (394.8, "CHANGE"), (548.89, "CHANGE")]
FULL_X = [74.74, 133.88, 186.45, 227.06, 266.29, 310.16, 354.04, 403.76, 459.23, 510.23, 567.94,
          613.16, 641.33, 673.88, 721.01]
SHORT_X = [74.74, 134.51, 356.14, 403.76, 467.55, 514.39, 576.67, 613.16, 641.33, 692.63, 729.34]


def cell(font, x, y, text):
    return f"BT\n/{font} 7.5 Tf\n1 0 0 1 {x} {y} Tm\n({text})Tj\nET\n"


def page(rows, day="12-Oct-2026", title=TITLE, head=HEAD, first=True):
    s = "q\n"
    if first:
        s += cell("F1", 42, 560.92, title) + cell("F1", 42, 548.44, day)
    s += "".join(cell("F1", x, 504.19, t) for x, t in head)
    if first:
        s += cell("F1", 45.38, 481.8, "B-Brent Crude Future")
    y = 465.41
    for r in rows:
        xs = SHORT_X if len(r) == 11 else FULL_X
        s += "".join(cell("F2", x, y, t) for x, t in zip(xs, r))
        y -= 16
    return s + "Q\n"


def full_row(month, settle):
    return ["B", month, "1.00", "2.00", "0.50", "1.50", settle, "0.10", "1,000", "2,000", "5", "0",
            "0", "0", "10"]


def short_row(month, settle):
    return ["B", month, settle, "0.10", "100", "2,000", "5", "0", "0", "0", "100"]


def write_pdf(path, pages):
    body = b"%PDF-1.5\n"
    for i, p in enumerate(pages):
        z = zlib.compress(p.encode("latin-1"))
        body += f"{i + 4} 0 obj\n<</Filter/FlateDecode/Length {len(z)}>>stream\n".encode() + z + b"\nendstream\nendobj\n"
    path.write_bytes(body + b"%%EOF\n")
    return path


ROWS = [full_row("Dec26", "50.11"), full_row("Jan27", "50.22"), short_row("Jan28", "50.33")]


def test_reads_date_and_settlements(tmp_path):
    p = write_pdf(tmp_path / "B_2026_10_12.pdf", [page(ROWS)])
    r = ice_check.read_pdf(p)
    assert r.date == date(2026, 10, 12)
    assert r.settle == {"COZ26": 50.11, "COF27": 50.22, "COF28": 50.33}
    assert len(r.sha256) == 64


def test_rows_over_several_pages(tmp_path):
    p = write_pdf(tmp_path / "B_2026_10_12.pdf",
                  [page(ROWS[:2]), page([short_row("Feb28", "50.44")], first=False)])
    assert ice_check.read_pdf(p).settle["COG28"] == 50.44


def test_filename_with_copy_suffix(tmp_path):
    p = write_pdf(tmp_path / "B_2026_10_12 (1).pdf", [page(ROWS)])
    assert ice_check.read_pdf(p).date == date(2026, 10, 12)


def test_filename_date_must_match_report_date(tmp_path):
    p = write_pdf(tmp_path / "B_2026_10_13.pdf", [page(ROWS)])
    with pytest.raises(DataError, match="2026-10-12"):
        ice_check.read_pdf(p)


def test_wrong_title_stops(tmp_path):
    p = write_pdf(tmp_path / "B_2026_10_12.pdf", [page(ROWS, title="Options Daily Market Report")])
    with pytest.raises(DataError, match="title"):
        ice_check.read_pdf(p)


def test_unexpected_cell_count_stops(tmp_path):
    bad = full_row("Dec26", "50.11")[:-1]  # 14 cells
    p = write_pdf(tmp_path / "B_2026_10_12.pdf", [page([bad])])
    with pytest.raises(DataError, match="14 cells"):
        ice_check.read_pdf(p)


def test_settle_outside_its_column_stops(tmp_path):
    head = [(x if t != "CLOSE#" else 360.0, t) for x, t in HEAD]  # settle no longer right of CLOSE#
    p = write_pdf(tmp_path / "B_2026_10_12.pdf", [page(ROWS, head=head)])
    with pytest.raises(DataError, match="settle"):
        ice_check.read_pdf(p)


def test_bad_settle_text_stops(tmp_path):
    p = write_pdf(tmp_path / "B_2026_10_12.pdf", [page([full_row("Dec26", "50.1")])])
    with pytest.raises(DataError, match="50.1"):
        ice_check.read_pdf(p)


def test_duplicate_month_stops(tmp_path):
    p = write_pdf(tmp_path / "B_2026_10_12.pdf", [page([ROWS[0], ROWS[0]])])
    with pytest.raises(DataError, match="twice"):
        ice_check.read_pdf(p)


def test_no_rows_stops(tmp_path):
    p = write_pdf(tmp_path / "B_2026_10_12.pdf", [page([])])
    with pytest.raises(DataError, match="no contract rows"):
        ice_check.read_pdf(p)


def _ranks(rows):
    return pd.DataFrame(rows, columns=["date", "rank", "ticker", "px_last"])


def test_compare_match_and_mismatch(tmp_path):
    write_pdf(tmp_path / "B_2026_10_12.pdf", [page(ROWS)])
    write_pdf(tmp_path / "B_2026_10_13.pdf", [page(ROWS, day="13-Oct-2026")])
    ranks = _ranks([(date(2026, 10, 12), 1, "COZ26", 50.11), (date(2026, 10, 12), 2, "COF27", 50.22),
                    (date(2026, 10, 13), 1, "COZ26", 50.11), (date(2026, 10, 13), 2, "COF27", 50.27)])
    res = ice_check.compare(ranks, tmp_path, ranks_checked=(1, 2), min_dates=1)
    assert [(c.date, c.rank, c.ticker, c.ours, c.ice, c.match) for c in res.checks] == [
        (date(2026, 10, 12), 1, "COZ26", 50.11, 50.11, True),
        (date(2026, 10, 12), 2, "COF27", 50.22, 50.22, True),
        (date(2026, 10, 13), 1, "COZ26", 50.11, 50.11, True),
        (date(2026, 10, 13), 2, "COF27", 50.27, 50.22, False)]
    assert res.dates_matched == [date(2026, 10, 12)]
    assert not res.ok


def test_compare_needs_min_dates(tmp_path):
    write_pdf(tmp_path / "B_2026_10_12.pdf", [page(ROWS)])
    ranks = _ranks([(date(2026, 10, 12), 1, "COZ26", 50.11), (date(2026, 10, 12), 2, "COF27", 50.22)])
    assert ice_check.compare(ranks, tmp_path, (1, 2), min_dates=1).ok
    assert not ice_check.compare(ranks, tmp_path, (1, 2), min_dates=3).ok


def test_compare_contract_missing_from_pdf_is_a_mismatch(tmp_path):
    write_pdf(tmp_path / "B_2026_10_12.pdf", [page(ROWS)])
    ranks = _ranks([(date(2026, 10, 12), 1, "COH27", 50.99)])
    res = ice_check.compare(ranks, tmp_path, (1,), min_dates=1)
    assert res.checks[0].ice is None and not res.checks[0].match and not res.ok


def test_compare_pdf_date_not_in_series_is_listed(tmp_path):
    write_pdf(tmp_path / "B_2026_10_12.pdf", [page(ROWS)])
    res = ice_check.compare(_ranks([]), tmp_path, (1, 2), min_dates=1)
    assert res.dates_not_in_series == [date(2026, 10, 12)] and not res.ok


def test_compare_reads_nothing_else_and_writes_nothing(tmp_path):
    write_pdf(tmp_path / "B_2026_10_12.pdf", [page(ROWS)])
    (tmp_path / "notes.txt").write_text("not a report")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    ranks = _ranks([(date(2026, 10, 12), 1, "COZ26", 50.11)])
    ice_check.compare(ranks, tmp_path, (1,), min_dates=1)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_no_pdfs_stops(tmp_path):
    with pytest.raises(DataError, match="no ICE report"):
        ice_check.compare(_ranks([]), tmp_path, (1,), min_dates=1)


# --- command line (exit codes) ---------------------------------------------------

def _two_dates(tmp_path):
    write_pdf(tmp_path / "B_2026_10_12.pdf", [page(ROWS)])
    write_pdf(tmp_path / "B_2026_10_13.pdf", [page(ROWS, day="13-Oct-2026")])
    return [(date(2026, 10, d), k, t, px) for d in (12, 13) for k, t, px in
            ((1, "COZ26", 50.11), (2, "COF27", 50.22), (3, "COF28", 50.33))]


def test_main_exit_0_on_pass(tmp_path, capsys):
    ranks = _ranks(_two_dates(tmp_path))
    assert ice_check.main([], ranks=ranks, pdf_dir=tmp_path, min_dates=2) == 0
    out = capsys.readouterr().out
    assert "RESULT: PASS" in out and " M3 " not in out  # default: M1 and M2 only


def test_main_ranks_option(tmp_path, capsys):
    ranks = _ranks(_two_dates(tmp_path))
    assert ice_check.main(["--ranks", "3"], ranks=ranks, pdf_dir=tmp_path, min_dates=2) == 0
    assert "COF28" in capsys.readouterr().out


def test_main_exit_1_on_mismatch(tmp_path, capsys):
    rows = _two_dates(tmp_path)
    rows[0] = (rows[0][0], 1, "COZ26", 50.10)
    assert ice_check.main([], ranks=_ranks(rows), pdf_dir=tmp_path, min_dates=1) == 1
    assert "RESULT: FAIL" in capsys.readouterr().out


def test_main_exit_1_on_too_few_dates(tmp_path):
    ranks = _ranks(_two_dates(tmp_path))
    assert ice_check.main([], ranks=ranks, pdf_dir=tmp_path, min_dates=3) == 1


def test_main_exit_2_on_unreadable_pdf(tmp_path, capsys):
    (tmp_path / "B_2026_10_12.pdf").write_bytes(b"%PDF-1.5\nnot a report\n")
    assert ice_check.main([], ranks=_ranks([]), pdf_dir=tmp_path, min_dates=1) == 2
    assert "CHECK FAILED" in capsys.readouterr().err


def test_main_exit_2_when_pull_missing(tmp_path, capsys):
    from crude_dashboard.indicators.futures import loader
    cfg = dict(loader.load_config(), source_dir="no_such_source_for_test")
    assert ice_check.main([], cfg=cfg, pdf_dir=tmp_path) == 2
    assert "CHECK FAILED" in capsys.readouterr().err
