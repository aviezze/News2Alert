import asyncio
import zlib
from datetime import date, datetime

from ..market.clock import IST
from ..storage import Storage
from .engine import Scored
from .models import SignalBoard, Study


class SignalStore:
    """Every share's score is kept once a day, so its signals can be judged later."""

    def __init__(self, storage: Storage):
        self._storage, self._pool, self._ns = storage, storage.pool, storage.namespace

    async def save(self, day: date, items: list[Scored]) -> None:
        await self._pool.executemany(
            f"""INSERT INTO {self._ns}.signals VALUES ($1, $2, $3, $4, $5) ON CONFLICT (symbol, day)
                DO UPDATE SET score = EXCLUDED.score, price = EXCLUDED.price, unusual = EXCLUDED.unusual""",
            [(s.symbol, day, s.score, s.price, s.unusual) for s in items],
        )

    async def scores(self, symbol: str) -> dict[date, tuple[float, int]]:
        rows = await self._pool.fetch(f"SELECT day, score, unusual FROM {self._ns}.signals WHERE symbol = $1", symbol)
        return {r["day"]: (r["score"], r["unusual"]) for r in rows}

    async def daily(self, symbol: str) -> list[tuple]:
        return [(ts.astimezone(IST).date(), *prices) for ts, *prices in await self._storage.daily(symbol)]

    async def keep(self, day: date, lessons: str) -> None:
        packed = await asyncio.to_thread(zlib.compress, lessons.encode())
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(f"DELETE FROM {self._ns}.lessons")
            await conn.execute(f"INSERT INTO {self._ns}.lessons VALUES ($1, $2)", day, packed)

    async def kept(self) -> tuple[date, str] | None:
        """The newest lessons, with the day they are from."""
        row = await self._pool.fetchrow(f"SELECT day, value FROM {self._ns}.lessons ORDER BY day DESC LIMIT 1")
        return (row["day"], (await asyncio.to_thread(zlib.decompress, row["value"])).decode()) if row else None

    async def put_board(self, client, board: SignalBoard, ttl: int) -> None:
        await client.set(f"{self._ns}:signals", board.model_dump_json(), ex=ttl)

    async def board(self, client) -> SignalBoard | None:
        raw = await client.get(f"{self._ns}:signals")
        return SignalBoard.model_validate_json(raw) if raw else None

    async def put_study(self, client, study: Study) -> None:
        await client.hset(f"{self._ns}:studies", study.symbol, study.model_dump_json())

    async def study(self, client, symbol: str) -> Study | None:
        raw = await client.hget(f"{self._ns}:studies", symbol)
        return Study.model_validate_json(raw) if raw else None


def midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), IST)
