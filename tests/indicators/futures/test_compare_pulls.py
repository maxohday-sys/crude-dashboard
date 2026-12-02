"""Pull comparison (spec pull procedure step 6). SYNTHETIC workbooks except the
real-data tests at the end, which skip when data/ is absent."""
import builtins
import hashlib
import io
import shutil
from datetime import date

import openpyxl
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import compare_pulls as cp
from crude_dashboard.indicators.futures import loader

from .conftest import NA, REAL_PULL, SYN_AS_OF, SYN_EXPIRY, syn_blocks, syn_cfg, write_pull

OLD_AS_OF = date(2012, 2, 10)


def pulls(tmp_path, new_blocks=None, old_blocks=None, new_expiry=None, old_expiry=None,
          old_as_of=OLD_AS_OF):
    old = write_pull(tmp_path / "old", old_blocks if old_blocks is not None else syn_blocks(old_as_of),
                     as_of=old_as_of, expiry=old_expiry)
    new = write_pull(tmp_path / "new", new_blocks, expiry=new_expiry)
    return old, new


def compare(old, new):
    return cp.compare(old, new, syn_cfg())


def find(blocks, t, d):
    return [r for r in blocks[t] if r[0] == d][0]


def test_identical_pulls(tmp_path):
    p = write_pull(tmp_path)
    res = compare(p, p)
    n = sum(len(b) for b in syn_blocks().values())
    assert (res.contracts_compared, res.rows_compared) == (3, n)
    assert res.added == [] and res.missing == [] and res.changes == [] and res.filled == []
    assert res.expiry_changes == [] and res.ok


def test_new_rows_are_added_not_errors(tmp_path):
    old, new = pulls(tmp_path)
    res = compare(old, new)
    # 13 and 14 Feb 2012 exist only in the new pull, for COH12 (COF12, COG12 expired)
    assert res.added == [("COH12", date(2012, 2, 13)), ("COH12", date(2012, 2, 14))]
    assert res.missing == [] and res.changes == [] and res.ok


@pytest.mark.parametrize("col,field,new_val", [(1, "PX_LAST", 999.5), (2, "PX_VOLUME", 4321),
                                               (3, "OPEN_INT", 8765)])
def test_changed_value_is_a_revision(tmp_path, col, field, new_val):
    b = syn_blocks()
    d = date(2012, 1, 10)
    row = find(b, "COG12", d)
    old_val = row[col]
    row[col] = new_val
    old, new = pulls(tmp_path, new_blocks=b)
    res = compare(old, new)
    assert res.changes == [cp.Change("COG12", d, field, old_val, new_val)]
    assert not res.ok


def test_blank_became_value_reported_not_error(tmp_path):
    b = syn_blocks(OLD_AS_OF)
    d = date(2012, 1, 20)
    find(b, "COH12", d)[3] = NA  # old pull had no open interest that day
    old, new = pulls(tmp_path, old_blocks=b)
    res = compare(old, new)
    new_oi = find(syn_blocks(), "COH12", d)[3]
    assert res.filled == [cp.Change("COH12", d, "OPEN_INT", None, new_oi)]
    assert res.changes == [] and res.ok


def test_value_became_blank_is_a_revision(tmp_path):
    b = syn_blocks()
    d = date(2012, 1, 20)
    row = find(b, "COH12", d)
    old_vol = row[2]
    row[2] = NA
    old, new = pulls(tmp_path, new_blocks=b)
    res = compare(old, new)
    assert res.changes == [cp.Change("COH12", d, "PX_VOLUME", old_vol, None)]
    assert not res.ok


def test_missing_old_row_is_an_error(tmp_path):
    b = syn_blocks()
    d = date(2012, 1, 20)
    b["COH12"] = [r for r in b["COH12"] if r[0] != d]
    old, new = pulls(tmp_path, new_blocks=b)
    res = compare(old, new)
    assert res.missing == [("COH12", d)] and res.changes == []
    assert not res.ok


def test_changed_expiry_is_an_error(tmp_path):
    exp = dict(SYN_EXPIRY, COH12=date(2012, 2, 15))
    b = syn_blocks()
    old, new = pulls(tmp_path, new_expiry=exp, new_blocks=b)
    res = compare(old, new)
    assert res.expiry_changes == [("COH12", date(2012, 2, 14), date(2012, 2, 15))]
    assert not res.ok


