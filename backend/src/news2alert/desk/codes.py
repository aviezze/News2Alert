"""Short-lived secrets: codes to confirm an email or reset a password, links to a Telegram chat, and limits on tries."""

import hashlib
import hmac
import secrets

LASTS = 900  # seconds
TRIES = 5
MOST_CODES = 3  # for one person within LASTS
IN_WORDS = "Your News2Alert code is {code}. It works for 15 minutes. If you did not ask for it, ignore this message."


class Codes:
    def __init__(self, client, namespace: str):
        self._client, self._ns = client, namespace

    def _of(self, purpose: str, who: str) -> str:
        return f"{self._ns}:code:{purpose}:{who}"

    async def make(self, purpose: str, who: str) -> str | None:
        """None: too many codes were asked for."""
        if not await self.within(f"codes:{purpose}:{who}", MOST_CODES, LASTS):
            return None
        code, key = f"{secrets.randbelow(10**8):08d}", self._of(purpose, who)
        async with self._client.pipeline(transaction=True) as pipe:
            pipe.delete(key)
            pipe.hset(key, mapping={"hash": hashlib.sha256(code.encode()).hexdigest(), "tries": 0})
            pipe.expire(key, LASTS)
            await pipe.execute()
        return code

    async def check(self, purpose: str, who: str, code: str) -> bool:
        """A right code works once. After five wrong ones the code is gone."""
        key = self._of(purpose, who)
        kept = await self._client.hget(key, "hash")
        if kept is None:
            return False
        if await self._client.hincrby(key, "tries", 1) > TRIES:
            await self._client.delete(key)
            return False
        right = hmac.compare_digest(kept.decode(), hashlib.sha256(code.strip().encode()).hexdigest())
        return right and bool(await self._client.delete(key))

    async def make_link(self, account: int) -> str:
        token = secrets.token_urlsafe(24)
        await self._client.set(f"{self._ns}:link:{token}", account, ex=LASTS)
        return token

    async def follow_link(self, token: str) -> int | None:
        found = await self._client.getdel(f"{self._ns}:link:{token[:64]}")
        return int(found) if found else None

    async def within(self, what: str, most: int, seconds: int) -> bool:
        """Counts one more, and says whether it is still allowed."""
        key = f"{self._ns}:count:{what}"
        async with self._client.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, seconds, nx=True)
            return (await pipe.execute())[0] <= most

    async def counted(self, what: str) -> int:
        return int(await self._client.get(f"{self._ns}:count:{what}") or 0)

    async def give_back(self, what: str) -> None:
        """Takes back one count, after it turned out to be harmless."""
        key = f"{self._ns}:count:{what}"
        if await self._client.decr(key) <= 0:
            await self._client.delete(key)

    async def forget(self, what: str) -> None:
        await self._client.delete(f"{self._ns}:count:{what}")
