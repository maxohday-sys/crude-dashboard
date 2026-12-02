"""Contract and daily tables, blanks, closures, flags and stops (synthetic data)."""
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import validation

from .conftest import NA, SYN_AS_OF, syn_blocks, syn_cfg, write_pull


def run(tmp_path, blocks=None, as_of=SYN_AS_OF, **over):
    return validation.validate(write_pull(tmp_path, blocks, as_of), syn_cfg(**over))


def test_unchanged_flags():
    assert validation.unchanged_flags([80.0, 80.0, 81.0, 81.0, 81.0]) == [False, True, False, True, True]
    assert validation.unchanged_flags([]) == []


# --- contract table ---------------------------------------------------------------

def test_contract_table(tmp_path):
    res = run(tmp_path)
    ct = res.contracts.set_index("ticker")
    assert list(res.contracts.columns) == validation.CONTRACT_COLUMNS
    assert ct.loc["COF12", "bbg_ticker"] == "COF12 Comdty"
    assert ct.loc["COF12", "expiry_bbg"] == date(2011, 12, 15)
    assert ct.loc["COF12", "expiry_rule"] == date(2011, 12, 15)
    assert ct.loc["COF12", "expiry_era"] == "old_15_day"
    assert bool(ct.loc["COF12", "expiry_rule_match"])
    assert ct.loc["COF12", "last_usable_date"] == date(2011, 12, 15)
    assert ct.loc["COF12", "block_status"] == "filled"
    assert ct.loc["COG12", "n_rows_dropped"] == 2
    assert ct.loc["COG12", "n_rows_kept"] == ct.loc["COG12", "n_rows_raw"] - 2


def test_expiry_mismatch_flagged_not_stopped(tmp_path):
    res = run(tmp_path, london_holidays={
        "coverage_start": date(2011, 1, 1), "coverage_end": date(2012, 12, 31),
        "dates": [date(2012, 2, 14)]})  # synthetic holiday moves the rule for COH12 to 13 Feb
    ct = res.contracts.set_index("ticker")
    assert not ct.loc["COH12", "expiry_rule_match"]
    assert ct.loc["COH12", "expiry_rule"] == date(2012, 2, 13)
    assert any("COH12" in w for w in res.warnings)


# --- daily table, blanks and closures -----------------------------------------------

def test_daily_table_columns_and_types(tmp_path):
    d = run(tmp_path).daily
    assert list(d.columns) == validation.DAILY_COLUMNS
    assert str(d["px_volume"].dtype) == "Int64" and str(d["open_int"].dtype) == "Int64"
    assert d["px_last"].notna().all()
    assert not d.duplicated(["ticker", "date"]).any()


def test_closure_rows_dropped_and_listed(tmp_path):
    res = run(tmp_path)
    assert not (res.daily["date"] == date(2011, 12, 26)).any()
    assert not (res.daily["date"] == date(2012, 1, 2)).any()
    reasons = {(r.ticker, r.date): r.reason for r in res.dropped}
    assert reasons == {("COG12", date(2011, 12, 26)): "closed: no price",
                       ("COG12", date(2012, 1, 2)): "closed: price carried from previous day, no volume"}


def test_no_rows_added(tmp_path):
    res = run(tmp_path)
    raw = {(t, r[0]) for t, rows in syn_blocks().items() for r in rows}
    out = set(zip(res.daily["ticker"], res.daily["date"]))
    assert out <= raw
    assert len(out) == len(raw) - len(res.dropped)


def test_blank_price_on_trading_day_stops(tmp_path):
    b = syn_blocks()
    b["COF12"][5][1] = NA
    with pytest.raises(DataError, match="data missing"):
        run(tmp_path, b)


def test_genuine_trading_on_listed_closure_stops(tmp_path):
    b = syn_blocks()
    row = [r for r in b["COG12"] if r[0] == date(2012, 1, 2)][0]
    row[2] = 500  # a volume on a day listed as closed
    with pytest.raises(DataError, match="closure"):
        run(tmp_path, b)


def test_unlisted_carried_day_stops(tmp_path):
    b = syn_blocks()
    # The only live contract on Wed 25 Jan 2012 carries the previous price with no volume
    for t in ("COH12",):
        rows = b[t]
        i = [k for k, r in enumerate(rows) if r[0] == date(2012, 1, 25)][0]
        rows[i] = [rows[i][0], rows[i - 1][1], NA, rows[i - 1][3]]
    with pytest.raises(DataError, match="suspected closure"):
        run(tmp_path, b)


