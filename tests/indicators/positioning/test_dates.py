from datetime import date

import pytest

from crude_dashboard.indicators.positioning import loader, validation
from crude_dashboard.indicators.positioning.loader import DataError

ALLOWED = [date(2012, 12, 24), date(2012, 12, 31), date(2018, 12, 24), date(2018, 12, 31)]


def test_parse_yymmdd():
    assert loader.parse_yymmdd("110104") == date(2011, 1, 4)
    assert loader.parse_yymmdd(" 261013 ") == date(2026, 10, 13)
    for bad in ["", "11014", "1101045", "2011-01-04", "111304"]:
        with pytest.raises(DataError):
            loader.parse_yymmdd(bad)


def test_parse_mdy_month_first_and_unpadded():
    assert loader.parse_mdy("01/04/2011") == date(2011, 1, 4)
    assert loader.parse_mdy("10/6/2026") == date(2026, 10, 6)
    assert loader.parse_mdy("9/6/2011") == date(2011, 9, 6)
    for bad in ["", "2011/01/04", "13/01/2011", "1/4/11", "01/04/2011 00:00"]:
        with pytest.raises(DataError):
            loader.parse_mdy(bad)


# available_from: Monday after the first Friday strictly after the as-of date
def test_available_from_tuesday():
    assert loader.available_from(date(2011, 9, 6)) == date(2011, 9, 12)


def test_available_from_holiday_monday():
    assert loader.available_from(date(2012, 12, 24)) == date(2012, 12, 31)
    assert loader.available_from(date(2018, 12, 31)) == date(2019, 1, 7)


def test_available_from_friday_uses_next_friday():
    assert loader.available_from(date(2011, 9, 9)) == date(2011, 9, 19)


def test_available_from_extra_lag():
    assert loader.available_from(date(2011, 9, 6), extra_lag_days=2) == date(2011, 9, 14)
    with pytest.raises(ValueError):
        loader.available_from(date(2011, 9, 6), extra_lag_days=-1)


def test_available_from_always_after_publication():
    d = date(2011, 1, 1)
    while d < date(2012, 1, 1):
        a = loader.available_from(d)
        assert a.weekday() == 0 and a > d
        assert 3 <= (a - d).days <= 10
        d = date.fromordinal(d.toordinal() + 1)


# continuity
def tuesdays(start, n):
    return [date.fromordinal(start.toordinal() + 7 * i) for i in range(n)]


def test_continuity_ok():
    assert validation.check_continuity(tuesdays(date(2011, 1, 4), 10), ALLOWED) == []


def test_continuity_allows_known_holiday_mondays():
    ds = [date(2012, 12, 18), date(2012, 12, 24), date(2012, 12, 31), date(2013, 1, 8)]
    assert validation.check_continuity(ds, ALLOWED) == []


def test_continuity_unknown_monday_fails():
    ds = [date(2011, 1, 4), date(2011, 1, 10), date(2011, 1, 18)]
    assert any("2011-01-10" in p for p in validation.check_continuity(ds, ALLOWED))


def test_continuity_other_weekday_fails():
    ds = [date(2011, 1, 4), date(2011, 1, 12)]
    assert validation.check_continuity(ds, ALLOWED)


def test_continuity_gap_fails():
    ds = [date(2011, 1, 4), date(2011, 1, 18)]
    assert any("missing" in p for p in validation.check_continuity(ds, ALLOWED))


def test_continuity_duplicate_week_fails():
    ds = [date(2011, 1, 4), date(2011, 1, 4), date(2011, 1, 11)]
    assert any("duplicate" in p for p in validation.check_continuity(ds, ALLOWED))


def test_continuity_unsorted_input_fails():
    ds = [date(2011, 1, 11), date(2011, 1, 4)]
    assert validation.check_continuity(ds, ALLOWED)
