"""What foreign investors bought and sold, from the page NSDL publishes once a day."""

import re
from datetime import date, datetime

from pydantic import BaseModel

from .text import plain

PAGE = "https://fpi.nsdl.co.in/web/Reports/Latest.aspx"
EVERY = 3 * 3600.0


class Flow(BaseModel):
    day: date
    bought: float  # crore rupees, shares only, new issues included
    sold: float
    net: float


def _number(text: str) -> float:
    value = float(text.strip("()").replace(",", ""))
    return -value if text.startswith("(") else value


def parse_flow(html: str) -> Flow:
    """Raises ValueError when the page does not look as expected, so a changed layout never gives a wrong number."""
    text = " ".join(plain(re.sub(r"</t[dh]>|<br/?>", " ", html), limit=100_000).split())
    start = re.search(r"Daily Trends in FPI Investments on (\d{1,2}-[A-Za-z]{3}-\d{4})", text)
    if not start:
        raise ValueError("the page has no daily table")
    number = r"(\(?[\d,]+\.\d\d\)?)"
    row = re.search(
        rf"{start[1]} Equity Stock Exchange .{{0,200}}?Sub-total {number} {number} {number}", text[start.end() :]
    )
    if not row:
        raise ValueError("the table has no line for shares")
    bought, sold, net = map(_number, row.groups())
    if abs(bought - sold - net) > 0.05:
        raise ValueError("the figures for shares do not add up")
    return Flow(day=datetime.strptime(start[1], "%d-%b-%Y").date(), bought=bought, sold=sold, net=net)  # noqa: DTZ007
