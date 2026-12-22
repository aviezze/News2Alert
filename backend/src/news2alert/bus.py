from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

import redis.asyncio as redis
from pydantic import BaseModel, TypeAdapter

from .models import ProviderStatus, Quality, Quote, Update
from .news.flows import Flow
from .news.models import NewsItem, NewsStatus
from .radar.models import RadarStatus, ShockMessage

NEWS = TypeAdapter(list[NewsItem])
MOST_WAITING = 1000


class Replay(BaseModel):
    kind: str
    label: str
    speed: float
    max_silence: float


class WorkerStatus(BaseModel):
    providers: list[ProviderStatus]
    replay: Replay | None = None


class Outgoing(BaseModel):
    account: int
    text: str
    at: datetime
    private: bool = False


class BotStatus(BaseModel):
    username: str | None
    problem: str = ""


class Bus:
    """Latest prices and live updates in Redis. One writer (the worker), any number of readers."""

    def __init__(self, client: redis.Redis, namespace: str):
        self.client = client
        self._demo = namespace == "demo"
        self._quotes = f"{namespace}:quotes"
        self._updates = f"{namespace}:updates"
        self._status = f"{namespace}:worker"
        self._news = f"{namespace}:news"
        self._news_status = f"{namespace}:news-worker"
        self._flow = f"{namespace}:flow"
        self._outbox = f"{namespace}:outbox"
        self._bot = f"{namespace}:bot"
        self._shocks = f"{namespace}:shocks"
        self._radar_status = f"{namespace}:radar"
        self._seen: dict[str, datetime] = {}

    @classmethod
    @asynccontextmanager
    async def open(cls, url: str, namespace: str) -> AsyncIterator["Bus"]:
        client = redis.from_url(url, health_check_interval=15)
        try:
            bus = cls(client, namespace)
            bus._seen = {q.symbol: q.event_time for q in await bus.latest()}
            yield bus
        finally:
            await client.aclose()

    async def publish(self, update: Update) -> Update:
        """Sends the new quotes. Returns them, with the bars. A replay may go back in time, because it loops."""
        if any((x.quality is Quality.DEMO) != self._demo for x in (*update.quotes, *update.bars)):
            raise ValueError("demo and real prices must not mix")
        fresh = update.quotes
        if not self._demo:
            fresh = [q for q in fresh if q.symbol not in self._seen or q.event_time >= self._seen[q.symbol]]
        if fresh:
            async with self.client.pipeline(transaction=True) as pipe:
                pipe.hset(self._quotes, mapping={q.symbol: q.model_dump_json() for q in fresh})
                pipe.publish(self._updates, Update(quotes=fresh).model_dump_json())
                await pipe.execute()
            self._seen |= {q.symbol: q.event_time for q in fresh}
        return Update(quotes=fresh, bars=update.bars)

    async def latest(self) -> list[Quote]:
        return [Quote.model_validate_json(raw) for raw in (await self.client.hgetall(self._quotes)).values()]

    async def subscribe(self) -> AsyncIterator[Update]:
        async for data in self._listen(self._updates):
            yield Update.model_validate_json(data)

    async def _listen(self, name: str) -> AsyncIterator[bytes]:
        async with self.client.pubsub(ignore_subscribe_messages=True) as channel:
            await channel.subscribe(name)
            async for message in channel.listen():
                yield message["data"]

    async def publish_news(self, items: list[NewsItem]) -> None:
        if any(i.simulated != self._demo for i in items):
            raise ValueError("demo and real news must not mix")
        await self.client.publish(self._news, NEWS.dump_json(items))

    async def subscribe_news(self) -> AsyncIterator[list[NewsItem]]:
        async for data in self._listen(self._news):
            yield NEWS.validate_json(data)

    async def set_news_status(self, status: NewsStatus, ttl: int) -> None:
        await self.client.set(self._news_status, status.model_dump_json(), ex=ttl)

    async def set_flow(self, flow: Flow) -> None:
        await self.client.set(self._flow, flow.model_dump_json())

    async def flow(self) -> Flow | None:
        raw = await self.client.get(self._flow)
        return Flow.model_validate_json(raw) if raw else None

    async def news_status(self) -> NewsStatus | None:
        raw = await self.client.get(self._news_status)
        return NewsStatus.model_validate_json(raw) if raw else None

    async def send_later(self, account: int, text: str, at: datetime, private: bool = False) -> None:
        """Queues a Telegram message; the bot sends it. `private`: a code, sent even while alerts are paused."""
        if self._demo and not private:
            raise ValueError("a replay must never reach a phone")
        message = Outgoing(account=account, text=text, at=at, private=private)
        async with self.client.pipeline(transaction=True) as pipe:  # nothing piles up while no bot is running
            pipe.rpush(self._outbox, message.model_dump_json())
            pipe.ltrim(self._outbox, -MOST_WAITING, -1)
            pipe.expire(self._outbox, 3600)
            await pipe.execute()

    async def next_message(self, wait: float) -> Outgoing | None:
        found = await self.client.blpop([self._outbox], timeout=wait)
        return Outgoing.model_validate_json(found[1]) if found else None

    async def set_bot_status(self, status: BotStatus, ttl: int) -> None:
        await self.client.set(self._bot, status.model_dump_json(), ex=ttl)

    async def bot_status(self) -> BotStatus | None:
        raw = await self.client.get(self._bot)
        return BotStatus.model_validate_json(raw) if raw else None

    async def publish_shocks(self, message: ShockMessage) -> None:
        if any(s.simulated != self._demo for s in message.items):
            raise ValueError("demo and real alerts must not mix")
        await self.client.publish(self._shocks, message.model_dump_json())

    async def subscribe_shocks(self) -> AsyncIterator[ShockMessage]:
        async for data in self._listen(self._shocks):
            yield ShockMessage.model_validate_json(data)

    async def set_radar_status(self, status: RadarStatus, ttl: int) -> None:
        await self.client.set(self._radar_status, status.model_dump_json(), ex=ttl)

    async def radar_status(self) -> RadarStatus | None:
        raw = await self.client.get(self._radar_status)
        return RadarStatus.model_validate_json(raw) if raw else None

    async def set_worker_status(self, status: WorkerStatus, ttl: int) -> None:
        await self.client.set(self._status, status.model_dump_json(), ex=ttl)

    async def worker_status(self) -> WorkerStatus | None:
        raw = await self.client.get(self._status)
        return WorkerStatus.model_validate_json(raw) if raw else None

    async def clear(self) -> None:
        await self.client.delete(self._quotes, self._status)
        self._seen = {}
