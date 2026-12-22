"""Turns text from strangers into plain, safe text."""

import html
import re
from urllib.parse import urlsplit

import nh3

MAX_LENGTH = 300


def plain(raw: str | None, limit: int = MAX_LENGTH) -> str:
    # Feeds often escape twice, so one round of cleaning can leave tags behind.
    text = raw or ""
    for _ in range(3):
        cleaned = html.unescape(nh3.clean(text, tags=set()))
        if cleaned == text:
            break
        text = cleaned
    text = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\s]+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def safe_link(raw: str | None) -> str | None:
    try:
        parts = urlsplit((raw or "").strip())
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host or parts.username or port not in (None, 80, 443):
        return None
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}", host):
        return None
    return parts.geturl()
