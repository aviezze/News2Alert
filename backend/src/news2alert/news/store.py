from collections.abc import Collection
from datetime import datetime

from pydantic import TypeAdapter

from ..storage import Storage
from .models import NewsItem, Reading
from .routine import routine

COLUMNS = tuple(NewsItem.model_fields)
KEEP = {"id", "seen_at", "also", "also_at"}  # not changed when an item is saved again
READINGS = TypeAdapter(dict[str, Reading])


class NewsStore:
    changes = 0  # only counted for news in memory

    def __init__(self, storage: Storage):
        self._pool, self._table = storage.pool, f"{storage.namespace}.news"
        self._done = f"{storage.namespace}.done"

    async def save(self, items: list[NewsItem]) -> None:
        changes = ", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNS if c not in KEEP)
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.executemany(
                f"""INSERT INTO {self._table} ({", ".join(COLUMNS)})
                    VALUES ({", ".join(f"${i + 1}" for i in range(len(COLUMNS)))})
                    ON CONFLICT (id) DO UPDATE SET {changes}""",
                [
                    tuple(
                        READINGS.dump_json(i.readings).decode() if c == "readings" else getattr(i, c) for c in COLUMNS
                    )
                    for i in items
                ],
            )

    async def find(
        self,
        symbol: str | None = None,
        market: bool = False,
        kind: str | None = None,
        since: datetime | None = None,
        before: datetime | None = None,
        limit: int = 50,
        routine: bool = False,
    ) -> list[NewsItem]:
        """Newest first. Posts whose text was erased are left out, and so is paperwork unless `routine` asks for it."""
        rows = await self._pool.fetch(
            f"""SELECT * FROM {self._table} WHERE title <> '' AND (market OR symbols <> '{{}}')
                AND ($1::text IS NULL OR symbols @> ARRAY[$1::text]) AND (NOT $2 OR market)
                AND ($3::text IS NULL OR kind = $3)
                AND ($4::timestamptz IS NULL OR published_at >= $4)
                AND ($5::timestamptz IS NULL OR published_at < $5) AND ($7 OR routine = '')
                ORDER BY published_at DESC, id LIMIT $6""",
            symbol,
            market,
            kind,
            since,
            before,
            limit,
            routine,
        )
        return [NewsItem(**row) for row in rows]

    async def filings(self, after: datetime, id: str, limit: int) -> list[NewsItem]:
        """Oldest first, so that a page can begin where the one before it ended."""
        rows = await self._pool.fetch(
            f"""SELECT * FROM {self._table} WHERE kind = 'filing' AND (published_at, id) > ($1, $2)
                ORDER BY published_at, id LIMIT $3""",
            after,
            id,
            limit,
        )
        return [NewsItem(**row) for row in rows]

    async def sort_out(self, filings: list[NewsItem]) -> None:
        """Marks the paperwork among filings that were stored before the filter existed."""
        found = [
            i.model_copy(update={"routine": what}) for i in filings if not i.routine and (what := routine(i.title))
        ]
        if found:
            await self.save(found)

    async def done_at(self, what: str) -> datetime | None:
        return await self._pool.fetchval(f"SELECT at FROM {self._done} WHERE what = $1", what)

    async def mark_done(self, what: str, at: datetime) -> None:
        """The first time counts."""
        await self._pool.execute(f"INSERT INTO {self._done} VALUES ($1, $2) ON CONFLICT DO NOTHING", what, at)

    async def some(self, ids: list[str]) -> list[NewsItem]:
        return [NewsItem(**r) for r in await self._pool.fetch(f"SELECT * FROM {self._table} WHERE id = ANY($1)", ids)]

    async def unread(self, since: datetime, limit: int) -> list[NewsItem]:
        """What Gemini has not read yet, newest first. Posts are not for it, and paperwork is not worth it."""
        rows = await self._pool.fetch(
            f"""SELECT * FROM {self._table} WHERE readings = '{{}}' AND symbols <> '{{}}' AND kind <> 'social'
                AND routine = '' AND published_at >= $1 ORDER BY published_at DESC, id LIMIT $2""",
            since,
            limit,
        )
        return [NewsItem(**row) for row in rows]

    async def by_symbol(self, symbols: list[str], since: datetime) -> dict[str, list[NewsItem]]:
        """Every item of each company but paperwork. Erased posts too: their time and author's wording flags still count."""
        rows = await self._pool.fetch(
            f"""SELECT * FROM {self._table} WHERE published_at >= $1 AND symbols && $2::text[] AND routine = ''
                AND (title <> '' OR kind = 'social') ORDER BY published_at DESC LIMIT 20000""",
            since,
            symbols,
        )
        found: dict[str, list[NewsItem]] = {}
        for row in rows:
            item = NewsItem(**row)
            for symbol in item.symbols:
                found.setdefault(symbol, []).append(item.about(symbol))
        return found

    async def first_seen(self) -> datetime | None:
        return await self._pool.fetchval(f"SELECT min(seen_at) FROM {self._table}")

    async def known(self, ids: list[str]) -> set[str]:
        rows = await self._pool.fetch(f"SELECT id FROM {self._table} WHERE id = ANY($1)", ids)
        return {r["id"] for r in rows}

    async def add_source(self, id: str, label: str, at: datetime) -> NewsItem | None:
        """Notes another source for a story. Returns the changed story, or None when nothing is new."""
        row = await self._pool.fetchrow(
            f"""UPDATE {self._table} SET also = array_append(also, $2), also_at = array_append(also_at, $3)
                WHERE id = $1 AND label <> $2 AND NOT also @> ARRAY[$2::text] RETURNING *""",
            id,
            label,
            at,
        )
        return NewsItem(**row) if row else None

    async def scored_by(self, models: Collection[str], kinds: Collection[str], since: datetime) -> list[NewsItem]:
        rows = await self._pool.fetch(
            f"""SELECT * FROM {self._table} WHERE title <> '' AND model = ANY($1) AND kind = ANY($2)
                AND published_at >= $3 ORDER BY published_at DESC""",
            list(models),
            list(kinds),
            since,
        )
        return [NewsItem(**row) for row in rows]

    async def erase_posts(self, before: datetime) -> int:
        """People delete posts. Keeping only the score means no deleted text lives on here."""
        rows = await self._pool.fetch(
            f"""UPDATE {self._table} SET title = '', url = NULL, author = NULL
                WHERE kind = 'social' AND published_at < $1 AND title <> '' RETURNING id""",
            before,
        )
        return len(rows)

    async def counts(self, since: datetime) -> dict[str, tuple[int, datetime]]:
        """Per source: how many items arrived since then, and the newest."""
        rows = await self._pool.fetch(
            f"""SELECT source, count(*) FILTER (WHERE published_at >= $1) AS items, max(published_at) AS newest
                FROM {self._table} GROUP BY source""",
            since,
        )
        return {r["source"]: (r["items"], r["newest"]) for r in rows}

    async def count(self) -> int:
        return await self._pool.fetchval(f"SELECT count(*) FROM {self._table}")

    async def clear(self) -> None:
        if not self._table.startswith("demo."):
            raise RuntimeError("only demo news may be cleared")
        await self._pool.execute(f"TRUNCATE {self._table}")
