"""The small copy for a free host: everything in one process. Prices and signals run only when OWNER_EMAIL names their owner.

deploy/start-small.sh runs it as `python -m news2alert.cloud`.
"""

import asyncio
import logging
import os

import structlog
import uvicorn
from pydantic import SecretStr

from . import storage
from .api import WS_MAX_SIZE, create_app
from .config import Settings
from .desk.bot import run_bot_forever
from .news.worker import run_news_forever
from .radar.worker import run_radar_forever

log = structlog.get_logger()


def build_server(settings: Settings, port: int = 8000) -> uvicorn.Server:
    # ws_max_size caps incoming frames: a page only ever sends a tiny "still here", and the free host has little memory.
    return uvicorn.Server(
        uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning", ws_max_size=WS_MAX_SIZE)
    )


async def run(settings: Settings, port: int = 8000) -> None:
    """Ends when any part ends, so that the host starts it again."""
    storage.SMALL = True
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its lines hold the bot's token
    server = build_server(settings, port)
    parts = [server.serve(), run_news_forever(settings), run_radar_forever(settings), run_bot_forever(settings)]
    if settings.prices:
        from .signals.worker import run_signals_forever
        from .worker import run_forever

        parts += [run_forever(settings), run_signals_forever(settings)]
    done, _ = await asyncio.wait([asyncio.ensure_future(p) for p in parts], return_when=asyncio.FIRST_COMPLETED)
    for part in done:
        part.result()


def usable(address: str) -> str:
    """Supabase shows several addresses for one database. Only its session pooler works from a free host."""
    if not address.strip():
        raise SystemExit("DATABASE_URL is empty. Paste the Session pooler address from Supabase, under Connect.")
    if "[YOUR-" in address:
        raise SystemExit("DATABASE_URL still holds [YOUR-...]. Put the database password there, without the brackets.")
    if ".supabase.co:" in address:
        raise SystemExit("DATABASE_URL is Supabase's direct address. Use the one under Connect, Session pooler.")
    return address.strip().replace(".pooler.supabase.com:6543", ".pooler.supabase.com:5432")


def main() -> None:
    # Without an owner nobody may see prices, so then they are not even fetched.
    owned = bool(os.environ.get("OWNER_EMAIL", "").strip())
    fixed = dict(
        hosted=True, prices=owned, sign_in=True, behind_proxy=True, download_models=False, allowed_origins=[],
        yahoo_push=False, yahoo_requests_per_hour=1000,  # the host's address is shared, and Yahoo counts by address
        mail_password=SecretStr(""),  # free hosts block mail ports, so a code would never arrive. MAIL_KEY works
    )  # fmt: skip
    address = usable(os.environ.get("DATABASE_URL", ""))
    if not os.environ.get("SITE_ADDRESS", "").startswith("https://"):
        raise SystemExit("SITE_ADDRESS must be the https address of this site.")
    asyncio.run(run(Settings(database_url=SecretStr(address), **fixed)))


if __name__ == "__main__":
    main()
