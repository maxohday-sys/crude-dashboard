"""Weekly revision check: compare an archived COT file with a new download.

Small synthetic files built from the committed 2011-09-06 fixture rows, re-dated to
consecutive Tuesdays. Both series (FutOnly and Combined) are compared, using the
loader's column rules against the 2011 reference header in tests/fixtures/ice_cot/.
"""
from datetime import date, timedelta

import pytest

from crude_dashboard.indicators.positioning import check_revisions as cr
from crude_dashboard.indicators.positioning import loader
from crude_dashboard.indicators.positioning.loader import DataError

from .conftest import FIXTURE_DIR, RAW_COT_DIR, with_date, write_csv

FO_NAME = "ICE Brent Crude Futures and Options - ICE Futures Europe"
WEEKS = [date(2026, 9, 22) + timedelta(days=7 * i) for i in range(4)]  # Tuesdays
MM_LONG = "M_Money_Positions_Long_All"


def rows_for(header, fut, comb, weeks, edits=()):
    """FutOnly + Combined row per week; edits: (week, kind, column, value)."""
    out = []
    for d in weeks:
        f = with_date(header, fut, d)
        c = with_date(header, comb, d, market=FO_NAME)
        for wk, kind, col, val in edits:
            if wk == d:
                (f if kind == "FutOnly" else c)[header.index(col)] = str(val)
        out += [f, c]
    return out


def write(path, header, rows):
    write_csv(path, header, rows)
    return path


@pytest.fixture
def files(tmp_path, fixture_rows):
    header, fut, comb = fixture_rows

    def make(old_weeks=WEEKS, new_weeks=WEEKS, edits=(), new_header=None, year=2026):
        old = write(tmp_path / f"COTHist{year}_asof_old.csv", header, rows_for(header, fut, comb, old_weeks))
        nh = new_header or header
        new = write(tmp_path / f"COTHist{year}_asof_new.csv", nh, rows_for(nh, fut, comb, new_weeks, edits))
        return old, new
    return make


def check(old, new):
    return cr.compare(old, new, ref_dir=FIXTURE_DIR)


def test_identical_files(files):
    res = check(*files())
    assert res.compared == {"FutOnly": 4, "Combined": 4}
    assert res.added == {"FutOnly": [], "Combined": []}
    assert res.missing == {"FutOnly": [], "Combined": []}
    assert res.changes == []
    assert res.ok


def test_one_changed_value(files, fixture_rows):
    header, fut, _ = fixture_rows
    old_val = int(fut[header.index(MM_LONG)])
    res = check(*files(edits=[(WEEKS[-1], "FutOnly", MM_LONG, old_val + 5)]))
    assert res.changes == [cr.Change("FutOnly", WEEKS[-1], "m_money_long", MM_LONG, old_val, old_val + 5)]
    assert not res.ok


def test_changed_old_row(files, fixture_rows):
    header, _, comb = fixture_rows
    col = "Open_Interest_All"
    old_val = int(comb[header.index(col)])
    res = check(*files(edits=[(WEEKS[0], "Combined", col, old_val - 1)]))
    assert res.changes == [cr.Change("Combined", WEEKS[0], "open_interest", col, old_val, old_val - 1)]
    assert not res.ok


def test_new_row_only(files):
    new_week = WEEKS[-1] + timedelta(days=7)
    res = check(*files(new_weeks=WEEKS + [new_week]))
    assert res.compared == {"FutOnly": 4, "Combined": 4}
    assert res.added == {"FutOnly": [new_week], "Combined": [new_week]}
    assert res.changes == [] and res.ok


def test_values_in_new_only_weeks_are_ignored(files):
    new_week = WEEKS[-1] + timedelta(days=7)
    res = check(*files(new_weeks=WEEKS + [new_week], edits=[(new_week, "FutOnly", MM_LONG, 1)]))
    assert res.changes == [] and res.ok


def test_missing_old_row(files):
    res = check(*files(new_weeks=[WEEKS[0], *WEEKS[2:]]))
    assert res.missing == {"FutOnly": [WEEKS[1]], "Combined": [WEEKS[1]]}
    assert res.compared == {"FutOnly": 3, "Combined": 3}
    assert not res.ok


