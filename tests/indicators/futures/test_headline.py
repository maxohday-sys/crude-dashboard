"""P3.6 headline IndicatorOutput (A80, A88, A91) on SYNTHETIC tables (made-up prices).

Synthetic roll rule N = 2 (COF12 rolls at the 6 Jan close), pair M1-M3, a 3-day change,
small windows (min_prior 3, rolling 4) standing in for 756 / 1,260.
"""
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.output import IndicatorOutput
from crude_dashboard.indicators.futures import headline, loader, signals

from .test_signals_momentum import syn

SRC = "SYNTHETIC pull (SHA-256 0000)"


def tables(end=date(2012, 1, 31)):
    ranks, sp = syn(end, 2)
    shape = signals.curve_shape(ranks, [(1, 3)])
    ext = signals.extremity(shape, 3, 4, 10)
    mom = signals.spread_momentum(sp, ranks, [1, 3], 2, 3, 4, 10)
    return shape, ext, mom, sp


def hl(as_of=None, end=date(2012, 1, 31), **kw):
    shape, ext, mom, sp = tables(end)
    args = dict(n_roll=2, pair=(1, 3), change_days=3, percentile_window="rolling", flag_low=0.10, flag_high=0.90,
                source=SRC, as_of=as_of)
    return headline.headline(shape, ext, mom, sp, **{**args, **kw})


def test_output_fields_latest_day():
    out, det = hl()
    shape, ext, mom, sp = tables()
    d = shape["date"].max()
    assert isinstance(out, IndicatorOutput)
    assert out.name == "futures.m1_m3" and out.frequency == "daily" and out.status == "ok"
    assert out.as_of_date == d
    s = shape[(shape["date"] == d)].iloc[0]
    assert out.value == s["spread_usd_bbl"] and out.available_from == s["price_available_from"]
    e = ext[(ext["date"] == d) & (ext["window"] == "expanding")].iloc[0]
    r = ext[(ext["date"] == d) & (ext["window"] == "rolling")].iloc[0]
    assert out.percentile == r["percentile"]  # A91: the rolling percentile is the headline's
    assert (det["percentile_rolling"], det["percentile_expanding"]) == (r["percentile"], e["percentile"])
    assert out.flag == headline.level_flag(out.percentile, 0.10, 0.90)
    m = mom[(mom["date"] == d) & (mom["horizon_days"] == 3)].iloc[0]
    assert out.change_since_last_period == m["chg_usd_bbl"]
    assert out.source == SRC
    assert det["note"] == headline.NOTE


def test_change_is_rolled_and_flagged_when_contracts_differ():
    """9 Jan: the rolled pair is COG12/COJ12 since the 6 Jan close; the rank pair is
    COF12/COH12, so the rolled change differs from the rank-based difference."""
    out, det = hl(as_of=date(2012, 1, 9))
    shape, _, mom, _ = tables()
    s = shape.set_index("date")["spread_usd_bbl"]
    assert det["base_date"] == date(2012, 1, 4)
    assert (det["rank_near"], det["rank_far"], det["rolled_near"], det["rolled_far"]) == (
        "COF12", "COH12", "COG12", "COJ12")
    assert det["rank_difference_usd_bbl"] == pytest.approx(s[date(2012, 1, 9)] - s[date(2012, 1, 4)], abs=1e-12)
    m = mom[(mom["date"] == date(2012, 1, 9)) & (mom["horizon_days"] == 3)].iloc[0]
    assert out.change_since_last_period == m["chg_usd_bbl"]
    # SYNTHETIC prices rise at the same rate in every contract, so both changes are 0 here;
    # the real-data test pins a case where they differ.
    assert det["contracts_note"].startswith("contracts differ in the 3-day window")
    assert out.flag is None or out.flag in ("high", "low")  # A91: the flag is about the level only


def test_no_flag_when_the_same_contracts_throughout():
    """13 Jan (base 10 Jan): rolled and rank pairs are COG12/COJ12 on every day."""
    out, det = hl(as_of=date(2012, 1, 13))
    assert det["contracts_note"] is None
    assert out.change_since_last_period == pytest.approx(det["rank_difference_usd_bbl"], abs=1e-12)


def test_flag_when_the_rank_pair_changes_at_an_expiry():
    """11 Jan (base 6 Jan): rolled COG12/COJ12 throughout the returns, but the rank pair on
    6 Jan was COF12/COH12 (COF12 expired 10 Jan)."""
    out, det = hl(as_of=date(2012, 1, 11))
    assert (det["rolled_near"], det["rank_near"]) == ("COG12", "COG12")
    assert det["contracts_note"] is not None


def test_change_blank_early_is_ok_with_value():
    out, det = hl(as_of=date(2012, 1, 4))  # third day: no 3-day change yet
    assert out.change_since_last_period is None and out.status == "ok" and out.value is not None
    assert det["contracts_note"] is None and det["base_date"] is None


def test_unknown_date_stops():
    with pytest.raises(DataError, match="2012-02-15"):
        hl(as_of=date(2012, 2, 15))


def test_change_days_not_built_stops():
    with pytest.raises(DataError, match="5-day"):
        hl(change_days=5)


def test_pair_not_built_stops():
    with pytest.raises(DataError, match="M1-M6"):
        hl(pair=(1, 6))


def test_bad_percentile_window_stops():
    with pytest.raises(DataError, match="percentile window"):
        hl(percentile_window="weekly")


def test_expanding_percentile_option():
    out, _ = hl(percentile_window="expanding")
    shape, ext, _, _ = tables()
    d = shape["date"].max()
    assert out.percentile == ext[(ext["date"] == d) & (ext["window"] == "expanding")].iloc[0]["percentile"]


@pytest.mark.parametrize("p, flag", [(0.90, "high"), (1.0, "high"), (0.8999, None), (0.10, "low"), (0.0, "low"),
                                     (0.1001, None), (0.5, None), (None, None), (float("nan"), None)])
def test_level_flag_bounds_inclusive(p, flag):
    assert headline.level_flag(p, 0.10, 0.90) == flag


def test_flag_high_on_a_synthetic_extreme():
    """SYNTHETIC spreads are constant; raising M1 on the last day makes M1-M3 the highest
    in the rolling window, so the flag is "high"."""
    shape, ext, mom, sp = tables()
    d = shape["date"].max()
    shape = shape.copy()
    shape.loc[(shape["date"] == d) & (shape["pair"] == "M1-M3"), "spread_pct_m1"] += 5.0
    ext = signals.extremity(shape, 3, 4, 10)
    out, det = headline.headline(shape, ext, mom, sp, n_roll=2, pair=(1, 3), change_days=3,
                                 percentile_window="rolling", flag_low=0.10, flag_high=0.90, source=SRC)
    assert (out.percentile, out.flag) == (1.0, "high")


def test_row_for_csv():
    out, det = hl()
    row = headline.as_row(out, det)
    assert list(row.columns) == headline.HEADLINE_COLUMNS and len(row) == 1


@pytest.mark.parametrize("cut", [date(2012, 1, 9), date(2012, 1, 13)])
def test_truncate_and_recompute(cut):
    a = headline.as_row(*hl(as_of=cut))
    b = headline.as_row(*hl(end=cut))
    pd.testing.assert_frame_equal(a, b)


def test_config():
    h = loader.load_config()["headline"]
    assert (h["pair"], h["change_days"], h["percentile_window"]) == ([1, 6], 5, "rolling")
    assert (h["flag_low"], h["flag_high"]) == (0.10, 0.90)
