"""Recognises one story told by several sources."""

import re
from functools import lru_cache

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


@lru_cache(maxsize=50_000)
def same_story(a: str, b: str) -> bool:
    """Careful on purpose: showing a story twice is a smaller mistake than hiding a different one."""
    if _numbers(a) != _numbers(b) or set(link(a).symbols) != set(link(b).symbols):
        return False
    a, b = _tidy(a), _tidy(b)
    first, second = set(a.split()) - SMALL, set(b.split()) - SMALL
    if _direction(first) != _direction(second):
        return False
    # If each has a word that the other lacks, one name may have been swapped for another.
    if not (first <= second or second <= first):
        return False
    return fuzz.token_sort_ratio(a, b) >= ALIKE
