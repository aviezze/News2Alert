import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from importlib.resources import files
from string import Template

import asyncpg
import structlog

from .models import Bar, Update
from .small_bars import SmallBars

log = structlog.get_logger()

# Set by cloud.py, for a free host: few connections, no price tables of Timescale's kind, and news kept in memory,
# because a free database counts every byte that leaves it.
SMALL = False

QUALITY_RULE = {"real": "quality IN ('LIVE', 'DELAYED')", "demo": "quality = 'DEMO'"}
BAR = ("symbol", "interval", "ts", "open", "high", "low", "close", "volume", "source", "quality")
WIDTH = {"1m": timedelta(minutes=1), "1d": timedelta(days=1)}


class Storage:
    def __init__(self, pool: asyncpg.Pool, namespace: str):
        self.pool = pool
        self._small = SmallBars.shared(namespace) if SMALL else None
        self.namespace = namespace

    @classmethod
    @asynccontextmanager
    async def open(cls, url: str, namespace: str) -> AsyncIterator["Storage"]:
        if namespace not in QUALITY_RULE:
            raise ValueError(f"unknown namespace {namespace!r}")
        async with asyncpg.create_pool(url, min_size=1, max_size=2 if SMALL else 5) as pool:
            storage = cls(pool, namespace)
            await storage._create_tables()
            yield storage

    async def _create_tables(self) -> None:
        sql = Template(files("news2alert").joinpath("schema.sql").read_text("utf-8"))
        async with self.pool.acquire() as conn, conn.transaction():
            # The API and the worker may start together; this lets one finish first.
            await conn.execute("SELECT pg_advisory_xact_lock(726451)")
            timescale = not SMALL and await conn.fetchval(
                "SELECT 1 FROM pg_available_extensions WHERE name = 'timescaledb'"
            )
            if timescale:
                await conn.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
            await conn.execute(sql.substitute(ns=self.namespace, only=QUALITY_RULE[self.namespace]))
            if timescale:
                for table, column in (("ticks", "event_time"), ("bars", "ts")):
                    await conn.execute(
                        "SELECT create_hypertable($1::regclass, $2::name, if_not_exists => TRUE, "
                        "chunk_time_interval => INTERVAL '7 days', migrate_data => TRUE)",
                        f"{self.namespace}.{table}",
                        column,
                    )
            elif not SMALL:
                log.warning("storage.no_timescaledb", detail="using plain PostgreSQL tables")

    async def write(self, update: Update) -> None:
        if self._small:
            await asyncio.to_thread(self._small.write, update.bars)
            return
        async with self.pool.acquire() as conn, conn.transaction():
            await conn.executemany(
                f"INSERT INTO {self.namespace}.ticks VALUES ($1, $2, $3, $4, $5, $6, $7) ON CONFLICT DO NOTHING",
                [
                    (q.symbol, q.event_time, q.price, q.volume, q.received_time, q.source, q.quality)
                    for q in update.quotes
                ],
            )
            await conn.executemany(
                f"""INSERT INTO {self.namespace}.bars VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                    ON CONFLICT (symbol, interval, ts) DO UPDATE SET
                      open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low, close = EXCLUDED.close,
                      volume = EXCLUDED.volume, source = EXCLUDED.source, quality = EXCLUDED.quality""",
                [
                    (b.symbol, b.interval, b.ts, b.open, b.high, b.low, b.close, b.volume, b.source, b.quality)
                    for b in update.bars
                ],
            )

    async def day_bars(
        self, symbols: list[str], interval: str, start: datetime, until: datetime
    ) -> dict[str, list[Bar]]:
        """Bars that start at or after `start` and have closed by `until`."""
        if self._small:
            end = until - WIDTH[interval]
            rows = {s: await asyncio.to_thread(self._small.between, s, interval, start, end, True) for s in symbols}
            return {s: [Bar(**dict(zip(BAR, r, strict=True))) for r in found] for s, found in rows.items() if found}
        rows = await self.pool.fetch(
            f"""SELECT * FROM {self.namespace}.bars
                WHERE symbol = ANY($1) AND interval = $2 AND ts >= $3 AND ts <= $4 ORDER BY symbol, ts""",
            symbols,
            interval,
            start,
            until - WIDTH[interval],
        )
        found: dict[str, list[Bar]] = {}
        for row in rows:
            found.setdefault(row["symbol"], []).append(Bar(**row))
        return found

    async def closes(self, symbols: list[str], start: datetime, until: datetime) -> dict[str, list[tuple[int, float]]]:
        """The same minutes, only their start (in ms) and closing price. For drawing, thousands at once."""
        end = until - WIDTH["1m"]
        if self._small:
            return await asyncio.to_thread(self._small.closes, symbols, start, end)
        rows = await self.pool.fetch(
            f"""SELECT symbol, (extract(epoch FROM ts) * 1000)::bigint, close FROM {self.namespace}.bars
                WHERE symbol = ANY($1) AND interval = '1m' AND ts >= $2 AND ts <= $3 ORDER BY symbol, ts""",
            symbols,
            start,
            end,
        )
        found: dict[str, list[tuple[int, float]]] = {}
        for symbol, at, close in rows:
            found.setdefault(symbol, []).append((at, close))
        return found

    async def bar_rows(self, symbol: str, interval: str, start: datetime, end: datetime) -> list[tuple]:
        """Rows of (start, open, close, volume), oldest first."""
        if self._small:
            rows = await asyncio.to_thread(self._small.between, symbol, interval, start, end, False)
            return [(r[2], r[3], r[6], r[7]) for r in rows]
        rows = await self.pool.fetch(
            f"""SELECT ts, open, close, volume FROM {self.namespace}.bars
                WHERE symbol = $1 AND interval = $2 AND ts >= $3 AND ts < $4 ORDER BY ts""",
            symbol,
            interval,
            start,
            end,
        )
        return [tuple(row) for row in rows]

    async def daily(self, symbol: str) -> list[tuple]:
        """Rows of (start, open, high, low, close) for every day, oldest first."""
        if self._small:
            return [r[2:7] for r in await asyncio.to_thread(self._small.between, symbol, "1d", None, None, True)]
        rows = await self.pool.fetch(
            f"""SELECT ts, open, high, low, close FROM {self.namespace}.bars
                WHERE symbol = $1 AND interval = '1d' ORDER BY ts""",
            symbol,
        )
        return [tuple(row) for row in rows]

    async def keep(self, day: date, since: datetime) -> None:
        """The small copy's days and quarter-hours, for its next start. Elsewhere they are in the database anyway."""
        if self._small:
            packed = await asyncio.to_thread(self._small.packed, since)
            async with self.pool.acquire() as conn, conn.transaction():
                await conn.execute(f"DELETE FROM {self.namespace}.kept_bars")
                await conn.execute(f"INSERT INTO {self.namespace}.kept_bars VALUES ($1, $2)", day, packed)

    async def bring_back(self) -> None:
        if self._small:
            packed = await self.pool.fetchval(f"SELECT value FROM {self.namespace}.kept_bars ORDER BY day DESC LIMIT 1")
            if packed:
                await asyncio.to_thread(self._small.unpack, packed)

    async def count(self, table: str) -> int:
        if table not in ("ticks", "bars"):
            raise ValueError(table)
        return await self.pool.fetchval(f"SELECT count(*) FROM {self.namespace}.{table}")

    async def clear(self) -> None:
        """Empties the replay tables, so a new recording never mixes with an old one."""
        if self.namespace != "demo":
            raise RuntimeError("only demo data may be cleared")
        await self.pool.execute("TRUNCATE demo.ticks, demo.bars")

    async def ping(self) -> None:
        await self.pool.fetchval("SELECT 1")
