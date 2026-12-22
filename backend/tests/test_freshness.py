from datetime import datetime, timedelta

import pytest

from news2alert.freshness import is_showable
from news2alert.market.clock import IST
from news2alert.models import Quality, Quote

AGE = timedelta(minutes=25)


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=IST)


def quote(event, received=None, quality=Quality.DELAYED):
    return Quote(
        symbol="TCS", price=1, event_time=at(event), received_time=at(received or event), source="t", quality=quality
    )


@pytest.mark.parametrize(
    ("now", "event", "shown"),
    [
        ("2026-12-21 11:00", "2026-12-21 10:44", True),  # Yahoo's usual delay
        ("2026-12-21 11:00", "2026-12-21 10:30", False),  # feed stopped half an hour ago
        ("2026-12-21 11:00", "2026-12-18 15:30", False),  # Friday's close is not a Monday price
        ("2026-12-21 09:20", "2026-12-18 15:30", True),  # delayed feed has not reached the open yet
        ("2026-12-21 09:45", "2026-12-18 15:30", False),
        ("2026-12-21 22:00", "2026-12-21 15:29", True),  # night
        ("2026-12-21 22:00", "2026-12-21 14:00", False),  # feed died before the close
        ("2026-12-20 12:00", "2026-12-18 15:30", True),  # Sunday
        ("2026-12-26 12:00", "2026-12-24 15:30", True),  # after Christmas
        ("2026-12-21 15:45", "2026-12-21 15:22", True),  # auction running, delayed feed
    ],
)
def test_real_prices(now, event, shown):
    assert is_showable(quote(event), at(now), AGE, replay_age=timedelta(seconds=10)) is shown


def test_replay_is_judged_by_when_it_arrived():
    q = quote("2026-12-18 11:00", received="2026-12-21 20:00:00", quality=Quality.DEMO)
    assert is_showable(q, at("2026-12-21 20:00:05"), AGE, replay_age=timedelta(seconds=10))
    assert not is_showable(q, at("2026-12-21 20:01:00"), AGE, replay_age=timedelta(seconds=10))