def test_old_pull_with_fewer_tickers(tmp_path):
    """Before a table extension the old pull ends at an earlier ticker; the new
    contract's rows are all added."""
    old_exp = {t: e for t, e in SYN_EXPIRY.items() if t != "COH12"}
    old_b = {t: r for t, r in syn_blocks(OLD_AS_OF).items() if t != "COH12"}
    old, new = pulls(tmp_path, old_blocks=old_b, old_expiry=old_exp)
    res = compare(old, new)
    assert res.contracts_compared == 2 and res.contracts_added == ["COH12"]
    assert len(res.added) == len(syn_blocks()["COH12"]) and res.ok


def test_old_ticker_missing_in_new_is_an_error(tmp_path):
    new_exp = {t: e for t, e in SYN_EXPIRY.items() if t != "COH12"}
    new_b = {t: r for t, r in syn_blocks().items() if t != "COH12"}
    old, new = pulls(tmp_path, new_blocks=new_b, new_expiry=new_exp)
    res = compare(old, new)
    assert res.contracts_missing == ["COH12"]
    assert len(res.missing) == len(syn_blocks(OLD_AS_OF)["COH12"]) and not res.ok


# --- command line ------------------------------------------------------------------

def run(capsys, *args, cfg=None):
    code = cp.main([str(a) for a in args], cfg=cfg or syn_cfg())
    return code, capsys.readouterr()


def test_main_identical_exits_0(tmp_path, capsys):
    p = write_pull(tmp_path)
    code, out = run(capsys, p, p)
    assert code == 0
    for line in ("contracts compared: 3", f"rows compared: {sum(len(b) for b in syn_blocks().values())}",
                 "rows added: 0", "old rows missing: 0", "changed values: 0"):
        assert line in out.out
    assert "RESULT: NO REVISIONS" in out.out


def test_main_added_rows_only_exits_0(tmp_path, capsys):
    old, new = pulls(tmp_path)
    code, out = run(capsys, old, new)
    assert code == 0 and "rows added: 2" in out.out


def test_main_change_exits_1_and_prints_it(tmp_path, capsys):
    b = syn_blocks()
    row = find(b, "COG12", date(2012, 1, 10))
    old_px, row[1] = row[1], 999.5
    old, new = pulls(tmp_path, new_blocks=b)
    code, out = run(capsys, old, new)
    assert code == 1
    assert f"COG12  2012-01-10  PX_LAST  old {old_px}  new 999.5" in out.out
    assert "REVISIONS FOUND" in out.out


def test_main_missing_row_exits_1(tmp_path, capsys):
    b = syn_blocks()
    b["COH12"] = [r for r in b["COH12"] if r[0] != date(2012, 1, 20)]
    old, new = pulls(tmp_path, new_blocks=b)
    code, out = run(capsys, old, new)
    assert code == 1 and "OLD ROWS MISSING" in out.out
    assert "COH12  2012-01-20" in out.out


def test_main_layout_error_exits_2(tmp_path, capsys):
    old = write_pull(tmp_path / "old", as_of=OLD_AS_OF, blocks=syn_blocks(OLD_AS_OF),
                     edit=lambda wb: wb["Pull"].cell(2, 2, "PRICE"))
    new = write_pull(tmp_path / "new")
    code, out = run(capsys, old, new)
    assert code == 2 and "CHECK FAILED" in out.err


def test_main_old_after_new_exits_2(tmp_path, capsys):
    old, new = pulls(tmp_path)
    code, out = run(capsys, new, old)
    assert code == 2 and "CHECK FAILED" in out.err


