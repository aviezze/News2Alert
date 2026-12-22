from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, computed_field, model_validator


class Quality(StrEnum):
    LIVE = "LIVE"
    DELAYED = "DELAYED"
    DEMO = "DEMO"


Price = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Volume = Annotated[int, Field(ge=0)]


class Quote(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    price: Price
    prev_close: Price | None = None
    open: Price | None = None
    high: Price | None = None
    low: Price | None = None
    volume: Volume | None = None
    event_time: AwareDatetime
    received_time: AwareDatetime
    source: str
    quality: Quality
    note: str = ""  # something the reader should know about this price

    @computed_field
    @property
    def change(self) -> float | None:
        return None if self.prev_close is None else self.price - self.prev_close

    @computed_field
    @property
    def change_pct(self) -> float | None:
        return None if self.prev_close is None else 100 * (self.price / self.prev_close - 1)


class Bar(BaseModel):
    """One candle. `ts` is when the candle starts."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    interval: str
    ts: AwareDatetime
    open: Price
    high: Price
    low: Price
    close: Price
    volume: Volume | None = None
    source: str
    quality: Quality

    @model_validator(mode="after")
    def _ordered(self):
        if self.low > min(self.open, self.close) or self.high < max(self.open, self.close):
            raise ValueError("high and low must contain open and close")
        return self


class Update(BaseModel):
    quotes: list[Quote] = []
    bars: list[Bar] = []


class ProviderStatus(BaseModel):
    name: str
    quality: Quality
    state: str  # connecting | up | down | rate_limited | standby
    detail: str = ""
    last_update: datetime | None = None
    retry_at: datetime | None = None
