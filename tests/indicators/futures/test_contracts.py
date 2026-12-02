"""Tickers, expiry text, eras and the era-aware expiry rule (synthetic calendars)."""
from datetime import date, datetime

import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import calendar, contracts


def banking(holidays=()):
    return calendar.BusinessCalendar(holidays, date(2011, 1, 1), date(2028, 12, 31), "test banking")


def test_parse_ticker():
    assert contracts.parse_ticker("COF12") == (2012, 1)
    assert contracts.parse_ticker("COZ28") == (2028, 12)
    for bad in ("COA12", "CLF12", "COF2", "COF12 Comdty", "cof12"):
        with pytest.raises(DataError):
            contracts.parse_ticker(bad)


def test_ticker_sequence():
    seq = contracts.ticker_sequence("COF12", "COZ28")
    assert len(seq) == 204 and seq[0] == "COF12" and seq[-1] == "COZ28"
    assert len(set(seq)) == 204
    assert seq[:3] == ["COF12", "COG12", "COH12"]


def test_delivery_month_text():
    assert contracts.delivery_month_text("COX19") == "2019-11"


def test_parse_expiry_text():
    assert contracts.parse_expiry_text("15/12/2011") == date(2011, 12, 15)
    for bad in ("2011-12-15", "31/02/2016", "15/12/11", "5/12/2011", "", None,
                datetime(2011, 12, 15), date(2011, 12, 15)):
        with pytest.raises(DataError):
            contracts.parse_expiry_text(bad)


def test_era():
    assert contracts.expiry_era(2016, 2) == "old_15_day"
    assert contracts.expiry_era(2016, 3) == "last_bd_m_minus_2"
    assert contracts.expiry_era(2012, 1) == "old_15_day"


def test_old_rule():
    cal = banking()
    # Jan12: 1 Jan - 15 days = Sat 17 Dec; banking day before = Fri 16 Dec; business day before = Thu 15 Dec
    assert contracts.rule_expiry(2012, 1, cal) == date(2011, 12, 15)
    # Feb16: 17 Jan 2016 is a Sunday -> Thu 14 Jan
    assert contracts.rule_expiry(2016, 2, cal) == date(2016, 1, 14)
    # Mar12: 15 Feb 2012 is a Wednesday (banking day) -> business day before = Tue 14 Feb
    assert contracts.rule_expiry(2012, 3, cal) == date(2012, 2, 14)


def test_old_rule_holiday_on_15th_day():
    # Synthetic: make Wed 15 Feb 2012 a holiday -> banking day before is Tue 14 Feb -> Mon 13 Feb
    assert contracts.rule_expiry(2012, 3, banking([date(2012, 2, 15)])) == date(2012, 2, 13)


def test_new_rule():
    cal = banking()
    assert contracts.rule_expiry(2016, 3, cal) == date(2016, 1, 29)
    assert contracts.rule_expiry(2026, 12, cal) == date(2026, 10, 30)


def test_new_rule_bank_holiday():
    # Synthetic holiday on Mon 31 Aug 2020 -> Oct20 expires Fri 28 Aug
    assert contracts.rule_expiry(2020, 10, banking([date(2020, 8, 31)])) == date(2020, 8, 28)
    assert contracts.rule_expiry(2020, 10, banking()) == date(2020, 8, 31)


def test_new_rule_new_year_clause():
    # Feb19: last business day of Dec 2018 is Mon 31 Dec, the business day preceding
    # New Year's Day -> the next preceding business day, Fri 28 Dec
    assert contracts.rule_expiry(2019, 2, banking([date(2019, 1, 1)])) == date(2018, 12, 28)
    # Same without listing 1 Jan as a holiday: the clause still applies
    assert contracts.rule_expiry(2019, 2, banking()) == date(2018, 12, 28)


def test_window_start():
    assert contracts.window_start(date(2016, 1, 14), 16) == date(2014, 9, 14)
    assert contracts.window_start(date(2016, 6, 30), 16) == date(2015, 2, 28)  # clamped
    assert contracts.window_start(date(2011, 12, 15), 16) == date(2010, 8, 15)


def test_rule_outside_holiday_coverage_stops():
    cal = calendar.BusinessCalendar([], date(2015, 1, 1), date(2015, 12, 31), "short")
    with pytest.raises(DataError):
        contracts.rule_expiry(2012, 1, cal)
