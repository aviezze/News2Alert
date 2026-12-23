"""Accounts: an email with a password, or Google. The first account belongs to the owner of this site."""

import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timedelta
from typing import NamedTuple
from urllib.parse import urlencode

import httpx

from ..storage import Storage

SESSION = timedelta(days=30)
FORGET = timedelta(days=30)  # an address that nobody has shown to be theirs
OWNER = 1  # the first account, and the only person when sign-in is off
COST = dict(n=2**14, r=8, dklen=32)
ROUNDS = 5
GOOGLE_ASK = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"


class Person(NamedTuple):
    id: int
    email: str
    confirmed: bool  # the address was shown to be theirs


def hashed(password: str) -> str:
    salt = os.urandom(16)
    return f"{ROUNDS}${salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, p=ROUNDS, **COST).hex()}"


NOBODY = hashed(secrets.token_hex())  # compared for unknown emails, so they take as long as known ones


def matches(password: str, kept: str) -> bool:
    *rounds, salt, wanted = kept.split("$")  # the first version had no number of rounds
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), p=int(rounds[0]) if rounds else 1, **COST)
    return hmac.compare_digest(got.hex(), wanted)


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, storage: Storage):
        self._pool, self._ns = storage.pool, storage.namespace
        self._busy = asyncio.Semaphore(4)  # hashing is slow on purpose; a crowd at the door must wait its turn

    async def _slowly(self, work, *args):
        async with self._busy:
            return await asyncio.to_thread(work, *args)

    async def create_owner(self, email: str, password: str | None) -> int | None:
        """None: there is an owner already."""
        kept = await self._slowly(hashed, password) if password else None
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(f"LOCK TABLE {self._ns}.accounts IN SHARE ROW EXCLUSIVE MODE")
            if await conn.fetchval(f"SELECT EXISTS (SELECT 1 FROM {self._ns}.accounts)"):
                return None
            await conn.execute(
                f"INSERT INTO {self._ns}.accounts (id, email, password, proven) VALUES ($1, $2, $3, true)",
                OWNER,
                email,
                kept,
            )
            await conn.execute(f"SELECT setval(pg_get_serial_sequence('{self._ns}.accounts', 'id'), $1)", OWNER)
        return OWNER

    async def create(self, email: str, password: str, proven: bool = False) -> int | None:
        """None: that email belongs to someone. While nobody has shown that it is theirs, the newest one to type it
        may try, and whoever typed it before is out."""
        kept = await self._slowly(hashed, password)
        await self.forget_unproven()
        async with self._pool.acquire() as conn, conn.transaction():
            made = await conn.fetchval(
                f"""INSERT INTO {self._ns}.accounts AS a (email, password, proven) VALUES ($1, $2, $3)
                    ON CONFLICT (email) DO UPDATE SET password = EXCLUDED.password, proven = EXCLUDED.proven
                    WHERE NOT a.proven RETURNING id""",
                email,
                kept,
                proven,
            )
            await conn.execute(f"DELETE FROM {self._ns}.sessions WHERE account = $1", made)
        return made

    async def forget_unproven(self) -> None:
        """Addresses that nobody has shown to be theirs, with all that was kept for them. The privacy page promises it."""
        async with self._pool.acquire() as conn, conn.transaction():
            rows = await conn.fetch(
                f"""DELETE FROM {self._ns}.accounts WHERE NOT proven AND created_at < now() - $1::interval
                    RETURNING id""",
                FORGET,
            )
            gone = [r["id"] for r in rows]
            await conn.execute(f"DELETE FROM {self._ns}.desk WHERE id = ANY($1)", gone)
            await conn.execute(f"DELETE FROM {self._ns}.chats WHERE account = ANY($1)", gone)

    async def keep_owner_free(self) -> None:
        """For a copy without an owner: nobody ever gets the owner's number."""
        table = f"{self._ns}.accounts"
        await self._pool.execute(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), greatest((SELECT max(id) FROM {table}), $1::int))",
            OWNER,
        )

    async def make_owner(self, email: str) -> bool:
        """Gives a proven account the owner's number, with everything it has. False: no such account, or another owner."""
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(f"LOCK TABLE {self._ns}.accounts IN SHARE ROW EXCLUSIVE MODE")
            old = await conn.fetchval(f"SELECT id FROM {self._ns}.accounts WHERE email = $1 AND proven", email)
            if (
                old is None
                or old == OWNER
                or await conn.fetchval(f"SELECT 1 FROM {self._ns}.accounts WHERE id = $1", OWNER)
            ):
                return old == OWNER
            await conn.execute(f"UPDATE {self._ns}.accounts SET email = email || ' ' WHERE id = $1", old)
            await conn.execute(
                f"""INSERT INTO {self._ns}.accounts (id, email, password, created_at, proven)
                    SELECT $1, $3, password, created_at, true FROM {self._ns}.accounts WHERE id = $2""",
                OWNER, old, email,
            )  # fmt: skip
            await conn.execute(f"UPDATE {self._ns}.sessions SET account = $1 WHERE account = $2", OWNER, old)
            for table, column in (("chats", "account"), ("desk", "id")):
                await conn.execute(f"DELETE FROM {self._ns}.{table} WHERE {column} = $1", OWNER)
                await conn.execute(f"UPDATE {self._ns}.{table} SET {column} = $1 WHERE {column} = $2", OWNER, old)
            await conn.execute(f"DELETE FROM {self._ns}.accounts WHERE id = $1", old)
        return True

    async def count(self) -> int:
        return await self._pool.fetchval(f"SELECT count(*) FROM {self._ns}.accounts WHERE proven")

    async def by_email(self, email: str) -> int | None:
        return await self._pool.fetchval(f"SELECT id FROM {self._ns}.accounts WHERE email = $1", email)

    async def email_of(self, account: int) -> str | None:
        return await self._pool.fetchval(f"SELECT email FROM {self._ns}.accounts WHERE id = $1", account)

    async def check(self, email: str, password: str) -> int | None:
        row = await self._matching(email, password)
        return row["id"] if row else None

    async def sign_in(self, email: str, password: str, now: datetime) -> tuple[int, str] | None:
        """Opens a session only if the password that was right is still the password. A change waits for this, or this
        waits for the change."""
        row = await self._matching(email, password)
        if row is None:
            return None
        token = secrets.token_urlsafe(32)
        opened = await self._pool.fetchval(
            f"""INSERT INTO {self._ns}.sessions (token, account, until)
                SELECT $1, id, $2 FROM {self._ns}.accounts WHERE id = $3 AND password = $4 FOR SHARE RETURNING account""",
            _key(token),
            now + SESSION,
            row["id"],
            row["password"],
        )
        return (opened, token) if opened else None

    async def _matching(self, email: str, password: str):
        row = await self._pool.fetchrow(f"SELECT id, password FROM {self._ns}.accounts WHERE email = $1", email)
        kept = row["password"] if row else None
        right = await self._slowly(matches, password, kept or NOBODY)
        return row if kept and right else None

    async def has_password(self, account: int) -> bool:
        return bool(await self._pool.fetchval(f"SELECT password FROM {self._ns}.accounts WHERE id = $1", account))

    async def is_proven(self, account: int) -> bool:
        return bool(await self._pool.fetchval(f"SELECT proven FROM {self._ns}.accounts WHERE id = $1", account))

    async def _still_in(self, conn, account: int, token: str) -> bool:
        """Whether this session is open, with the account held until the end of the transaction."""
        await conn.execute(f"SELECT 1 FROM {self._ns}.accounts WHERE id = $1 FOR UPDATE", account)
        return await conn.fetchval(
            f"SELECT EXISTS (SELECT 1 FROM {self._ns}.sessions WHERE token = $1 AND account = $2)", _key(token), account
        )

    async def prove(self, account: int, session: str | None = None) -> bool:
        """The address turned out to be theirs. False: that was known, or the `session` that says so has ended. Until now
        somebody else may have used the account, so the Telegram chat connected to it goes."""
        async with self._pool.acquire() as conn, conn.transaction():
            if session is not None and not await self._still_in(conn, account, session):
                return False
            proven = await conn.fetchval(
                f"UPDATE {self._ns}.accounts SET proven = true WHERE id = $1 AND NOT proven RETURNING true", account
            )
            if proven:
                await conn.execute(f"DELETE FROM {self._ns}.chats WHERE account = $1", account)
        return bool(proven)

    async def set_password(self, account: int, password: str, keep: str | None = None) -> bool:
        """Signs the account out everywhere, except in the session `keep`. False: that session has ended meanwhile."""
        kept = await self._slowly(hashed, password)
        async with self._pool.acquire() as conn, conn.transaction():
            if keep is not None and not await self._still_in(conn, account, keep):
                return False
            await conn.execute(f"UPDATE {self._ns}.accounts SET password = $2 WHERE id = $1", account, kept)
            await conn.execute(
                f"DELETE FROM {self._ns}.sessions WHERE account = $1 AND token <> $2", account, _key(keep or "")
            )
        return True

    async def delete(self, account: int) -> None:
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(f"DELETE FROM {self._ns}.desk WHERE id = $1", account)
            await conn.execute(f"DELETE FROM {self._ns}.chats WHERE account = $1", account)
            await conn.execute(f"DELETE FROM {self._ns}.accounts WHERE id = $1", account)  # its sessions go with it

    async def from_google(self, email: str) -> int:
        """Google has checked that the email is theirs. A password from someone who never showed that is removed."""
        async with self._pool.acquire() as conn, conn.transaction():
            account, proven = await conn.fetchrow(  # holds the account until the end of the transaction
                f"""INSERT INTO {self._ns}.accounts AS a (email) VALUES ($1)
                    ON CONFLICT (email) DO UPDATE SET email = a.email RETURNING id, proven""",
                email,
            )
            if not proven:
                await conn.execute(
                    f"UPDATE {self._ns}.accounts SET proven = true, password = NULL WHERE id = $1", account
                )
                await conn.execute(f"DELETE FROM {self._ns}.sessions WHERE account = $1", account)
                await conn.execute(f"DELETE FROM {self._ns}.chats WHERE account = $1", account)
        return account

    async def open_session(self, account: int, now: datetime) -> str:
        """Only a hash of the token is kept."""
        token = secrets.token_urlsafe(32)
        await self._pool.execute(f"DELETE FROM {self._ns}.sessions WHERE until < $1", now)
        await self._pool.execute(
            f"INSERT INTO {self._ns}.sessions VALUES ($1, $2, $3)", _key(token), account, now + SESSION
        )
        return token

    async def who(self, token: str | None, now: datetime) -> Person | None:
        if not token:
            return None
        row = await self._pool.fetchrow(
            f"""SELECT a.id, a.email, a.proven FROM {self._ns}.sessions s
                JOIN {self._ns}.accounts a ON a.id = s.account WHERE s.token = $1 AND s.until > $2""",
            _key(token),
            now,
        )
        return Person(*row) if row else None

    async def close_session(self, token: str) -> None:
        await self._pool.execute(f"DELETE FROM {self._ns}.sessions WHERE token = $1", _key(token))


def google_address(client: str, back: str, state: str) -> str:
    asked = {
        "client_id": client, "redirect_uri": back, "response_type": "code", "scope": "openid email", "state": state,
        "prompt": "select_account",
    }  # fmt: skip
    return f"{GOOGLE_ASK}?{urlencode(asked)}"


async def google_email(code: str, client: str, secret: str, back: str) -> str | None:
    """The email Google vouches for. The answer comes straight from Google, so its signature need not be checked."""
    form = {"code": code, "client_id": client, "client_secret": secret, "redirect_uri": back,
            "grant_type": "authorization_code"}  # fmt: skip
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            answer = await http.post(GOOGLE_TOKEN, data=form)
        body = answer.json()["id_token"].split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return None
    if claims.get("aud") != client or claims.get("email_verified") is not True:
        return None
    return str(claims["email"]).lower()
