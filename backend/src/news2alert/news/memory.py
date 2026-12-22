"""News kept in memory as well, for the small copy. One process writes and reads it all, so nothing can be out of date."""

import asyncio
from collections import Counter
from datetime import UTC, datetime, timedelta

from .. import storage as options
from ..storage import Storage
from .models import NewsItem
from .store import NewsStore

DAYS = timedelta(days=9)  # alerts compare with the past week


def news_store(storage: Storage) -> NewsStore:
    return NewsInMemory(storage) if options.SMALL else NewsStore(storage)


class _Shelf:
    """What the stores of one process share."""

    def __init__(self):
        self.items: dict[str, NewsItem] = {}
        self.since: datetime | None = None
        self.changes = 0
        self.lock = asyncio.Lock()


class NewsInMemory(NewsStore):
    _shelves: dict[str, _Shelf] = {}

    def __init__(self, storage: Storage):
        super().__init__(storage)
        self._shelf = self._shelves.setdefault(self._table, _Shelf())

    @property
    def changes(self) -> int:
        return self._shelf.changes

    def _put(self, items: list[NewsItem]) -> None:
        shelf = self._shelf
        shelf.items |= {i.id: i for i in items if i.published_at >= shelf.since}
        shelf.changes += 1

    async def _ready(self) -> list[NewsItem]:
        shelf, horizon = self._shelf, datetime.now(UTC) - DAYS
        async with shelf.lock:
            if shelf.since is None:
                rows = await self._pool.fetch(f"SELECT * FROM {self._table} WHERE published_at >= $1", horizon)
                shelf.since = horizon
                self._put([NewsItem(**row) for row in rows])
            elif horizon - shelf.since > timedelta(hours=6):
                shelf.since = horizon
                shelf.items = {k: i for k, i in shelf.items.items() if i.published_at >= horizon}
        return list(shelf.items.values())

    async def save(self, items: list[NewsItem]) -> None:
        await self._ready()
        await super().save(items)
        kept = self._shelf.items
        self._put(
            [
                i.model_copy(update={"seen_at": o.seen_at, "also": o.also, "also_at": o.also_at})
                if (o := kept.get(i.id))
                else i
                for i in items
            ]
        )

    async def find(
        self, symbol=None, market=False, kind=None, since=None, before=None, limit=50, routine=False
    ) -> list[NewsItem]:
        found = [
            i
            for i in await self._ready()
            if i.title
            and (i.market or i.symbols)
            and (symbol is None or symbol in i.symbols)
            and (i.market or not market)
            and (kind is None or i.kind == kind)
            and (since is None or i.published_at >= since)
            and (before is None or i.published_at < before)
            and (routine or not i.routine)
        ]
        if len(found) < limit and (since is None or since < self._shelf.since):
            return await super().find(symbol, market, kind, since, before, limit, routine)
        found.sort(key=lambda i: i.id)
        return sorted(found, key=lambda i: i.published_at, reverse=True)[:limit]

    async def some(self, ids: list[str]) -> list[NewsItem]:
        held = {i.id: i for i in await self._ready()}
        return [held[i] for i in ids if i in held]

    async def unread(self, since: datetime, limit: int) -> list[NewsItem]:
        found = [
            i
            for i in await self._ready()
            if not i.readings and i.symbols and i.kind != "social" and not i.routine and i.published_at >= since
        ]
        return sorted(found, key=lambda i: i.published_at, reverse=True)[:limit]

    async def by_symbol(self, symbols: list[str], since: datetime) -> dict[str, list[NewsItem]]:
        held = await self._ready()
        if since < self._shelf.since:
            return await super().by_symbol(symbols, since)
        wanted, found = set(symbols), {}
        items = [
            i
            for i in held
            if i.published_at >= since and not i.routine and (i.title or i.kind == "social") and wanted & set(i.symbols)
        ]
        for item in sorted(items, key=lambda i: i.published_at, reverse=True):
            for symbol in item.symbols:
                found.setdefault(symbol, []).append(item.about(symbol))
        return found

    async def add_source(self, id: str, label: str, at: datetime) -> NewsItem | None:
        await self._ready()
        if changed := await super().add_source(id, label, at):
            self._put([changed])
        return changed

    async def erase_posts(self, before: datetime) -> int:
        erased = await super().erase_posts(before)
        gone = [i for i in await self._ready() if i.kind == "social" and i.title and i.published_at < before]
        if gone:
            self._put([i.model_copy(update={"title": "", "url": None, "author": None}) for i in gone])
        return erased

    async def counts(self, since: datetime) -> dict[str, tuple[int, datetime]]:
        items, newest = Counter(), {}
        for i in await self._ready():
            items[i.source] += i.published_at >= since
            newest[i.source] = max(i.published_at, newest.get(i.source, i.published_at))
        return {source: (items[source], at) for source, at in newest.items()}


__all__ = ["NewsInMemory", "news_store"]
