"""NSE market clock. Sessions are looked up by date because NSE changed them twice in 2026.

Times are for stocks that take part in the closing auction, which covers every Nifty 50 stock.
"""

import json
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from functools import lru_cache
from importlib.resources import files
from zoneinfo import ZoneInfo

from pydantic import BaseModel

IST = ZoneInfo("Asia/Kolkata")


class Session(StrEnum):
    CLOSED = "CLOSED"
    PRE_OPEN = "PRE_OPEN"
    OPEN = "OPEN"
    CLOSING_AUCTION = "CLOSING_AUCTION"
    POST_CLOSE = "POST_CLOSE"


LABELS = {
    Session.CLOSED: "Market closed",
    Session.PRE_OPEN: "Pre-open",
    Session.OPEN: "Market open",
    Session.CLOSING_AUCTION: "Closing auction",
    Session.POST_CLOSE: "Post-close",
}


class MarketStatus(BaseModel):
    session: Session
    label: str
    is_open: bool
    now: datetime
    next_change: datetime
    confirmed: bool
    note: str


Phase = tuple[Session, datetime, datetime]


@lru_cache(maxsize=1)
def _calendar() -> dict:
    return json.loads(files("news2alert.market").joinpath("calendar.json").read_text("utf-8"))


def holiday_name(day: date) -> str | None:
    """For a year whose list NSE has not published, the expected dates."""
    year, cal = str(day.year), _calendar()
    return (cal["holidays"].get(year) or cal["expected"].get(year, {})).get(day.isoformat())


def phases(day: date) -> list[Phase]:
    """Sessions for one day, in order. Empty when the exchange does not trade."""
    cal = _calendar()
    special = cal["special"].get(day.isoformat())
    if special:
        rows = special["phases"]
    elif day.weekday() >= 5 or holiday_name(day):
        return []
    else:
        rows = [s for s in cal["sessions"] if s["from"] <= day.isoformat()][-1]["phases"]
    return [
        (Session(name), *(datetime.combine(day, time.fromisoformat(t), IST) for t in (start, end)))
        for name, start, end in rows
    ]


def _to_ist(now: datetime) -> datetime:
    if now.tzinfo is None:
        raise ValueError("market clock needs a time with a time zone")
    return now.astimezone(IST)


def _note(day: date, confirmed: bool) -> str:
    special = _calendar()["special"].get(day.isoformat())
    if special:
        return special["note"]
    if name := holiday_name(day):
        return f"Holiday: {name}" if confirmed else f"Expected holiday: {name}. NSE has not confirmed it"
    if day.weekday() >= 5:
        return "Weekend"
    if not confirmed and str(day.year) in _calendar()["expected"]:
        return f"NSE's {day.year} holidays are the expected ones, not yet confirmed"
    if not confirmed:
        return f"NSE's {day.year} holiday list is not loaded yet, so a holiday could be missed"
    return ""


def market_status(now: datetime) -> MarketStatus:
    now = _to_ist(now)
    today = phases(now.date())
    session = next((name for name, start, end in today if start <= now < end), Session.CLOSED)

    edges = (edge for _, start, end in today for edge in (start, end) if edge > now)
    next_change = min(edges, default=None)
    day = now.date()
    while next_change is None:
        day += timedelta(days=1)
        upcoming = phases(day)
        next_change = upcoming[0][1] if upcoming else None

    confirmed = str(now.year) in _calendar()["holidays"]
    return MarketStatus(
        session=session,
        label=LABELS[session],
        is_open=session is Session.OPEN,
        now=now,
        next_change=next_change,
        confirmed=confirmed,
        note=_note(now.date(), confirmed),
    )


def last_trading_moment(now: datetime) -> datetime:
    """`now` while continuous trading runs, otherwise the end of the latest finished session."""
    now = _to_ist(now)
    day = now.date()
    while True:
        for name, start, end in reversed(phases(day)):
            if name is Session.OPEN and start <= now:
                return min(now, end)
        day -= timedelta(days=1)