def test_volume_and_oi_blanks_kept(tmp_path):
    b = syn_blocks()
    b["COF12"][5][2] = NA
    b["COF12"][6][3] = NA
    d = run(tmp_path, b).daily
    f = d[d["ticker"] == "COF12"].reset_index(drop=True)
    assert f.loc[5, "px_volume"] is pd.NA and bool(f.loc[5, "volume_missing"])
    assert f.loc[6, "open_int"] is pd.NA and bool(f.loc[6, "oi_missing"])
    assert f.loc[4, "px_volume"] == 1004 and f.loc[6, "px_volume"] == 1006  # neighbours untouched
    assert f.loc[5, "open_int"] == 5005 and f.loc[7, "open_int"] == 5007


def test_unchanged_flag_vs_previous_kept_row(tmp_path):
    b = syn_blocks()
    b["COF12"][4][1] = b["COF12"][3][1]
    d = run(tmp_path, b).daily
    f = d[d["ticker"] == "COF12"].reset_index(drop=True)
    assert list(f["px_unchanged"][:6]) == [False, False, False, False, True, False]
    # COG12 on 3 Jan 2012 is compared with 30 Dec 2011 (2 Jan dropped), not with 2 Jan
    g = d[d["ticker"] == "COG12"].set_index("date")
    assert not g.loc[date(2012, 1, 3), "px_unchanged"]


def test_availability_columns(tmp_path):
    d = run(tmp_path).daily.set_index(["ticker", "date"])
    r = d.loc[("COG12", date(2011, 12, 23))]  # Friday before the 26 Dec closure
    assert r["price_available_from"] == date(2011, 12, 27)
    assert r["oi_available_from"] == date(2011, 12, 28)
    r = d.loc[("COG12", date(2011, 12, 30))]  # Friday before the 2 Jan closure
    assert r["price_available_from"] == date(2012, 1, 3)
    assert r["oi_available_from"] == date(2012, 1, 4)


# --- blocks and windows -----------------------------------------------------------

def test_missing_trading_day_in_block_stops(tmp_path):
    b = syn_blocks()
    del b["COF12"][5]
    with pytest.raises(DataError, match="data missing"):
        run(tmp_path, b)


def test_expected_empty_block(tmp_path):
    # As of Fri 13 Jan 2012, COH12's window (from Sat 14 Jan) has not started
    b = syn_blocks(date(2012, 1, 13))
    b["COH12"] = []
    res = run(tmp_path, b, as_of=date(2012, 1, 13))
    ct = res.contracts.set_index("ticker")
    assert ct.loc["COH12", "block_status"] == "empty by design"
    assert ct.loc["COH12", "n_rows_raw"] == 0


def test_unexpected_empty_block_stops(tmp_path):
    b = syn_blocks()
    b["COH12"] = []
    with pytest.raises(DataError, match="COH12"):
        run(tmp_path, b)


def test_filled_block_before_window_stops(tmp_path):
    b = syn_blocks(date(2012, 1, 13))
    b["COH12"] = [[date(2012, 1, 13), 120.0, 1, 1]]
    with pytest.raises(DataError, match="COH12"):
        run(tmp_path, b, as_of=date(2012, 1, 13))


def test_first_date_too_late_stops(tmp_path):
    b = syn_blocks()
    b["COF12"] = b["COF12"][6:]  # starts 23 Nov, 8 days after the window start
    with pytest.raises(DataError, match="first date"):
        run(tmp_path, b)


def test_first_date_gap_reported(tmp_path):
    res = run(tmp_path)
    # COH12 window starts Sat 14 Jan, first row Mon 16 Jan: 2 days
    assert res.first_date_gap_max == (2, "COH12")


def test_last_date_before_expiry_stops(tmp_path):
    b = syn_blocks()
    b["COF12"] = b["COF12"][:-1]
    with pytest.raises(DataError, match="last date"):
        run(tmp_path, b)


KI = {"id": "COG12_final", "ticker": "COG12", "date": date(2012, 1, 16),
      "last_data_date": date(2012, 1, 13), "last_usable_date": date(2012, 1, 13), "note": "synthetic",
      "affects": "last_usable_date"}


