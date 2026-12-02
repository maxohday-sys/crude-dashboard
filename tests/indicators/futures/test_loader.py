"""Workbook layout and value parsing (synthetic workbooks)."""
import hashlib
import shutil
from datetime import date, datetime

import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import loader

from .conftest import NA, SYN_AS_OF, syn_blocks, syn_cfg, write_pull


def load(path, **over):
    return loader.load_pull(path, syn_cfg(**over))


def test_reads_synthetic_pull(tmp_path):
    raw = load(write_pull(tmp_path))
    assert raw.as_of == SYN_AS_OF
    assert [c.ticker for c in raw.contracts] == ["COF12", "COG12", "COH12"]
    assert raw.contracts[0].expiry_bbg == date(2011, 12, 15)
    assert raw.contracts[0].delivery_month == "2012-01"
    first = raw.blocks["COF12"][0]
    assert first == loader.RawRow(date(2011, 11, 15), 100.0, 1000, 5000)
    # "#N/A N/A" -> None
    hol = [r for r in raw.blocks["COG12"] if r.date == date(2011, 12, 26)][0]
    assert hol.px is None and hol.vol is None and hol.oi is not None
    assert raw.na_counts == {"PX_LAST": 1, "PX_VOLUME": 2, "OPEN_INT": 0}
    assert raw.n_rows == sum(len(b) for b in syn_blocks().values())


def test_integer_price_read_as_float(tmp_path):
    b = syn_blocks()
    b["COF12"][0][1] = 100
    raw = load(write_pull(tmp_path, b))
    assert isinstance(raw.blocks["COF12"][0].px, float)


def test_file_unchanged(tmp_path):
    p = write_pull(tmp_path)
    before = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
    load(p)
    assert (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) == before


def test_sha256_recorded(tmp_path):
    p = write_pull(tmp_path)
    assert load(p).sha256 == hashlib.sha256(p.read_bytes()).hexdigest()


# --- file and archive -------------------------------------------------------------

def test_missing_archive_stops(tmp_path):
    with pytest.raises(DataError, match="archive"):
        load(write_pull(tmp_path, archive=False))


def test_different_archive_stops(tmp_path):
    p = write_pull(tmp_path)
    (tmp_path / "bloomberg_archive" / p.name).write_bytes(b"different")
    with pytest.raises(DataError, match="archive"):
        load(p)


def test_bad_file_name_stops(tmp_path):
    p = write_pull(tmp_path)
    q = p.with_name("futures.xlsx")
    shutil.copyfile(p, q)
    with pytest.raises(DataError, match="name"):
        load(q)


def test_f1_differs_from_file_name_stops(tmp_path):
    p = write_pull(tmp_path)
    q = p.with_name("bloomberg_futures_asof_2012-02-13.xlsx")
    p.rename(q)
    shutil.copyfile(q, tmp_path / "bloomberg_archive" / q.name)
    with pytest.raises(DataError, match="pull_end_date"):
        load(q)


def test_find_current_pull(tmp_path):
    p = write_pull(tmp_path)
    assert loader.find_current_pull(p.parent, syn_cfg()) == p
    shutil.copyfile(p, p.with_name("bloomberg_futures_asof_2012-02-15.xlsx"))
    with pytest.raises(DataError, match="more than one"):
        loader.find_current_pull(p.parent, syn_cfg())


# --- workbook layout --------------------------------------------------------------

@pytest.mark.parametrize("edit, match", [
    (lambda wb: wb.create_sheet("Extra"), "sheets"),
    (lambda wb: wb["Pull"].cell(2, 6, "PX_SETTLE"), "header"),
    (lambda wb: wb["Pull"].cell(1, 5, "COH12"), "ticker"),
    (lambda wb: wb["Pull"].cell(1, 13, "COJ12"), "columns"),
    (lambda wb: wb["Pull"].cell(5, 2, "=1+1"), "formula"),
    (lambda wb: wb["contract_tickers"].cell(1, 6, "28/10/2026"), "pull_end_date"),
    (lambda wb: wb["contract_tickers"].cell(1, 3, "expiry"), "contract_tickers header"),
    (lambda wb: wb["contract_tickers"].cell(3, 4, "x"), "contract_tickers"),
    (lambda wb: wb["contract_tickers"].cell(3, 2, "2012-03"), "delivery_month"),
    (lambda wb: wb["contract_tickers"].cell(2, 3, datetime(2011, 12, 15)), "text"),
])
def test_layout_errors_stop(tmp_path, edit, match):
    with pytest.raises(DataError, match=match):
        load(write_pull(tmp_path, edit=edit))


def test_swapped_contract_order_stops(tmp_path):
    def swap(wb):
        ws = wb["contract_tickers"]
        a = [c.value for c in ws[2]]
        b = [c.value for c in ws[3]]
        for j in range(3):
            ws.cell(2, j + 1, b[j])
            ws.cell(3, j + 1, a[j])
    with pytest.raises(DataError, match="ticker"):
        load(write_pull(tmp_path, edit=swap))


def test_ticker_csv_mismatch_stops(tmp_path):
    p = write_pull(tmp_path)
    (p.parent / "contract_tickers.csv").write_text("ticker,delivery_month\nCOF12,2012-01\n")
    with pytest.raises(DataError, match="contract_tickers.csv"):
        load(p)


def test_value_below_block_end_stops(tmp_path):
    def stray(wb):
        ws = wb["Pull"]
        n = len(syn_blocks()["COF12"])
        ws.cell(3 + n + 2, 2, 99.0)
    with pytest.raises(DataError, match="below"):
        load(write_pull(tmp_path, edit=stray))


def test_blank_date_inside_block_stops(tmp_path):
    def hole(wb):
        wb["Pull"].cell(5, 1).value = None  # cell(r, c, None) would leave the value in place
    with pytest.raises(DataError):
        load(write_pull(tmp_path, edit=hole))


# --- values -----------------------------------------------------------------------

@pytest.mark.parametrize("col, value", [
    (1, "#N/A"), (1, "N/A"), (1, ""), (1, "abc"), (1, -1.0), (1, 0.0), (1, True),
    (2, 1.5), (2, -3), (2, "#N/A"), (3, 2.5), (3, -1),
])
def test_bad_values_stop(tmp_path, col, value):
    b = syn_blocks()
    b["COF12"][3][col] = value
    with pytest.raises(DataError):
        load(write_pull(tmp_path, b))


def test_text_date_stops(tmp_path):
    b = syn_blocks()
    b["COF12"][3][0] = "2011-11-18"
    with pytest.raises(DataError, match="date"):
        load(write_pull(tmp_path, b))


@pytest.mark.parametrize("mutate", ["weekend", "duplicate", "decreasing"])
def test_bad_date_order_stops(tmp_path, mutate):
    b = syn_blocks()
    rows = b["COF12"]
    if mutate == "weekend":
        rows[3][0] = date(2011, 11, 19)
    elif mutate == "duplicate":
        rows[3][0] = rows[2][0]
    else:
        rows[2][0], rows[3][0] = rows[3][0], rows[2][0]
    with pytest.raises(DataError):
        load(write_pull(tmp_path, b))


def test_date_after_pull_end_stops(tmp_path):
    b = syn_blocks()
    b["COH12"].append([date(2012, 2, 15), 120.0, 1, 1])
    with pytest.raises(DataError):
        load(write_pull(tmp_path, b))