def test_2021_swap_rename_is_not_a_revision(files, fixture_rows):
    header = fixture_rows[0]
    renamed = [h.replace("Swap__Positions_", "Swap_Positions_") for h in header]
    assert renamed != header  # the fixture header has the 2011 double-underscore names
    weeks = [date(2021, 1, 5) + timedelta(days=7 * i) for i in range(3)]
    res = check(*files(old_weeks=weeks, new_weeks=weeks, new_header=renamed, year=2021))
    assert res.compared == {"FutOnly": 3, "Combined": 3}
    assert res.changes == [] and res.ok


def test_unmapped_date_text_padding_is_not_a_revision(files, fixture_rows, tmp_path):
    """ICE zero-pads the MM/DD/YYYY text column in some downloads (A29)."""
    header, fut, comb = fixture_rows
    old, _ = files()
    rows = rows_for(header, fut, comb, WEEKS)
    i = header.index("As_of_Date_Form_MM/DD/YYYY")
    for r in rows:
        m, d, y = r[i].split("/")
        r[i] = f"{int(m):02d}/{int(d):02d}/{y}"
    new = write(tmp_path / "COTHist2026_asof_padded.csv", header, rows)
    assert check(old, new).ok


def test_files_need_a_year_in_the_name(tmp_path, fixture_rows):
    header, fut, comb = fixture_rows
    bad = write(tmp_path / "brent_old.csv", header, rows_for(header, fut, comb, WEEKS))
    with pytest.raises(DataError, match="COTHist"):
        check(bad, bad)


def test_rows_must_match_the_file_year(files):
    with pytest.raises(DataError, match="file year"):
        check(*files(year=2025))


# --- command line ---------------------------------------------------------------

def run_main(capsys, old, new):
    code = cr.main([str(old), str(new), "--ref-dir", str(FIXTURE_DIR)])
    return code, capsys.readouterr().out


def test_main_clean(files, capsys):
    old, new = files(new_weeks=WEEKS + [WEEKS[-1] + timedelta(days=7)])
    code, out = run_main(capsys, old, new)
    assert code == 0
    assert "weeks compared: 4" in out and "weeks added: 1" in out
    assert "changed values: 0" in out and "old weeks missing: 0" in out
    assert "NO REVISIONS" in out


def test_main_reports_each_change(files, fixture_rows, capsys):
    header, fut, _ = fixture_rows
    old_val = int(fut[header.index(MM_LONG)])
    code, out = run_main(capsys, *files(edits=[(WEEKS[1], "FutOnly", MM_LONG, old_val + 5)]))
    assert code == 1
    assert "changed values: 1" in out
    assert f"FutOnly  {WEEKS[1]}  m_money_long ({MM_LONG})  old {old_val}  new {old_val + 5}" in out
    assert "REVISIONS FOUND" in out


def test_main_reports_missing_weeks(files, capsys):
    code, out = run_main(capsys, *files(new_weeks=WEEKS[1:]))
    assert code == 1
    assert "old weeks missing: 1" in out and str(WEEKS[0]) in out


def test_main_load_error_exits_2(tmp_path, capsys):
    (tmp_path / "x.csv").write_text("a,b\n1,2\n")
    code = cr.main([str(tmp_path / "x.csv"), str(tmp_path / "x.csv"), "--ref-dir", str(FIXTURE_DIR)])
    assert code == 2
    assert "CHECK FAILED" in capsys.readouterr().err


def test_files_are_not_modified(files, capsys):
    old, new = files()
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (old, new)]
    run_main(capsys, old, new)
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in (old, new)] == before


def test_load_file_matches_directory_load(cfg):
    """The single-file loader gives the same rows as the directory loader."""
    one = loader.load_file(FIXTURE_DIR / "COTHist2011.csv", cfg, ref_dir=FIXTURE_DIR)
    full = loader.load(FIXTURE_DIR, cfg)
    assert one.futonly.equals(full.futonly) and one.combined.equals(full.combined)
