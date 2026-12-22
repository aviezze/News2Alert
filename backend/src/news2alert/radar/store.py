from datetime import datetime

from pydantic import TypeAdapter

from ..storage import Storage
from .models import Cause, Shock

CAUSES = TypeAdapter(tuple[Cause, ...])
COLUMNS = tuple(Shock.model_fields)


class RadarStore:
    def __init__(self, storage: Storage):
        self._pool, self._table = storage.pool, f"{storage.namespace}.shocks"

    async def save(self, shocks: list[Shock]) -> None:
        keep = {"id", "started_at"}
        changes = ", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNS if c not in keep)
        await self._pool.executemany(
            f"""INSERT INTO {self._table} ({", ".join(COLUMNS)})
                VALUES ({", ".join(f"${i + 1}" for i in range(len(COLUMNS)))}) ON CONFLICT (id) DO UPDATE SET {changes}""",
            [
                tuple(CAUSES.dump_json(s.causes).decode() if c == "causes" else getattr(s, c) for c in COLUMNS)
                for s in shocks
            ],
        )

    async def recent(self, since: datetime | None = None, symbol: str | None = None, limit: int = 100) -> list[Shock]:
        rows = await self._pool.fetch(
            f"""SELECT * FROM {self._table} WHERE ($1::timestamptz IS NULL OR started_at >= $1)
                AND ($2::text IS NULL OR symbol = $2) ORDER BY started_at DESC, id LIMIT $3""",
            since,
            symbol,
            limit,
        )
        return [Shock(**{**row, "causes": CAUSES.validate_json(row["causes"])}) for row in rows]

    async def clear(self) -> None:
        if not self._table.startswith("demo."):
            raise RuntimeError("only demo alerts may be cleared")
        await self._pool.execute(f"TRUNCATE {self._table}")
