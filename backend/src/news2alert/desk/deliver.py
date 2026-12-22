"""Who hears about an alert on Telegram, and in which words."""

from urllib.parse import quote

from ..radar.models import Shock, StoryAlert
from .accounts import OWNER
from .models import Desk
from .rules import goes_to_phone

LEVEL = {"LOW": "Low", "MEDIUM": "Medium", "HIGH": "High", "CRITICAL": "Critical"}
READS = {1: "reads good for the share", -1: "reads bad for the share", 0: "could go either way"}
SMALL_PRINT = "Not investment advice."


def for_whom(alert: Shock | StoryAlert, desks: dict[int, Desk]) -> list[int]:
    """Price moves go to the owner alone: other people may not be sent prices."""
    return [
        account
        for account, desk in desks.items()
        if (account == OWNER or isinstance(alert, StoryAlert)) and goes_to_phone(alert, desk)
    ]


def page(site: str | None, symbol: str) -> list[str]:
    return [f"{site}/stock/{quote(symbol, safe='')}"] if site else []


def story_text(s: StoryAlert, name: str, site: str | None = None) -> str:
    source = f"{s.label}: {s.url}" if s.url else s.label
    return "\n".join(
        [
            f"{name}: {s.reasons[0]}" if s.reasons else name,
            f"“{s.title}”",
            source,
            f"{LEVEL[s.severity]} importance, {READS[s.direction]}. {SMALL_PRINT}",
            *page(site, s.symbol),
        ]
    )
