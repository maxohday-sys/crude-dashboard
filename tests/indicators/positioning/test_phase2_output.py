"""Phase 2 IndicatorOutput: explicit empties, never filled values."""
from datetime import date

import pytest

from crude_dashboard.core.output import IndicatorOutput
from crude_dashboard.indicators.positioning import levels

from .test_levels import make_futonly, tuesdays

SOURCE_MM = "ICE Futures Europe COT, Brent, FutOnly, Managed Money"


def table(cfg, n=3, rows=None):
    return levels.build_table(make_futonly(tuesdays(date(2011, 1, 4), n), rows), cfg)


def test_latest_managed_money_net(cfg):
    rows = [{"m_money_long": 120}, {"m_money_long": 125}, {"m_money_long": 135}]
    t = table(cfg, rows=rows)
    out = levels.indicator_output(t, "m_money_net")
    assert isinstance(out, IndicatorOutput)
    assert out.name == "positioning.m_money_net"
    assert out.value == 95
    assert out.change_since_last_period == 10
    assert out.percentile is None  # explicit empty until Phase 3
    assert out.flag is None
    assert out.source == SOURCE_MM
    assert out.as_of_date == date(2011, 1, 18)
    assert out.available_from == date(2011, 1, 24)
    assert out.frequency == "weekly"
    assert out.status == "ok"


def test_percentile_is_expanding_level_percentile(cfg):
    cfg["percentiles"]["min_prior"] = 2
    rows = [{"m_money_long": 120}, {"m_money_long": 125}, {"m_money_long": 135}, {"m_money_long": 125}]
    t = table(cfg, n=4, rows=rows)  # net 80, 85, 95, 85
    assert levels.indicator_output(t, "m_money_net", cfg=cfg, as_of=date(2011, 1, 11)).percentile is None
    assert levels.indicator_output(t, "m_money_net", cfg=cfg, as_of=date(2011, 1, 18)).percentile == 1.0
    # prior 80, 85, 95; current 85 -> (1 + 0.5) / 3
    assert levels.indicator_output(t, "m_money_net", cfg=cfg).percentile == pytest.approx(0.5)
    assert type(levels.indicator_output(t, "m_money_net", cfg=cfg).percentile) is float


def test_selected_as_of_date(cfg):
    out = levels.indicator_output(table(cfg), "m_money_net", as_of=date(2011, 1, 11))
    assert out.as_of_date == date(2011, 1, 11)


def test_first_row_change_is_explicit_none(cfg):
    out = levels.indicator_output(table(cfg, n=1), "m_money_net")
    assert out.change_since_last_period is None  # not NaN, not 0
    assert out.percentile is None
    assert out.status == "ok"  # the value exists; status does not depend on history (A21)


def test_values_are_plain_python_numbers(cfg):
    out = levels.indicator_output(table(cfg), "pct_oi_m_money_net")
    assert type(out.value) is float and type(out.change_since_last_period) is float


def test_source_names_category(cfg):
    t = table(cfg)
    assert levels.indicator_output(t, "pct_oi_m_money_long").source == SOURCE_MM
    assert levels.indicator_output(t, "swap_net").source.endswith(", Swap")
    assert levels.indicator_output(t, "prod_merc_long").source.endswith(", Prod/Merc")
    assert levels.indicator_output(t, "other_rept_net").source.endswith(", Other")
    assert levels.indicator_output(t, "nonrept_short").source.endswith(", Non-Reportable")
    assert levels.indicator_output(t, "open_interest").source.endswith(", Open Interest")


def test_flag_carries_known_issue(cfg):
    ds = tuesdays(date(2021, 1, 5), 2)
    t = levels.build_table(make_futonly(ds), cfg)
    out = levels.indicator_output(t, "swap_spread")
    assert "A15" in out.flag and "2021-01-12" in out.flag


def test_flag_only_on_affected_measures(cfg):
    t = levels.build_table(make_futonly(tuesdays(date(2021, 1, 5), 2)), cfg)
    for m in ("swap_spread", "open_interest", "pct_oi_swap_spread", "pct_oi_m_money_net"):
        assert "A15" in levels.indicator_output(t, m).flag, m
    for m in ("m_money_net", "swap_net", "swap_long", "prod_merc_long", "nonrept_short"):
        assert levels.indicator_output(t, m).flag is None, m
    assert levels.indicator_output(t, "swap_spread", as_of=date(2021, 1, 5)).flag is None


def test_unknown_measure_fails(cfg):
    with pytest.raises(KeyError):
        levels.indicator_output(table(cfg), "m_money_gross")


def test_unknown_as_of_fails(cfg):
    with pytest.raises(KeyError):
        levels.indicator_output(table(cfg), "m_money_net", as_of=date(2011, 1, 12))
