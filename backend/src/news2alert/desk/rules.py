"""Decides when one of the owner's alerts rings."""

from datetime import datetime

from ..models import Quote
from ..radar.models import Shock, StoryAlert
from ..radar.shocks import RANK
from .models import Desk, Rule

CLEAR = 0.15  # how far from neutral the news must read


def _rupees(value: float) -> str:
    whole, part = f"{value:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"₹{head + ',' if head else ''}{tail}.{part}"


def fires(
    rule: Rule, name: str, quote: Quote | None, tone: float | None, unusual: int | None, demo: bool
) -> str | None:
    """What to say, or None. Only prices from after the alert was set count, so an evening's old price cannot ring it."""
    if rule.fired_at:
        return None
    if rule.kind.startswith("price"):
        if quote is None or (quote.event_time < rule.created_at and not demo):
            return None
        above = rule.kind == "price_above"
        if quote.price >= rule.value if above else quote.price <= rule.value:
            side = "above" if above else "below"
            return f"{name} is at {_rupees(quote.price)}, {side} your {_rupees(rule.value)}."
    elif rule.kind == "unusual":
        if unusual is not None and unusual >= rule.value:
            return f"Unusual activity on {name} is {unusual} out of 100."
    elif tone is not None:
        good = rule.kind == "news_good"
        if tone >= CLEAR if good else tone <= -CLEAR:
            return f"Recent news on {name} now reads {'well' if good else 'badly'}."
    return None


def goes_to_phone(shock: Shock | StoryAlert, desk: Desk) -> bool:
    least = desk.phone.shocks_from
    if least == "OFF" or RANK[shock.severity] < RANK[least]:
        return False
    return not desk.phone.only_watchlist or shock.symbol in desk.watchlist


def in_words(shock: Shock, name: str) -> str:
    way = (
        "is in the news" if abs(shock.move) < 0.5 else f"{'rose' if shock.move > 0 else 'fell'} {abs(shock.move):.1f}%"
    )
    news = [f"In the news: {c.title}" for c in shock.causes[:1]]
    return "\n".join([f"{name} {way} ({shock.severity.lower()})", *shock.reasons[:2], *news])


def ring(rule: Rule, text: str, at: datetime) -> None:
    rule.fired_at, rule.said = at, text