def test_known_issue_sets_last_usable(tmp_path):
    b = syn_blocks()
    b["COG12"] = b["COG12"][:-1]
    res = run(tmp_path, b, known_issues=[KI])
    ct = res.contracts.set_index("ticker")
    assert ct.loc["COG12", "last_usable_date"] == date(2012, 1, 13)
    assert ct.loc["COG12", "last_data_date"] == date(2012, 1, 13)
    assert ct.loc["COG12", "expiry_bbg"] == date(2012, 1, 16)
    assert ct.loc["COG12", "known_issue"].startswith("COG12_final (2012-01-16): synthetic")
    assert any("COG12_final" in w for w in res.warnings)
    last = res.daily[res.daily["ticker"] == "COG12"].iloc[-1]
    assert last["known_issue"].startswith("COG12_final")


def test_known_issue_not_matching_data_stops(tmp_path):
    with pytest.raises(DataError, match="COG12_final"):
        run(tmp_path, known_issues=[KI])  # data runs to the expiry, not 13 Jan


def test_known_issue_last_usable_is_expiry(tmp_path):
    """A70 (COF26-like): the last usable day is the Bloomberg expiry; the missing final
    settlement stays missing (no row created) and the last data row carries the label."""
    b = syn_blocks()
    b["COG12"] = b["COG12"][:-1]
    ki = dict(KI, last_usable_date=date(2012, 1, 16), affects="final settlement price")
    res = run(tmp_path, b, known_issues=[ki])
    ct = res.contracts.set_index("ticker")
    assert ct.loc["COG12", "last_usable_date"] == date(2012, 1, 16) == ct.loc["COG12", "expiry_bbg"]
    assert ct.loc["COG12", "last_data_date"] == date(2012, 1, 13)
    g = res.daily[res.daily["ticker"] == "COG12"]
    assert g["date"].max() == date(2012, 1, 13)
    assert set(g["last_usable_date"]) == {date(2012, 1, 16)}
    assert g.iloc[-1]["known_issue"].startswith("COG12_final")
    assert g["known_issue"].notna().sum() == 1


@pytest.mark.parametrize("bad", [date(2012, 1, 12), date(2012, 1, 17)])
def test_known_issue_last_usable_must_be_data_end_or_expiry(tmp_path, bad):
    b = syn_blocks()
    b["COG12"] = b["COG12"][:-1]
    with pytest.raises(DataError, match="last_usable_date"):
        run(tmp_path, b, known_issues=[dict(KI, last_usable_date=bad)])


def test_known_issue_without_last_usable_stops(tmp_path):
    b = syn_blocks()
    b["COG12"] = b["COG12"][:-1]
    ki = {k: v for k, v in KI.items() if k != "last_usable_date"}
    with pytest.raises(DataError, match="last_usable_date"):
        run(tmp_path, b, known_issues=[ki])


# --- full curve, coverage, truncation ---------------------------------------------

def test_full_curve_shortfall_listed(tmp_path):
    res = run(tmp_path, full_curve_months=2, full_curve_start=date(2012, 1, 16))
    # A69: from COG12's last trading day (16 Jan) only COH12 has a rank; on 14 Feb none
    assert res.full_curve_shortfall[0] == (date(2012, 1, 16), 1)
    assert res.full_curve_shortfall[-1] == (date(2012, 2, 14), 0)
    assert len(res.full_curve_shortfall) == 22


def test_coverage(tmp_path):
    res = run(tmp_path, full_curve_months=2)
    # A69: two contracts have a rank up to the ICE trading day before COG12's expiry
    # (Mon 16 Jan 2012), Friday 13 Jan
    assert res.coverage["last_full_date"] == date(2012, 1, 13)
    assert res.coverage["next_ticker"] == "COJ12"


def test_truncation_identity(tmp_path):
    full = run(tmp_path / "a").daily
    t = date(2012, 1, 20)
    blocks = {k: [r for r in v if r[0] <= t] for k, v in syn_blocks().items()}
    cut = run(tmp_path / "b", blocks, as_of=t).daily
    expect = full[full["date"] <= t].reset_index(drop=True)
    pd.testing.assert_frame_equal(cut.drop(columns="known_issue"), expect.drop(columns="known_issue"))
