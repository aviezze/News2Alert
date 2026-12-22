from datetime import datetime, timedelta

from .market.clock import last_trading_moment, market_status
from .models import Quality, Quote


def is_showable(quote: Quote, now: datetime, max_age: timedelta, replay_age: timedelta) -> bool:
    """Whether a price may be shown, or the screen must say "Data unavailable".

    While the market trades, a price must be at most `max_age` old. Outside trading hours the last close
    is correct information, so it stays. For `max_age` after the open, a delayed feed may still show it.
    """
    if quote.quality is Quality.DEMO:
        return now - quote.received_time <= replay_age
    then = now - max_age
    oldest = last_trading_moment(then)
    if not market_status(then).is_open:
        oldest -= max_age
    return quote.event_time >= oldest
