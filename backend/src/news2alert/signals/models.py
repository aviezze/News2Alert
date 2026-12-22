from datetime import date, datetime

from pydantic import BaseModel

from .backtest import Result
from .engine import Action, Profile, Reason, Scored


class Accuracy(BaseModel):
    first_year: int
    last_year: int
    forecasts: int
    right: float
    always_up: float
    error: float
    error_no_change: float


class Odds(BaseModel):
    """How often the price went the signal's way a week later, in years the model had not seen. No news in these."""

    right: float
    cases: int
    usual: float  # how often it went that way in any week


class SignalStatus(BaseModel):
    followed: int
    learned: int
    learning: bool
    accuracy: Accuracy | None = None
    tested: int = 0  # shares whose whole past was backtested
    beat_holding: int = 0  # and on how many of them the signals earned more than holding, after costs
    odds: dict[str, dict[str, Odds]] = {}  # risk profile, action
    checked_at: datetime | None = None


class SignalBoard(BaseModel):
    status: SignalStatus
    items: list[Scored] = []


class Signal(BaseModel):
    symbol: str
    action: Action
    score: float
    price: float
    stop: float | None  # only with BUY and ACCUMULATE
    target: float | None
    odds: Odds | None
    reasons: list[Reason]


class Signals(BaseModel):
    status: SignalStatus | None  # None: the signal service is not running
    profile: Profile
    items: list[Signal]


class Call(BaseModel):
    """A past signal and what happened in the five trading days after it."""

    day: date
    action: Action
    price: float
    later: float | None  # percent; None: the week is not over
    right: bool | None
    live: bool  # False: worked out afterwards from past prices, without news


class History(BaseModel):
    calls: list[Call]
    right: int
    judged: int


class Study(BaseModel):
    """One share's past, as the backtest needs it."""

    symbol: str
    days: list[date]
    opens: list[float]
    closes: list[float]
    parts: dict[str, list[float]]


__all__ = ["Accuracy", "Call", "History", "Odds", "Result", "Signal", "SignalBoard", "SignalStatus", "Signals", "Study"]
