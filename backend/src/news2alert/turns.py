"""The small copy does everything on one slow processor. Heavy work waits there while someone waits for a page.

Elsewhere the pages and the heavy work are separate programs, so nothing ever waits.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager

LONGEST = 30.0  # seconds that one step of heavy work can be put off
_answering = 0


@contextmanager
def answering() -> Iterator[None]:
    """Around the making of an answer, in the thread of the web server."""
    global _answering
    _answering += 1
    try:
        yield
    finally:
        _answering -= 1


def after_pages(longest: float = LONGEST) -> None:
    """Called between two steps of heavy work, never in the thread of the web server."""
    end = time.monotonic() + longest
    while _answering and time.monotonic() < end:
        time.sleep(0.05)
