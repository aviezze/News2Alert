from datetime import timedelta

import pytest
from conftest import OPEN_AT

from news2alert.radar.price import Reading, Signal
from news2alert.radar.shocks import Severity, assess, episodes, severity


def reading(points, direction=-1, move=-6.0):
    return Reading(points, direction, move, (Signal("day", points, "Down a lot."),))


def test_severity_steps():
    assert [severity(p) for p in (10, 25, 40, 60, 75)] == [None, "LOW", "MEDIUM", "HIGH", "CRITICAL"]


def test_news_adds_to_price():
    news = [Signal("headline", 15, "“X resigns”")]
    assert assess(reading(50), news).score == 65
    assert assess(reading(95), news).score == 100


def test_news_alone_gives_its_own_direction():
    found = assess(Reading(), [Signal("headline", 15, "Bad", -1), Signal("stories", 10, "Many")])
    assert found.direction == -1
    assert found.score == 25


def at(minute, score, direction=-1):
    return OPEN_AT + timedelta(minutes=minute), assess(reading(score, direction), [])


def test_one_event_is_one_episode_that_can_get_worse():
    [one] = episodes([at(5, 10), at(10, 30), at(15, 65), at(20, 50), at(25, 28)])
    assert one.started_at == OPEN_AT + timedelta(minutes=10)
    assert one.severity is Severity.HIGH
    assert one.peak_at == OPEN_AT + timedelta(minutes=15)
    assert one.ended_at is None


def test_an_episode_ends_after_half_an_hour_of_calm_and_a_new_one_can_start():
    calm = [at(m, 3) for m in range(20, 60, 5)]
    first, second = episodes([at(10, 40), *calm, at(65, 45)])
    assert first.ended_at == OPEN_AT + timedelta(minutes=50)
    assert second.started_at == OPEN_AT + timedelta(minutes=65)


def test_flickering_around_the_line_does_not_make_many_alerts():
    steps = [at(5 + 5 * i, 26 if i % 2 else 20) for i in range(30)]
    assert len(episodes(steps)) == 1


def test_a_reversal_is_a_new_episode():
    down, up = episodes([at(10, 50, -1), at(15, 48, -1), at(60, 55, 1)])
    assert (down.direction, up.direction) == (-1, 1)


def test_nothing_happened():
    assert episodes([at(5, 3), at(10, 20)]) == []


@pytest.mark.parametrize("empty", [[], None])
def test_no_steps(empty):
    assert episodes(empty or []) == []
