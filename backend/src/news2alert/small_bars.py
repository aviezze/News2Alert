"""Prices for the small copy, in a file beside it. A free database would run out of its monthly traffic in days.

The file is lost when the host restarts. The database keeps one packed copy of the past days, so that Yahoo is asked for
them once a day and not at every start. Accounts are never kept here.
"""

import json
import sqlite3
import tempfile
import threading
import zlib
from datetime import UTC, datetime
from pathlib import Path

from .models import Bar

KEEP_MINUTES = 5 * 86_400  # seconds of minute bars
INSERT = "INSERT OR REPLACE INTO bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"


class SmallBars:
    _shared: dict[str, "SmallBars"] = {}

    def __init__(self, path: str):
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        self._db.executescript(
            """PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF; PRAGMA cache_size = -4000;
            CREATE TABLE IF NOT EXISTS bars (symbol TEXT, interval TEXT, ts INTEGER, open REAL, high REAL, low REAL,
              close REAL, volume INTEGER, source TEXT, quality TEXT, PRIMARY KEY (symbol, interval, ts)) WITHOUT ROWID;"""
        )

    @classmethod
    def shared(cls, name: str) -> "SmallBars":
        """One for the whole process."""
        if name not in cls._shared:
            cls._shared[name] = cls(str(Path(tempfile.mkdtemp(prefix="prices-")) / f"{name}.db"))
        return cls._shared[name]

    def write(self, bars: list[Bar]) -> None:
        if not bars:
            return
        rows = [
            (b.symbol, b.interval, int(b.ts.timestamp()), b.open, b.high, b.low, b.close, b.volume, b.source, b.quality)
            for b in bars
        ]
        with self._lock:
            self._db.execute("BEGIN")
            self._db.executemany(INSERT, rows)
            newest = max((r[2] for r in rows if r[1] == "1m"), default=None)
            if newest is not None:
                for symbol in {r[0] for r in rows}:
                    self._db.execute(
                        "DELETE FROM bars WHERE symbol = ? AND interval = '1m' AND ts < ?",
                        (symbol, newest - KEEP_MINUTES),
                    )
            self._db.execute("COMMIT")

    def between(
        self, symbol: str, interval: str, start: datetime | None, end: datetime | None, last: bool
    ) -> list[tuple]:
        """Oldest first. `last`: whether a bar that starts at `end` counts too."""
        low = -(2**62) if start is None else start.timestamp()
        high = 2**62 if end is None else end.timestamp()
        with self._lock:
            rows = self._db.execute(
                f"""SELECT * FROM bars WHERE symbol = ? AND interval = ? AND ts >= ? AND ts {"<=" if last else "<"} ?
                    ORDER BY ts""",
                (symbol, interval, low, high),
            ).fetchall()
        return [(r[0], r[1], datetime.fromtimestamp(r[2], UTC), *r[3:]) for r in rows]

    def closes(self, symbols: list[str], start: datetime, end: datetime) -> dict[str, list[tuple[int, float]]]:
        """Minutes from `start` to `end` as (ms, close)."""
        found = {}
        for symbol in symbols:
            with self._lock:
                rows = self._db.execute(
                    """SELECT ts * 1000, close FROM bars WHERE symbol = ? AND interval = '1m' AND ts >= ? AND ts <= ?
                       ORDER BY ts""",
                    (symbol, start.timestamp(), end.timestamp()),
                ).fetchall()
            if rows:
                found[symbol] = rows
        return found

    def packed(self, since: datetime) -> bytes:
        """All bars since then that are longer than a minute."""
        with self._lock:
            rows = self._db.execute(
                """SELECT symbol, interval, ts, round(open, 4), round(high, 4), round(low, 4), round(close, 4), volume,
                   source, quality FROM bars WHERE interval != '1m' AND ts >= ?""",
                (since.timestamp(),),
            ).fetchall()
        return zlib.compress(json.dumps(rows).encode())

    def unpack(self, packed: bytes) -> None:
        rows = json.loads(zlib.decompress(packed))
        with self._lock:
            self._db.execute("BEGIN")
            self._db.executemany(INSERT, rows)
            self._db.execute("COMMIT")

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT count(*) FROM bars").fetchone()[0]


__all__ = ["SmallBars"]
