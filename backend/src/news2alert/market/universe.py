import csv
from functools import lru_cache
from importlib.resources import files
from typing import NamedTuple


class Instrument(NamedTuple):
    symbol: str
    name: str
    sector: str
    yahoo: str
    kind: str  # index | equity
    groups: frozenset[str]


@lru_cache(maxsize=1)
def instruments() -> tuple[Instrument, ...]:
    text = files("news2alert.market").joinpath("instruments.csv").read_text("utf-8")
    return tuple(
        Instrument(r["symbol"], r["name"], r["sector"], r["yahoo"], r["kind"], frozenset(r["groups"].split()))
        for r in csv.DictReader(text.splitlines())
    )


INDICES = tuple(i for i in instruments() if i.kind == "index")
_BY_SYMBOL = {i.symbol: i for i in instruments()}


def members(group: str) -> list[Instrument]:
    return [i for i in instruments() if group in i.groups]


def yahoo_symbol(symbol: str) -> str:
    return _BY_SYMBOL[symbol].yahoo


FOLLOWED = ("NIFTY50", "NEXT50", "MIDCAP100")


@lru_cache(maxsize=1)
def _tracked() -> tuple[str, ...]:
    return tuple(i.symbol for i in (*INDICES, *(m for group in FOLLOWED for m in members(group))))


def tracked() -> list[str]:
    """Everything whose news is followed: the indices, the Nifty 50, the Nifty Next 50 and the Nifty Midcap 100."""
    return list(_tracked())


def priced() -> list[str]:
    """What the price feed and the signals follow. Yahoo does not answer often enough for all 200 shares."""
    return [i.symbol for i in INDICES] + [i.symbol for i in members("NIFTY50")]


def look_up(words: str) -> Instrument | None:
    """A followed share from what someone typed: its symbol, or the start of its name, or a word of it."""
    typed = " ".join(words.split()).casefold()
    if not typed:
        return None
    shares = [_BY_SYMBOL[s] for s in tracked() if _BY_SYMBOL[s].kind == "equity"]
    from ..news.link import company  # it needs this module first

    if named := company(words) or company(words.upper()):  # a nickname, such as Zomato or LIC
        return _BY_SYMBOL[named]
    for fits in (
        lambda i: i.symbol.casefold() == typed,
        lambda i: i.name.casefold() == typed,
        lambda i: i.name.casefold().startswith(typed),
        lambda i: typed in i.name.casefold().split(),
    ):
        found = [i for i in shares if fits(i)]
        if len(found) == 1:
            return found[0]
    return None
