from datetime import datetime

import pytest

from news2alert.market.clock import IST, Session, last_trading_moment, market_status


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=IST)


@pytest.mark.parametrize(
    ("moment", "session"),
    [
        ("2026-12-21 08:59:59", Session.CLOSED),
        ("2026-12-21 09:00:00", Session.PRE_OPEN),
        ("2026-12-21 09:14:59", Session.PRE_OPEN),
        ("2026-12-21 09:15:00", Session.OPEN),
        ("2026-12-21 15:29:59", Session.OPEN),
        ("2026-12-21 15:30:00", Session.CLOSING_AUCTION),
        ("2026-12-21 15:40:00", Session.CLOSED),
        ("2026-12-21 15:50:00", Session.POST_CLOSE),
        ("2026-12-21 16:00:00", Session.CLOSED),
    ],
)
def test_sessions_from_7_december_2026(moment, session):
    assert market_status(at(moment)).session is session


def test_auction_was_earlier_between_august_and_december_2026():
    assert market_status(at("2026-12-04 15:14:59")).session is Session.OPEN
    assert market_status(at("2026-12-04 15:15:00")).session is Session.CLOSING_AUCTION
    assert market_status(at("2026-12-04 15:35:00")).session is Session.CLOSED


def test_no_closing_auction_before_august_2026():
    assert market_status(at("2026-07-31 15:29:00")).session is Session.OPEN
    assert market_status(at("2026-07-31 15:31:00")).session is Session.CLOSED


def test_holiday_is_closed_and_named():
    status = market_status(at("2026-12-25 11:00:00"))
    assert not status.is_open
    assert "Christmas" in status.note


def test_weekend_is_closed_and_points_to_monday():
    status = market_status(at("2026-12-19 11:00:00"))
    assert not status.is_open
    assert status.next_change == at("2026-12-21 09:00:00")


def test_next_change_skips_christmas_and_the_weekend():
    assert market_status(at("2026-12-24 17:00:00")).next_change == at("2026-12-28 09:00:00")


def test_muhurat_session_opens_on_a_sunday():
    assert market_status(at("2026-11-08 14:30:00")).is_open
    assert not market_status(at("2026-11-08 11:00:00")).is_open


def test_expected_holidays_are_used_but_marked_as_unconfirmed():
    status = market_status(at("2027-01-05 11:00:00"))
    assert status.is_open and not status.confirmed and "not yet confirmed" in status.note
    holiday = market_status(at("2027-01-26 11:00:00"))
    assert not holiday.is_open and "Expected holiday: Republic Day" in holiday.note
    assert "not loaded" in market_status(at("2028-01-05 11:00:00")).note
    assert market_status(at("2026-12-21 11:00:00")).confirmed


def test_utc_input_is_converted():
    assert market_status(datetime.fromisoformat("2026-12-21T04:00:00+00:00")).session is Session.OPEN


def test_naive_time_is_refused():
    with pytest.raises(ValueError):
        market_status(datetime(2026, 12, 21, 10, 0))  # noqa: DTZ001


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-12-21 11:00:00", "2026-12-21 11:00:00"),
        ("2026-12-21 20:00:00", "2026-12-21 15:30:00"),
        ("2026-12-21 08:00:00", "2026-12-18 15:30:00"),
        ("2026-12-21 09:05:00", "2026-12-18 15:30:00"),
        ("2026-12-26 12:00:00", "2026-12-24 15:30:00"),
        ("2026-12-05 12:00:00", "2026-12-04 15:15:00"),
    ],
)
def test_last_trading_moment(now, expected):
    assert last_trading_moment(at(now)) == at(expected)
