"""Business-day calendars: ICE Brent trading days and London banking days.

Both are weekdays minus a listed set of closed days, valid only inside a stated
coverage window. Asking about a date outside it stops the build rather than guessing.
"""
from __future__ import annotations

from datetime import date, timedelta

from crude_dashboard.core.errors import DataError


class BusinessCalendar:
    def __init__(self, closed, start: date, end: date, name: str):
        self.closed = frozenset(closed)
        self.start, self.end, self.name = start, end, name
        weekend = sorted(d for d in self.closed if d.weekday() >= 5)
        if weekend:
            raise DataError(f"{name}: closures on weekends: {weekend}")

    def _check(self, d: date):
        if not self.start <= d <= self.end:
            raise DataError(f"{self.name}: {d} outside coverage {self.start} to {self.end}")

    def is_open(self, d: date) -> bool:
        self._check(d)
        return d.weekday() < 5 and d not in self.closed

    def next_open(self, d: date) -> date:
        """First open day strictly after d."""
        d += timedelta(1)
        while not self.is_open(d):
            d += timedelta(1)
        return d

    def previous_open(self, d: date) -> date:
        """Last open day strictly before d."""
        d -= timedelta(1)
        while not self.is_open(d):
            d -= timedelta(1)
        return d

    def open_days(self, a: date, b: date) -> list:
        """Open days from a to b inclusive."""
        out, d = [], a
        while d <= b:
            if self.is_open(d):
                out.append(d)
            d += timedelta(1)
        return out


def availability(t: date, ice: BusinessCalendar) -> tuple:
    """(price_available_from, oi_available_from) for a settlement dated t.

    Interim rule: price from the next ICE trading day; open interest, published a
    business day late, one ICE trading day after that.
    """
    price = ice.next_open(t)
    return price, ice.next_open(price)


def from_config(cfg: dict) -> tuple:
    """(ICE trading calendar, London banking calendar)."""
    ic = cfg["ice_calendar"]
    closed = [*ic["closed_no_rows"], *ic["closed_no_price"], *ic["closed_carried"], *ic["confirmed_ice"],
              *ic["provisional"]]
    if len(closed) != len(set(closed)):
        raise DataError("ice_calendar: a closure is listed twice")
    ice = BusinessCalendar(closed, ic["coverage_start"], ic["coverage_end"], "ICE Brent trading calendar")
    lh = cfg["london_holidays"]
    london = BusinessCalendar(lh["dates"], lh["coverage_start"], lh["coverage_end"], "London banking calendar")
    return ice, london
