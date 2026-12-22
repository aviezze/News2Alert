"""Which Telegram chat belongs to which account."""

from ..storage import Storage
from .models import Chat


class Chats:
    def __init__(self, storage: Storage):
        self._pool, self._table = storage.pool, f"{storage.namespace}.chats"

    async def connect(self, account: int, chat: int, name: str) -> None:
        """A chat serves one account, and an account has one chat."""
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(f"DELETE FROM {self._table} WHERE chat = $1 OR account = $2", chat, account)
            await conn.execute(
                f"INSERT INTO {self._table} (account, chat, name) VALUES ($1, $2, $3)", account, chat, name[:60]
            )

    async def of(self, account: int) -> Chat | None:
        row = await self._pool.fetchrow(f"SELECT chat, name, paused FROM {self._table} WHERE account = $1", account)
        return Chat(**row) if row else None

    async def account_of(self, chat: int) -> int | None:
        return await self._pool.fetchval(f"SELECT account FROM {self._table} WHERE chat = $1", chat)

    async def listening(self) -> list[int]:
        """Accounts that can be reached and have not paused."""
        rows = await self._pool.fetch(f"SELECT account FROM {self._table} WHERE NOT paused ORDER BY account")
        return [r["account"] for r in rows]

    async def pause(self, account: int, paused: bool) -> None:
        await self._pool.execute(f"UPDATE {self._table} SET paused = $2 WHERE account = $1", account, paused)

    async def disconnect(self, account: int) -> None:
        await self._pool.execute(f"DELETE FROM {self._table} WHERE account = $1", account)
