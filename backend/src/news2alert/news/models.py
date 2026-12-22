import json
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class Tone(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    MIXED = "MIXED"  # good and bad at once, or two readings that disagree


EVENTS = {
    "results": "Results", "guidance": "Outlook", "order": "Order or contract", "deal": "Takeover or merger",
    "stake": "Stake sale", "funds": "Fund raising", "payout": "Dividend, buyback, bonus or split", "rating": "Analyst rating",
    "people": "Change at the top", "regulator": "Regulator or court", "business": "Products or expansion",
    "incident": "Accident or disruption", "sector": "Economy or sector", "price_move": "Price move", "other": "Other news",
}  # fmt: skip
SIZE = (0.2, 0.4, 0.7, 1.0)  # what a clear tone counts, by impact
SIGN = {Tone.BULLISH: 1, Tone.BEARISH: -1}


class Reading(BaseModel):
    """What Gemini makes of a story for one share."""

    model_config = ConfigDict(frozen=True)

    event: str
    claim: Literal["official", "report", "rumour", "opinion"]
    tone: Tone
    impact: int = Field(ge=0, le=3)
    reason: str = ""
    agreed: bool | None = None  # whether two readings agreed. None: it was read once

    @field_validator("event")
    @classmethod
    def _known(cls, event: str) -> str:
        if event not in EVENTS:
            raise ValueError("unknown event")
        return event

    def as_tone(self) -> dict[str, Any]:
        return {
            "tone": self.tone,
            "score": SIGN.get(self.tone, 0) * SIZE[self.impact],
            "confidence": 1.0,
            "model": "gemini",
        }


class RawItem(BaseModel):
    """One story, filing or post as it arrived, already cleaned."""

    model_config = ConfigDict(frozen=True)

    id: str
    source: str
    label: str = ""  # set when it differs from the source's own name
    kind: str  # news | filing | official | social
    title: str
    detail: str = ""  # used to understand the item; never shown
    url: str | None = None
    author: str | None = None
    published_at: AwareDatetime
    reach: int = 0
    author_days: int | None = None  # how old the account is
    symbols: tuple[str, ...] | None = None  # set when the source itself says which company
    market: bool = False


class Sentiment(BaseModel):
    model_config = ConfigDict(frozen=True)

    tone: Tone
    bullish: float
    bearish: float
    neutral: float
    model: str  # finbert | twitter-roberta | small | words
    promo: tuple[str, ...] = ()  # why the wording looks promotional

    @property
    def confidence(self) -> float:
        return max(self.bullish, self.bearish, self.neutral)

    @property
    def score(self) -> float:
        return self.bullish - self.bearish


class NewsItem(BaseModel):
    """What the pages show."""

    id: str
    source: str
    label: str
    kind: str
    title: str
    url: str | None
    author: str | None
    published_at: AwareDatetime
    seen_at: AwareDatetime
    symbols: tuple[str, ...]
    market: bool
    tone: Tone
    confidence: float
    score: float
    model: str
    promo: tuple[str, ...] = ()
    reach: int = 0
    also: tuple[str, ...] = ()  # other sources that carried the same story
    also_at: tuple[AwareDatetime, ...] = ()  # and when, in the same order
    author_days: int | None = None
    routine: str = ""  # what kind of paperwork, for a filing that says nothing new
    readings: dict[str, Reading] = {}  # by share; empty until Gemini has read the story
    simulated: bool = False

    @field_validator("readings", mode="before")
    @classmethod
    def _from_database(cls, kept: Any) -> Any:
        return json.loads(kept) if isinstance(kept, str) else kept

    def about(self, symbol: str) -> "NewsItem":
        """The story as it reads for one of its shares. It can be good for one and bad for another."""
        reading = self.readings.get(symbol)
        return self.model_copy(update={"readings": {symbol: reading}, **reading.as_tone()}) if reading else self

    @property
    def reading(self) -> Reading | None:
        """Gemini's view of a story about one share."""
        return next(iter(self.readings.values())) if len(self.readings) == 1 else None


class SourceStatus(BaseModel):
    name: str
    label: str
    state: str  # waiting | up | down | off
    detail: str = ""
    every: int  # seconds between checks
    checked_at: datetime | None = None
    newest_at: datetime | None = None
    items_today: int = 0


class ModelStatus(BaseModel):
    name: str
    label: str
    state: str  # off | waiting | downloading | ready | failed
    detail: str = ""
    progress: float | None = None  # 0 to 1


class Accuracy(BaseModel):
    model: str
    test_set: str
    items: int
    accuracy: float
    macro_f1: float


class ReaderStatus(BaseModel):
    """How Gemini is doing."""

    state: str  # off | up | resting
    detail: str = ""
    used: int = 0  # requests today, for everything together
    limit: int = 0
    read_at: datetime | None = None


class NewsStatus(BaseModel):
    sources: list[SourceStatus]
    models: list[ModelStatus]
    accuracy: list[Accuracy] = []
    reader: ReaderStatus | None = None
