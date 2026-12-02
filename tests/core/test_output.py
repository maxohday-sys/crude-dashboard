import dataclasses
from datetime import date

import pytest

from crude_dashboard.core.output import IndicatorOutput, STATUS_OK, STATUS_MISSING


def make(**overrides):
    fields = dict(
        name="positioning.mm_net",
        value=100.0,
        percentile=0.5,
        change_since_last_period=-3.0,
        flag="neutral",
        source="test",
        as_of_date=date(2011, 9, 6),
        available_from=date(2011, 9, 12),
        frequency="weekly",
        status=STATUS_OK,
    )
    fields.update(overrides)
    return IndicatorOutput(**fields)


def test_fields_match_standard_output():
    names = [f.name for f in dataclasses.fields(IndicatorOutput)]
    assert names == [
        "name", "value", "percentile", "change_since_last_period", "flag",
        "source", "as_of_date", "available_from", "frequency", "status",
    ]


def test_ok_output():
    out = make()
    assert out.status == "ok"


def test_status_values():
    assert STATUS_OK == "ok"
    assert STATUS_MISSING == "data missing"


def test_rejects_unknown_status():
    with pytest.raises(ValueError):
        make(status="stale")


def test_missing_output_allows_empty_values():
    out = make(value=None, percentile=None, change_since_last_period=None,
               flag=None, status=STATUS_MISSING)
    assert out.value is None


def test_ok_requires_value():
    with pytest.raises(ValueError):
        make(value=None)


def test_available_from_not_before_as_of():
    with pytest.raises(ValueError):
        make(available_from=date(2011, 9, 5))


def test_percentile_range():
    with pytest.raises(ValueError):
        make(percentile=1.5)


def test_frozen():
    out = make()
    with pytest.raises(dataclasses.FrozenInstanceError):
        out.value = 1.0


@pytest.mark.parametrize("freq", ["daily", "weekly"])
def test_frequency_allowed(freq):
    assert make(frequency=freq).frequency == freq


@pytest.mark.parametrize("freq", ["Daily", "WEEKLY", "monthly", "", None])
def test_frequency_rejected(freq):
    with pytest.raises(ValueError, match="frequency"):
        make(frequency=freq)
