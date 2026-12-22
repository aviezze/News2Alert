"""Finds which tracked companies a piece of text is about."""

import csv
import re
import unicodedata
from functools import lru_cache
from importlib.resources import files
from typing import NamedTuple

from ..market.universe import tracked


class Links(NamedTuple):
    symbols: tuple[str, ...]  # in the order they are mentioned
    market: bool


class Alias(NamedTuple):
    symbol: str | None  # None: a different company or an everyday phrase, matched so that it is not mistaken
    exact: str | None  # set when capital letters matter
    everyday: bool  # also an ordinary word or name


WORD = re.compile(r"[$#]?[A-Za-z0-9]+(?:&[A-Za-z0-9]+)*")
JOINERS = {"and", "&"}
SUFFIXES = {"limited", "ltd", "company", "co", "india"}
MARKET = re.compile(
    r"\b(?:sensex|nifty|dalal street|d-street|stock markets?|equity markets?|markets? (?:open|clos|end|wrap|today|live)\w*"
    r"|rbi|reserve bank of india|repo rate|monetary policy|sebi|fiis?|fpis?|diis?|rupee|gst council|union budget|india vix"
    r"|cpi inflation|wpi inflation|india(?:'s)? gdp)\b",
    re.IGNORECASE,
)
SURELY_MARKET = re.compile(
    r"bank ?nifty|nifty ?(?:50|it|bank|auto|pharma|metal|midcap|smallcap|fut)|sensex|#nifty", re.I
)
TRADING = re.compile(
    r"\b(?:stocks?|shares?|nse|bse|sensex|crores?|cr|target|buy|sell|bought|sold|results?|profit|revenue|margins?|q[1-4]"
    r"|support|resistance|breakout|bullish|bearish|rally|dividend|ipo|holdings?|portfolio|invest\w*|trad(?:e|er|ers|ing)"
    r"|intraday|options?|futures?|calls?|puts?|expiry|multibagger|circuit|fiis?|market|index|points?|rs|inr)\b|₹",
    re.IGNORECASE,
)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.replace("’", "'")).encode("ascii", "ignore").decode()
    return re.sub(r"'s?\b|\.(?=\s|$)", "", text)


def _words(text: str) -> list[str]:
    return [w for w in WORD.findall(_plain(text)) if w.lower() not in JOINERS]


@lru_cache(maxsize=1)
def _aliases() -> tuple[dict[tuple[str, ...], list[Alias]], int]:
    table: dict[tuple[str, ...], list[Alias]] = {}
    known = set(tracked())
    text = files("news2alert.news").joinpath("aliases.csv").read_text("utf-8")
    for row in csv.DictReader(text.splitlines()):
        symbol = row["symbol"] if row["symbol"] in known else None
        names = row["names"].split("|")
        if symbol and len(symbol) > 5:
            names.append("=" + symbol)
        for name in names:
            mark, name = (name[0], name[1:]) if name[0] in "=~" else ("", name)
            words = _words(name)
            alias = Alias(symbol, " ".join(words) if mark else None, mark == "~")
            table.setdefault(tuple(w.lower() for w in words), []).append(alias)
    return table, max(len(key) for key in table)


def _match(words: list[str], start: int) -> tuple[Alias, int] | None:
    table, longest = _aliases()
    for size in range(min(longest, len(words) - start), 0, -1):
        part = words[start : start + size]
        for alias in table.get(tuple(w.lower() for w in part), ()):
            if alias.exact is None or alias.exact == " ".join(part):
                return alias, size
    return None


@lru_cache(maxsize=1)
def _tags() -> frozenset[str]:
    """What counts behind a # or $. BSE and MCX are exchanges as well as shares, OIL and IDEA also ordinary words."""
    return frozenset(tracked()) - {"BSE", "MCX", "OIL", "IDEA"}


def link(text: str, social: bool = False) -> Links:
    words = _words(text)
    trading = bool(TRADING.search(text))
    tagged = _tags()
    found: dict[str, None] = {}
    i = 0
    while i < len(words):
        word = words[i]
        if word[0] in "$#":
            if word[1:] in tagged:
                found[word[1:]] = None
                i += 1
                continue
            words[i] = word[1:]
        match = _match(words, i)
        if match is None:
            i += 1
            continue
        alias, size = match
        if alias.symbol and not (social and alias.everyday and not trading):
            found[alias.symbol] = None
        i += size
    market = bool(MARKET.search(text))
    if social and market:
        market = trading or bool(SURELY_MARKET.search(text))
    elif social:
        market = bool(SURELY_MARKET.search(text))
    return Links(tuple(found), market)


def company(name: str) -> str | None:
    """The symbol for an official company name, as exchange filings print it. Part of a name is not enough."""
    words = _words(name)
    while words:
        match = _match(words, 0)
        if match and match[1] == len(words):
            return match[0].symbol
        if words[-1].lower() not in SUFFIXES:
            return None
        words = words[:-1]
    return None
