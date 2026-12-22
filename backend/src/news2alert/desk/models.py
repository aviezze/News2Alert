from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Kind = Literal["price_above", "price_below", "news_good", "news_bad", "unusual"]
Least = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL", "OFF"]
MOST_RULES = 100


class NewRule(BaseModel):
    symbol: str
    kind: Kind
    value: float | None = Field(None, gt=0, le=10_000_000)

    @model_validator(mode="after")
    def _needs_a_number(self):
        if self.kind.startswith("price") and self.value is None:
            raise ValueError("a price alert needs a price")
        if self.kind == "unusual" and not (self.value and self.value <= 100):
            raise ValueError("unusual activity runs from 1 to 100")
        return self


class Rule(NewRule):
    """Rings once, then rests."""

    id: str
    created_at: datetime
    fired_at: datetime | None = None
    said: str | None = None


class PhoneAlerts(BaseModel):
    """Which alerts go to Telegram and email. The names are from when only sudden moves did."""

    shocks_from: Least = "MEDIUM"
    only_watchlist: bool = False
    brief: bool = True  # the morning and evening brief, on Telegram


class Desk(BaseModel):
    """What the owner of this copy has set up."""

    watchlist: list[str] = []
    rules: list[Rule] = []
    phone: PhoneAlerts = PhoneAlerts()


class Chat(BaseModel):
    chat: int = Field(exclude=True)
    name: str
    paused: bool = False


class DeskView(Desk):
    chat: Chat | None = None  # the reader's own Telegram chat
    bot: str | None = None  # the bot's user name; None: no bot is running
    bot_problem: str = ""  # told to the owner only
    email: bool = False


class Note(BaseModel):
    """One of the owner's own alerts, on its way to the open pages."""

    id: str
    owner: int = 1
    symbol: str
    text: str
    at: datetime
