import os
from datetime import datetime, timedelta

import asyncpg
import pytest
import redis.asyncio as redis

from news2alert.market.clock import IST
from news2alert.models import Bar, Quality, Quote
from news2alert.news.models import NewsItem

DATABASE = os.environ.get("TEST_DATABASE_URL", "postgresql://news2alert:news2alert@127.0.0.1:5432/news2alert_test")
REDIS = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
OPEN_AT = datetime(2026, 12, 21, 9, 15, tzinfo=IST)


def make_quote(symbol="TCS", price=100.0, minute=1, quality=Quality.DELAYED, **kw) -> Quote:
    at = OPEN_AT + timedelta(minutes=minute)
    base = dict(
        symbol=symbol, price=price, prev_close=99.0, event_time=at, received_time=at, source="t", quality=quality
    )
    return Quote(**(base | kw))


def make_bar(symbol="TCS", minute=0, close=100.0, quality=Quality.DELAYED) -> Bar:
    return Bar(
        symbol=symbol,
        interval="1m",
        ts=OPEN_AT + timedelta(minutes=minute),
        open=close,
        high=close + 1,
        low=close - 1,
        close=close,
        volume=10,
        source="t",
        quality=quality,
    )


def make_news(id="n1", **kw) -> NewsItem:
    base = dict(
        id=id, source="bs-markets", label="Business Standard", kind="news", title=f"Story {id}",
        url="https://example.com/a", author=None, published_at=OPEN_AT, seen_at=OPEN_AT, symbols=("TCS",),
        market=False, tone="NEUTRAL", confidence=0.8, score=0.0, model="finbert",
    )  # fmt: skip
    return NewsItem(**(base | kw))


@pytest.fixture
async def database_url():
    conn = await asyncpg.connect(DATABASE)
    await conn.execute("DROP SCHEMA IF EXISTS real CASCADE; DROP SCHEMA IF EXISTS demo CASCADE")
    await conn.close()
    return DATABASE


@pytest.fixture
async def redis_url():
    client = redis.from_url(REDIS)
    await client.flushdb()
    await client.aclose()
    return REDIS
