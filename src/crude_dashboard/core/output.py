"""Standard output returned by every indicator."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

STATUS_OK = "ok"
STATUS_MISSING = "data missing"
_STATUSES = (STATUS_OK, STATUS_MISSING)
FREQUENCIES = ("daily", "weekly")


@dataclass(frozen=True)
class IndicatorOutput:
    name: str
    value: int | float | None  # int for contract counts (exact), float for shares
    percentile: float | None  # 0..1, vs history available at available_from
    change_since_last_period: int | float | None
    flag: str | None  # descriptive label only
    source: str
    as_of_date: date | None  # date the data describes
    available_from: date | None  # first date the data could be acted on
    frequency: str  # "daily" or "weekly"
    status: str

    def __post_init__(self):
        if self.status not in _STATUSES:
            raise ValueError(f"status must be one of {_STATUSES}, got {self.status!r}")
        if self.frequency not in FREQUENCIES:
            raise ValueError(f"frequency must be one of {FREQUENCIES}, got {self.frequency!r}")
        if self.status == STATUS_OK and self.value is None:
            raise ValueError("status 'ok' requires a value")
        if self.percentile is not None and not 0.0 <= self.percentile <= 1.0:
            raise ValueError(f"percentile must be in [0, 1], got {self.percentile}")
        if (self.as_of_date is not None and self.available_from is not None
                and self.available_from < self.as_of_date):
            raise ValueError("available_from cannot be before as_of_date")
