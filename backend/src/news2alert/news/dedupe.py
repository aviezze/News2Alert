"""Recognises one story told by several sources."""

import re
from functools import lru_cache
from typing import NamedTuple

from rapidfuzz import fuzz, utils

from .link import link

ALIKE = 80
SMALL = {
    "a",
    "an",
    "the",
    "of",
    "in",
    "on",
    "at",
    "to",
    "for",
    "from",
    "by",
    "as",
    "and",
    "after",
    "with",
    "its",
    "is",
    "s",
}
UP = {
    "rise",
    "gain",
    "up",
    "higher",
    "jump",
    "surge",
    "rally",
    "climb",
    "beat",
    "grow",
    "raise",
    "upgrade",
    "buy",
    "soar",
}
DOWN = {
    "fall",
    "drop",
    "down",
    "lower",
    "slip",
    "slump",
    "sink",
    "miss",
    "shrink",
    "cut",
    "downgrade",
    "sell",
    "tumble",
}


def _tidy(title: str) -> str:
    title = re.sub(r"\s[|–-]\s[A-Z][\w .&]{2,30}$", "", title)  # " | Business Standard"
    return utils.default_process(title)


def _numbers(title: str) -> list[str]:
    return sorted(re.findall(r"\d+(?:\.\d+)?", title.replace(",", "")))


def _direction(words: set[str]) -> tuple[bool, bool]:
    stems = {w.removesuffix("s") for w in words} | {w.removesuffix("es") for w in words}
    return bool(stems & UP), bool(stems & DOWN)


class Told(NamedTuple):
    numbers: list[str]
    symbols: set[str]
    direction: tuple[bool, bool]
    words: set[str]
    tidy: str


@lru_cache(maxsize=4_000)
def _told(title: str) -> Told:
    """What titles are compared by. Kept, because every new story is compared with all recent ones."""
    tidy = _tidy(title)
    words = set(tidy.split()) - SMALL
    return Told(_numbers(title), set(link(title).symbols), _direction(words), words, tidy)


def same_story(a: str, b: str) -> bool:
    """Careful on purpose: showing a story twice is a smaller mistake than hiding a different one."""
    a, b = _told(a), _told(b)
    if a.numbers != b.numbers or a.symbols != b.symbols or a.direction != b.direction:
        return False
    # If each has a word that the other lacks, one name may have been swapped for another.
    if not (a.words <= b.words or b.words <= a.words):
        return False
    return fuzz.token_sort_ratio(a.tidy, b.tidy) >= ALIKE
