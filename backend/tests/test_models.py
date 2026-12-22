import math
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from news2alert.models import Bar, Quality, Quote

NOW = datetime(2026, 12, 21, 5, 0, tzinfo=UTC)


def quote(**changes) -> Quote:
    base = dict(
        symbol="TCS",
        price=110.0,
        prev_close=100.0,
        event_time=NOW,
        received_time=NOW,
        source="t",
        quality=Quality.DELAYED,
    )
    return Quote(**(base | changes))


def test_change_is_computed_from_previous_close():
    q = quote()
    assert q.change == pytest.approx(10)
    assert q.change_pct == pytest.approx(10)


def test_change_is_unknown_without_previous_close():
    assert quote(prev_close=None).change is None
    assert quote(prev_close=None).change_pct is None


@pytest.mark.parametrize("price", [math.nan, math.inf, 0, -5])
def test_impossible_prices_are_refused(price):
    with pytest.raises(ValidationError):
        quote(price=price)


def test_times_must_carry_a_zone():
    with pytest.raises(ValidationError):
        quote(event_time=datetime(2026, 12, 21))  # noqa: DTZ001


def test_bar_with_high_below_low_is_refused():
    with pytest.raises(ValidationError):
        Bar(symbol="TCS", interval="1m", ts=NOW, open=10, high=9, low=11, close=10, source="t", quality=Quality.DEMO)


def test_quote_survives_json():
    assert Quote.model_validate_json(quote().model_dump_json()) == quote()
