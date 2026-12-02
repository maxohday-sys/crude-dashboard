"""ICE Brent contracts: tickers, expiry text and the era-aware expiry rule.

Bloomberg's LAST_TRADEABLE_DT is the source of truth for expiries; the rule here is a
cross-check only. Both eras use London banking days (weekdays minus England and Wales
bank holidays):

- old 15-day rule (delivery up to Feb 2016): take the 15th day before the first day of
  the delivery month; if it is a banking day, trading ends the business day before it;
  if not, the business day before the banking day preceding it.
- new rule (delivery from Mar 2016): the last business day of the second month before
  delivery; if that is the business day preceding Christmas Day or New Year's Day,
  the next preceding business day (ICE Brent contract specification).
"""
from __future__ import annotations

import calendar as _cal
import re
from datetime import date, datetime, timedelta

from crude_dashboard.core.errors import DataError

MONTH_CODES = "FGHJKMNQUVXZ"
OLD_ERA = "old_15_day"
NEW_ERA = "last_bd_m_minus_2"

_TICKER_RE = re.compile(r"^CO([FGHJKMNQUVXZ])(\d{2})$")
_EXPIRY_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")


def parse_ticker(t: str) -> tuple:
    """'COF12' -> (2012, 1). Two-digit years are 20YY."""
    m = _TICKER_RE.match(t) if isinstance(t, str) else None
    if not m:
        raise DataError(f"bad ticker {t!r}")
    return 2000 + int(m[2]), MONTH_CODES.index(m[1]) + 1


def ticker(year: int, month: int) -> str:
    return f"CO{MONTH_CODES[month - 1]}{year % 100:02d}"


def ticker_sequence(first: str, last: str) -> list:
    y, m = parse_ticker(first)
    end = parse_ticker(last)
    out = []
    while (y, m) <= end:
        out.append(ticker(y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def next_ticker(t: str) -> str:
    y, m = parse_ticker(t)
    return ticker(*((y + 1, 1) if m == 12 else (y, m + 1)))


def delivery_month_text(t: str) -> str:
    y, m = parse_ticker(t)
    return f"{y}-{m:02d}"


def parse_expiry_text(s) -> date:
    """Bloomberg LAST_TRADEABLE_DT stored as TEXT dd/mm/yyyy. Anything else stops."""
    if isinstance(s, (date, datetime)) or not isinstance(s, str):
        raise DataError(f"expiry must be text dd/mm/yyyy, got {type(s).__name__} {s!r}")
    m = _EXPIRY_RE.match(s)
    if not m:
        raise DataError(f"bad expiry text {s!r} (expected dd/mm/yyyy)")
    try:
        return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError as e:
        raise DataError(f"bad expiry text {s!r}") from e


def expiry_era(year: int, month: int, last_old: str = "2016-02") -> str:
    ly, lm = (int(x) for x in last_old.split("-"))
    return OLD_ERA if (year, month) <= (ly, lm) else NEW_ERA


def old_rule_expiry(year: int, month: int, london) -> date:
    d15 = date(year, month, 1) - timedelta(15)
    if london.is_open(d15):
        return london.previous_open(d15)
    return london.previous_open(london.previous_open(d15))


def new_rule_expiry(year: int, month: int, london) -> date:
    y, m = (year, month - 2) if month > 2 else (year - 1, month + 10)
    last = date(y, m, _cal.monthrange(y, m)[1])
    x = last if london.is_open(last) else london.previous_open(last)
    if x.month == 12:
        before_christmas = london.previous_open(date(x.year, 12, 25))
        before_new_year = london.previous_open(date(x.year + 1, 1, 1))
        if x in (before_christmas, before_new_year):
            x = london.previous_open(x)
    return x


def rule_expiry(year: int, month: int, london, last_old: str = "2016-02") -> date:
    if expiry_era(year, month, last_old) == OLD_ERA:
        return old_rule_expiry(year, month, london)
    return new_rule_expiry(year, month, london)


def window_start(expiry: date, months: int) -> date:
    """`months` calendar months before expiry, day clamped to the month's length."""
    k = expiry.year * 12 + expiry.month - 1 - months
    y, m = divmod(k, 12)
    m += 1
    return date(y, m, min(expiry.day, _cal.monthrange(y, m)[1]))