def test_files_are_never_written(tmp_path, capsys, monkeypatch):
    b = syn_blocks()
    find(b, "COG12", date(2012, 1, 10))[1] = 999.5
    old, new = pulls(tmp_path, new_blocks=b)
    files = sorted(p for p in tmp_path.rglob("*") if p.is_file())
    before = [(p, hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in files]
    opened = []
    real_open = builtins.open

    def spy(file, mode="r", *a, **k):
        opened.append((str(file), mode))
        return real_open(file, mode, *a, **k)

    cfg = syn_cfg()  # read config.toml before the spy starts
    # builtins.open covers hashing; io.open is what zipfile (openpyxl) calls
    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy)
    run(capsys, old, new, cfg=cfg)
    monkeypatch.undo()
    assert opened, "the spy saw no file opens"
    assert all(set(m) <= {"r", "b"} for _, m in opened), opened
    assert {f for f, _ in opened} == {str(old), str(new)}
    # each workbook was opened by openpyxl (zipfile, mode "rb") as well as hashed
    assert sum(1 for f, _ in opened if f == str(new)) >= 3, opened
    after = [(p, hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
             for p in sorted(p for p in tmp_path.rglob("*") if p.is_file())]
    assert after == before


# --- real pull (skipped when data/ is absent) ------------------------------------

ARCHIVE_COPY = REAL_PULL.parent.parent / "bloomberg_archive" / REAL_PULL.name
REAL_SHA256 = "3fa4d34cfdb7b8f5fadd0324fb60df2e2035c63b883cb20b94fffa57df4cde3c"  # the 27 Nov 2026 pull (19 Nov: f8c1824e...)
OLD_SHA256 = "4b4b0ce107dac1d08c70be558d303b1df99b99a176f4ee64fb7fc35cb3abd8dd"  # the 28 Oct 2026 pull (archive)


# --- layout-only reader ------------------------------------------------------------

def test_read_workbook_needs_no_archive_or_csv(tmp_path):
    p = write_pull(tmp_path, archive=False)
    (p.parent / "contract_tickers.csv").unlink()
    raw = loader.read_workbook(p, syn_cfg())
    assert [c.ticker for c in raw.contracts] == ["COF12", "COG12", "COH12"]
    assert raw.n_rows == sum(len(b) for b in syn_blocks().values())


def test_read_workbook_table_must_start_at_first_ticker(tmp_path):
    exp = {t: e for t, e in SYN_EXPIRY.items() if t != "COF12"}
    b = {t: r for t, r in syn_blocks().items() if t != "COF12"}
    p = write_pull(tmp_path, b, expiry=exp)
    with pytest.raises(DataError, match="COF12"):
        loader.read_workbook(p, syn_cfg())


def test_main_contract_missing_named_in_result(tmp_path, capsys):
    new_exp = {t: e for t, e in SYN_EXPIRY.items() if t != "COH12"}
    new_b = {t: r for t, r in syn_blocks().items() if t != "COH12"}
    old, new = pulls(tmp_path, new_blocks=new_b, new_expiry=new_exp)
    code, out = run(capsys, old, new)
    assert code == 1 and "CONTRACTS MISSING" in out.out


def test_main_empty_block_contract_missing_exits_1(tmp_path, capsys):
    """An empty block (like COJ28-COZ28 in the real pull) dropped from the new table:
    no rows go missing, but the contract does."""
    old_b = syn_blocks(OLD_AS_OF)
    old_b["COH12"] = []
    old = write_pull(tmp_path / "old", old_b, as_of=OLD_AS_OF)
    new_exp = {t: e for t, e in SYN_EXPIRY.items() if t != "COH12"}
    new = write_pull(tmp_path / "new", {t: r for t, r in syn_blocks().items() if t != "COH12"},
                     expiry=new_exp)
    code, out = run(capsys, old, new, cfg=syn_cfg(first_date_tolerance_days=5))
    assert code == 1
    assert "old rows missing: 0" in out.out
    assert "RESULT: CONTRACTS MISSING" in out.out


def test_main_prints_filled_blank(tmp_path, capsys):
    b = syn_blocks(OLD_AS_OF)
    d = date(2012, 1, 20)
    find(b, "COH12", d)[3] = NA
    old, new = pulls(tmp_path, old_blocks=b)
    new_oi = find(syn_blocks(), "COH12", d)[3]
    code, out = run(capsys, old, new)
    assert code == 0
    assert "blanks filled (not an error): 1" in out.out
    assert f"COH12  2012-01-20  OPEN_INT  old blank  new {new_oi}" in out.out


def test_main_header_shows_folders(tmp_path, capsys):
    old, new = pulls(tmp_path)
    code, out = run(capsys, old, new)
    assert f"{old.parent.name}/{old.name} (old) vs {new.parent.name}/{new.name} (new)" in out.out


def test_main_corrupt_file_exits_2(tmp_path, capsys):
    old, new = pulls(tmp_path)
    bad = tmp_path / "bad" / new.name
    bad.parent.mkdir()
    bad.write_bytes(b"not a zip file")
    code, out = run(capsys, old, bad)
    assert code == 2 and "CHECK FAILED" in out.err


def test_read_workbook_gap_in_table_stops(tmp_path):
    exp = {t: e for t, e in SYN_EXPIRY.items() if t != "COG12"}
    b = {t: r for t, r in syn_blocks().items() if t != "COG12"}
    p = write_pull(tmp_path, b, expiry=exp)
    with pytest.raises(DataError, match="COG12"):
        loader.read_workbook(p, syn_cfg())
