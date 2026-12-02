from datetime import date

from crude_dashboard.core.output import FREQUENCIES
from crude_dashboard.indicators.positioning import loader, price

POSITION_FIELDS = {
    "open_interest",
    "prod_merc_long", "prod_merc_short",
    "swap_long", "swap_short", "swap_spread",
    "m_money_long", "m_money_short", "m_money_spread",
    "other_rept_long", "other_rept_short", "other_rept_spread",
    "nonrept_long", "nonrept_short",
}
KEY_FIELDS = {"market", "date_yymmdd", "date_mdy", "futonly_or_combined"}


def test_config_has_exactly_the_spec_fields(cfg):
    assert set(cfg["columns"]) == POSITION_FIELDS | KEY_FIELDS
    assert set(loader.POSITION_FIELDS) == POSITION_FIELDS


def test_every_field_has_a_nonempty_candidate_list(cfg):
    for field, names in cfg["columns"].items():
        assert isinstance(names, list) and names, field
        assert len(set(names)) == len(names), field


def test_only_all_columns_mapped(cfg):
    for field in POSITION_FIELDS:
        for name in cfg["columns"][field]:
            assert name.endswith("_All"), name


def test_swap_rename_candidates(cfg):
    assert cfg["columns"]["swap_short"] == ["Swap__Positions_Short_All", "Swap_Positions_Short_All"]
    assert cfg["columns"]["swap_spread"] == ["Swap__Positions_Spread_All", "Swap_Positions_Spread_All"]


def test_markets_and_splice(cfg):
    m = cfg["markets"]
    assert m["futonly"] == "ICE Brent Crude Futures - ICE Futures Europe"
    seg1, seg2 = m["combined"]
    assert seg1["name"] == "ICE Brent Crude Futures - ICE Futures Europe"
    assert seg1["last"] == date(2013, 3, 5)
    assert seg2["name"] == "ICE Brent Crude Futures and Options - ICE Futures Europe"
    assert seg2["first"] == date(2013, 3, 12)


def test_defaults(cfg):
    assert cfg["lag"]["extra_lag_days"] == 0
    assert cfg["identity"]["combined_tolerance"] == 3
    assert cfg["continuity"]["allowed_mondays"] == [
        date(2012, 12, 24), date(2012, 12, 31), date(2018, 12, 24), date(2018, 12, 31),
    ]
    assert cfg["reference_file"] == "COTHist2011.csv"


def test_price_config_points_at_price_folder_not_archive(cfg):
    pcfg = cfg["price"]
    assert pcfg == {"source_dir": "price", "file": "rbrted.xls"}  # layout lives in core (eia_spot)
    assert price.price_path(pcfg).parent.name == "price"
    assert price.price_path(pcfg).name == "rbrted.xls"


def test_frequency_is_an_allowed_value(cfg):
    assert cfg["frequency"] in FREQUENCIES
