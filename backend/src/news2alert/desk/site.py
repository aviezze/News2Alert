"""The address other people use for this site."""

import time

import httpx

ASK_AGAIN = 30
LOCAL = ("localhost", "127.0.0.1", "[::1]")


class Site:
    """A server has a fixed address. On a laptop, Cloudflare's free tunnel gives a new one at every start."""

    def __init__(self, address: str, tunnel_status: str):
        self._fixed = None if any(f"//{h}" in address for h in LOCAL) else address
        self._ask, self._found, self._asked = tunnel_status, None, -ASK_AGAIN

    async def address(self) -> str | None:
        if self._fixed or not self._ask:
            return self._fixed
        if time.monotonic() - self._asked >= ASK_AGAIN:
            self._asked = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=3) as client:
                    host = (await client.get(self._ask)).json().get("hostname")
                self._found = f"https://{host.removeprefix('https://')}" if host else None
            except (httpx.HTTPError, ValueError):
                self._found = None
        return self._found
