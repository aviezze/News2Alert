"""Public posts from Bluesky's open search. No account needed."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from itertools import cycle

from ..market.universe import INDICES, instruments, tracked
from .feeds import item_id
from .link import link
from .models import RawItem
from .text import plain, safe_link

SEARCH = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts"
MARKET_WORDS = ("nifty", "sensex", "banknifty", "indian stocks")
KEEP = timedelta(hours=24)


def searches() -> Iterator[str]:
    """Every second search is about the market; the others go through the companies in turn."""
    indices = {i.symbol for i in INDICES}
    names = {i.symbol: i.name for i in instruments()}
    market, companies = cycle(MARKET_WORDS), cycle([names[s] for s in tracked() if s not in indices])
    while True:
        yield next(market)
        yield next(companies)


def _labels(holder: dict) -> set[str]:
    return {label.get("val") for label in holder.get("labels") or []}


def _age(author: dict, now: datetime) -> int | None:
    try:
        return max(0, (now - datetime.fromisoformat(author["createdAt"])).days)
    except (KeyError, TypeError, ValueError):
        return None


def parse_posts(answer: dict, now: datetime) -> list[RawItem]:
    if not isinstance(answer, dict) or not isinstance(answer.get("posts"), list):
        raise ValueError("Bluesky sent an unexpected answer")
    items = []
    for post in answer["posts"]:
        try:
            author, record = post["author"], post["record"]
            at = min(datetime.fromisoformat(record["createdAt"]), now)
            text = plain(record["text"], 400)
            # "!no-unauthenticated" is how people ask not to be shown outside Bluesky.
            if not text or _labels(post) or "!no-unauthenticated" in _labels(author) or now - at > KEEP:
                continue
            links = link(text, social=True)
            if not (links.symbols or links.market):
                continue
            items.append(
                RawItem(
                    id=item_id("bluesky", post["uri"]),
                    source="bluesky",
                    kind="social",
                    title=text,
                    url=safe_link(f"https://bsky.app/profile/{author['handle']}/post/{post['uri'].rsplit('/', 1)[-1]}"),
                    author_days=_age(author, now),
                    author="@" + plain(author["handle"], 80),
                    published_at=at,
                    reach=sum(int(post.get(k) or 0) for k in ("likeCount", "repostCount", "replyCount", "quoteCount")),
                )
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return items
