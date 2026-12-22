"""Real days from the past, played again, to see whether the alerts would have worked."""

import asyncio
from datetime import date, datetime, timedelta
from importlib.resources import files
from pathlib import Path

import numpy as np
from pydantic import AwareDatetime, BaseModel, TypeAdapter

from ..market.clock import IST
from ..market.universe import tracked
from ..models import Bar, Quality, Quote
from ..news.models import NewsItem
from ..news.scoring import Scorer
from ..providers.base import ProviderError
from ..providers.demo_pack import Headline, Pack, PackPast, save
from .history import Past
from .models import Shock
from .price import SLOT, SLOTS

BEFORE = timedelta(days=75)
MINUTE = timedelta(minutes=1)


class EventHeadline(BaseModel):
    title: str
    url: str
    label: str
    published_at: AwareDatetime


class Event(BaseModel):
    symbol: str
    date: date
    headlines: list[EventHeadline]


EVENTS = TypeAdapter(list[Event]).validate_json(files("news2alert.radar").joinpath("events.json").read_bytes())


def past_of(pack: Pack, symbol: str) -> Past:
    kept = pack.past[symbol]
    moves, volumes = (np.array(table, dtype=float) for table in (kept.moves, kept.volumes))
    return Past(np.array(kept.closes), [], moves, volumes, np.full_like(moves, np.nan))


def _slot(ts: datetime) -> int:
    local = ts.astimezone(IST)
    return (local.hour * 60 + local.minute - 555) // SLOT


def _past(bars: list[Bar], day: date) -> PackPast:
    """Quarter-hours estimated from hours: a quarter of the volume, and half the move, as for a random walk."""
    days: dict[date, list[Bar]] = {}
    for bar in bars:
        if (when := bar.ts.astimezone(IST).date()) < day:
            days.setdefault(when, []).append(bar)
    closes, moves, volumes = [], [], []
    for when in sorted(days):
        move, volume = np.full(SLOTS, np.nan), np.full(SLOTS, np.nan)
        for bar in days[when]:
            start = _slot(bar.ts)
            parts = min(4, SLOTS - start)
            move[start : start + parts] = 100 * (bar.close / bar.open - 1) / parts**0.5
            volume[start : start + parts] = np.nan if bar.volume is None else bar.volume / parts
        closes.append(days[when][-1].close)
        moves.append([None if np.isnan(v) else float(v) for v in move])
        volumes.append([None if np.isnan(v) else float(v) for v in volume])
    return PackPast(closes=closes, moves=moves, volumes=volumes)


async def record_event(
    provider, symbol: str, day: date, folder: Path, symbols: list[str] | None = None, pause: float = 1
) -> Path:
    """Saves a past day as a replay. Yahoo keeps hourly prices for about two years, but minute prices only for a month."""
    start = datetime.combine(day, datetime.min.time(), IST)
    bars, prev_close, past = [], {}, {}
    for name in symbols or [s for s in tracked() if s != "INDIA VIX"]:
        try:
            hours = await provider.get_history(name, "60m", start - BEFORE, start + timedelta(days=1))
        except ProviderError:
            continue
        finally:
            await asyncio.sleep(pause)
        before = [b for b in hours if b.ts.astimezone(IST).date() < day]
        on_day = [b for b in hours if b.ts.astimezone(IST).date() == day and 0 <= _slot(b.ts) < SLOTS]
        if not before or not on_day:
            continue
        prev_close[name], past[name] = before[-1].close, _past(hours, day)
        for bar in on_day:
            # The price of an hour is known when it ends, so it is placed on the hour's last minute.
            end = min(bar.ts + timedelta(hours=1), start + timedelta(hours=15, minutes=30)) - MINUTE
            bars.append(
                bar.model_copy(update={"interval": "1m", "ts": end, "source": "recorded", "quality": Quality.DEMO})
            )
    if symbol not in prev_close:
        raise SystemExit(f"Could not record {symbol} on {day:%d %b %Y}: Yahoo has no prices for it.")
    known = next((e.headlines for e in EVENTS if (e.symbol, e.date) == (symbol, day)), [])
    pack = Pack(
        kind="recorded",
        label=f"{symbol} on {day:%d %b %Y}, hourly prices",
        prev_close=prev_close,
        bars=bars,
        headlines=[Headline(symbol=symbol, **h.model_dump()) for h in known],
        past=past,
    )
    return save(pack, folder / f"event-{symbol}-{day.isoformat()}.json.gz")


def news_of(pack: Pack) -> dict[str, list[NewsItem]]:
    """The recorded headlines, scored without a model."""
    found: dict[str, list[NewsItem]] = {}
    for n, h in enumerate(pack.headlines):
        tone = Scorer().score([("news", h.title.removeprefix("Simulated: "))])[0]
        found.setdefault(h.symbol, []).append(
            NewsItem(id=str(n), source="demo", label=h.label, kind="news", title=h.title, url=h.url, author=None,
                     published_at=h.published_at, seen_at=h.published_at, symbols=(h.symbol,), market=False, tone=tone.tone,
                     confidence=tone.confidence, score=tone.score, model=tone.model, simulated=True)
        )  # fmt: skip
    return found


def replay(pack: Pack) -> list[Shock]:
    """Every alert the recorded day would have raised."""
    from .worker import Radar, lay_out

    radar = Radar(list(pack.past), simulated=True)
    for symbol in pack.past:
        radar.add(symbol, past_of(pack, symbol))
    bars: dict[str, list[Bar]] = {}
    for bar in pack.bars:
        bars.setdefault(bar.symbol, []).append(bar)
    quotes = [
        Quote(symbol=s, price=rows[-1].close, prev_close=pack.prev_close.get(s), event_time=rows[-1].ts + MINUTE,
              received_time=rows[-1].ts, source="recorded", quality=Quality.DEMO)
        for s, rows in bars.items()
    ]  # fmt: skip
    today = lay_out(quotes, bars)
    return radar.look(today, news_of(pack), None, max(q.event_time for q in quotes))[0] if today else []
