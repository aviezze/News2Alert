from pydantic import AwareDatetime, BaseModel

from ..desk.models import Note
from .shocks import Severity


class Cause(BaseModel):
    title: str
    url: str | None
    label: str
    published_at: AwareDatetime


class Shock(BaseModel):
    """One sudden move, as the pages show it."""

    id: str
    symbol: str
    severity: Severity
    direction: int  # 1 up, -1 down, 0 not clear
    score: float
    move: float  # percent since the previous close, at the peak of the event
    started_at: AwareDatetime
    peak_at: AwareDatetime
    ended_at: AwareDatetime | None = None
    reasons: tuple[str, ...]
    causes: tuple[Cause, ...] = ()
    simulated: bool = False


class StoryAlert(BaseModel):
    """An important headline, or a burst of posts. It holds no price, so everyone may see it."""

    id: str
    symbol: str
    severity: Severity
    direction: int  # 1 good, -1 bad, 0 not clear
    title: str
    url: str | None
    label: str
    published_at: AwareDatetime
    at: AwareDatetime
    reasons: tuple[str, ...]


class ShockMessage(BaseModel):
    items: list[Shock]
    alert: bool  # whether an open page should ring
    notes: list[Note] = []  # alerts that people set for themselves
    stories: list[StoryAlert] = []


class ActivityItem(BaseModel):
    symbol: str
    score: int
    reasons: tuple[str, ...]
    posts: int


class RadarStatus(BaseModel):
    followed: int
    learned: int  # shares whose usual behaviour is known
    learning: bool = False  # False once every share has been tried
    past_days: int = 0
    past_alerts_per_day: float | None = None  # on those past days, from price and volume alone
    pattern_ready: bool = False
    activity: list[ActivityItem] = []
    checked_at: AwareDatetime | None = None
