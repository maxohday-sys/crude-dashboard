"""Business calendars and availability dates (synthetic closures)."""
from datetime import date

import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import calendar, loader

from .conftest import syn_cfg


def cal(closed=()):
    return calendar.BusinessCalendar(closed, date(2016, 1, 1), date(2016, 12, 31), "test ICE")


def test_next_open_skips_weekend():
    assert cal().next_open(date(2016, 1, 15)) == date(2016, 1, 18)  # Fri -> Mon


def test_next_open_skips_listed_closure():
    c = cal([date(2016, 3, 25)])  # synthetic Good Friday
    assert c.next_open(date(2016, 3, 24)) == date(2016, 3, 28)
    assert not c.is_open(date(2016, 3, 25))


def test_previous_open():
    assert cal().previous_open(date(2016, 1, 18)) == date(2016, 1, 15)


def test_open_days_inclusive():
    assert cal().open_days(date(2016, 1, 15), date(2016, 1, 19)) == [
        date(2016, 1, 15), date(2016, 1, 18), date(2016, 1, 19)]


def test_beyond_coverage_stops():
    with pytest.raises(DataError):
        cal().next_open(date(2016, 12, 30))  # next open day would be in 2017
    with pytest.raises(DataError):
        cal().is_open(date(2015, 12, 31))


def test_weekend_closure_rejected():
    with pytest.raises(DataError):
        cal([date(2016, 1, 16)])  # a Saturday in a closure list is a config error


def test_availability_thursday():
    # Thu 14 Jan 2016: price usable Fri 15 Jan, open interest Mon 18 Jan
    assert calendar.availability(date(2016, 1, 14), cal()) == (date(2016, 1, 15), date(2016, 1, 18))


def test_availability_over_closure():
    # Fri price, Monday closed: price usable Tue, open interest Wed
    c = cal([date(2016, 3, 28)])
    assert calendar.availability(date(2016, 3, 25), c) == (date(2016, 3, 29), date(2016, 3, 30))


def test_from_config():
    ice, london = calendar.from_config(syn_cfg())
    assert not ice.is_open(date(2011, 12, 26)) and not ice.is_open(date(2012, 1, 2))
    assert ice.is_open(date(2011, 12, 27))       # ICE open on a London bank holiday
    assert not london.is_open(date(2011, 12, 27))


def test_confirmed_closures_used(tmp_path):
    cfg = syn_cfg()
    cfg["ice_calendar"]["confirmed_ice"] = [date(2012, 4, 6)]
    ice, _ = calendar.from_config(cfg)
    assert not ice.is_open(date(2012, 4, 6))


def test_closure_listed_in_two_groups_rejected():
    cfg = syn_cfg()
    cfg["ice_calendar"]["confirmed_ice"] = [date(2011, 12, 26)]  # also closed_no_price
    with pytest.raises(DataError):
        calendar.from_config(cfg)


# ICE "IFEU Trading Schedule: Oil, Utilities and Agricultural", July 2026 (covers 2026-2027)
ICE_CONFIRMED = [date(2026, 1, 1), date(2026, 4, 3), date(2026, 12, 25), date(2027, 1, 1), date(2027, 3, 26)]
ICE_OPEN = [date(2026, 12, 28), date(2027, 12, 24), date(2027, 12, 27), date(2027, 12, 28), date(2027, 12, 31),
            date(2026, 4, 6), date(2026, 8, 31), date(2027, 3, 29), date(2027, 5, 31)]


def test_real_config_closure_groups():
    ic = loader.load_config()["ice_calendar"]
    inferred = [*ic["closed_no_rows"], *ic["closed_no_price"], *ic["closed_carried"]]
    assert len(inferred) == 42 and len(set(inferred)) == 42
    assert (len(ic["closed_no_rows"]), len(ic["closed_no_price"]), len(ic["closed_carried"])) == (39, 1, 2)
    assert max(inferred) == date(2025, 12, 25)
    assert sorted(ic["confirmed_ice"]) == ICE_CONFIRMED
    assert ic["provisional"] == []
    assert not set(inferred) & set(ic["confirmed_ice"])


def test_real_config_calendars():
    ice, london = calendar.from_config(loader.load_config())
    assert ice.next_open(date(2026, 10, 28)) == date(2026, 10, 29)
    for d in ICE_CONFIRMED:
        assert not ice.is_open(d), d
    for d in ICE_OPEN:
        assert ice.is_open(d), d
    assert ice.next_open(date(2026, 12, 24)) == date(2026, 12, 28)
    assert ice.next_open(date(2027, 12, 24)) == date(2027, 12, 27)
    assert ice.is_open(date(2020, 8, 31))         # ICE traded on the summer bank holiday
    assert not london.is_open(date(2020, 8, 31))
    assert not london.is_open(date(2011, 12, 27))
    with pytest.raises(DataError):
        ice.next_open(date(2027, 12, 31))         # beyond the calendar's coverage end
