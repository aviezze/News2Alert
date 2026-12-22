from collections.abc import Callable

from ..storage import Storage
from .models import Desk


class DeskStore:
    def __init__(self, storage: Storage):
        self._pool, self._table = storage.pool, f"{storage.namespace}.desk"

    async def get(self, owner: int = 1) -> Desk:
        raw = await self._pool.fetchval(f"SELECT value FROM {self._table} WHERE id = $1", owner)
        return Desk.model_validate_json(raw) if raw else Desk()

    async def change(self, edit: Callable[[Desk], None], owner: int = 1) -> Desk:
        """Reads, edits and saves in one step, so the page and the alert service cannot undo each other."""
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(f"INSERT INTO {self._table} VALUES ($1, '{{}}') ON CONFLICT DO NOTHING", owner)
            desk = Desk.model_validate_json(
                await conn.fetchval(f"SELECT value FROM {self._table} WHERE id = $1 FOR UPDATE", owner)
            )
            edit(desk)
            await conn.execute(f"UPDATE {self._table} SET value = $1 WHERE id = $2", desk.model_dump_json(), owner)
        return desk

    async def all(self) -> dict[int, Desk]:
        rows = await self._pool.fetch(f"SELECT id, value FROM {self._table}")
        return {r["id"]: Desk.model_validate_json(r["value"]) for r in rows}
