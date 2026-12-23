"""Questions about one share, answered only from what the app has stored about it: news, filings, rumours and dates.

Every number in an answer has to stand in a source, every answer has to name one, and none may tell the reader what to do.
What fails a check is not shown; the plain facts take its place. No prices are used, so everyone may ask.
"""

import hashlib
import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import BaseModel

from ..gemini import Gemini, NoAnswer, advises
from ..market.clock import IST
from ..news.dates import Event
from ..news.dedupe import same_story
from ..news.models import NewsItem
from ..radar.rumours import Rumour, Status

A_DAY = 10  # questions by one person
MOST = 24
NOT_ADVICE = (
    "This site cannot tell you whether to buy, sell or hold: it is not a SEBI-registered adviser, and nobody can know where a "
    "price will go. This is what it has stored about the share, so that you can judge for yourself."
)
WANTS_ADVICE = re.compile(
    r"\b(?:should|shall|can|could) (?:i|we|one)\b|\bworth (?:buying|investing|it)\b|\bgood (?:buy|investment|time)\b"
    r"|\bbuy or sell\b"
    r"|\b(?:when|how much|whether) to (?:buy|sell|invest)\b|\b(?:target|future) price\b|\bprice target\b|\bmultibagger\b"
    r"|\bwill (?:it|the (?:stock|share|price)|this (?:stock|share))\b.{0,20}\b(?:go|rise|fall|reach|double|crash|recover)\b"
    r"|^\s*(?:buy|sell|hold)\b",
    re.IGNORECASE,
)
PRIVATE = re.compile(r"\S+@\S+|\+?\d[\d\s-]{8,}\d")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
CITED = re.compile(r"\[(\d+)\]")
SAYS = {
    Status.UNCONFIRMED: "not confirmed so far",
    Status.CONFIRMED: "confirmed by the company",
    Status.DENIED: "denied by the company",
    Status.CLARIFIED: "answered by the company in a filing",
    Status.NO_ANSWER: "never answered by the company",
}
TASK = """Answer a reader's question about one Indian company, only from the numbered sources. Name the source of every \
statement like this: [1] or [2][5]. If they do not answer the question, say so plainly and say what they do hold. Use at most \
120 words of plain English without headings. Copy numbers exactly and never work out new ones. Mention when things happened. \
Call unconfirmed reports unconfirmed. If asked why the price moved, say which news came out around then and that it may or may \
not be the reason: you have no prices."""
SCHEMA = {
    "type": "OBJECT",
    "properties": {"answer": {"type": "STRING"}, "cited": {"type": "ARRAY", "items": {"type": "INTEGER"}}},
    "required": ["answer", "cited"],
}


class Source(BaseModel):
    n: int = 0
    kind: str
    text: str
    url: str | None = None
    label: str
    at: datetime | None = None  # None: `text` names the day


class Given(BaseModel):
    text: str
    by: str  # gemini | facts
    sources: list[Source]


def _date(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _when(at: datetime) -> str:
    at = at.astimezone(IST)
    return f"{_date(at)}, {at:%H:%M}"


def gather(items: list[NewsItem], rumours: list[Rumour], events: list[Event]) -> list[Source]:
    """What can be cited, newest news first, each story once."""
    distinct: list[NewsItem] = []
    for item in sorted(items, key=lambda i: i.published_at, reverse=True):
        if item.kind == "social" or item.promo or any(same_story(d.title, item.title) for d in distinct):
            continue
        distinct.append(item)
    kinds = {"filing": "Exchange filing", "official": "Regulator"}
    found = [
        Source(kind=kinds.get(i.kind, "News"), text=i.title, url=i.url, label=i.label, at=i.published_at)
        for i in distinct[:MOST]
    ]
    for r in rumours:
        first, told = r.reports[0], r.answer or r.reports[0]
        text = f"“{first.title}” ({r.topic.lower()}), {SAYS[r.status]}"
        found.append(Source(kind="Unconfirmed report", text=text, url=told.url, label=told.label, at=told.published_at))
    for e in events:
        found.append(Source(kind="Calendar", text=f"{e.title} on {_date(e.day)}", url=e.url, label="NSE filing"))
    return [s.model_copy(update={"n": n}) for n, s in enumerate(found, 1)]


def _value(text: str) -> tuple[float, int]:
    text = text.rstrip(",").replace(",", "")
    return float(text), len(text.partition(".")[2])


def check_numbers(text: str, known: str) -> tuple[str, list[str]]:
    """The text without the sentences that hold a number from nowhere, and those numbers. Rounding is allowed."""
    have = [_value(n)[0] for n in NUMBER.findall(known)]
    kept, wrong = [], []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        bad = []
        for number in NUMBER.findall(CITED.sub(" ", sentence)):
            value, places = _value(number)
            small = value <= 10 and not places and f"{number}%" not in sentence
            if not small and not any(value in (round(h, places), int(h) if not places else None) for h in have):
                bad.append(number)
        wrong += bad
        if not bad:
            kept.append(sentence)
    return " ".join(kept), wrong


def facts(sources: list[Source], why: str) -> Given:
    lines = [f"{s.text}{f' ({_when(s.at)})' if s.at else ''} [{s.n}]" for s in sources[:5]]
    return Given(text="\n".join([why, *lines]), by="facts", sources=sources[:5])


def _usable(answer: Any, sources: list[Source], known: str) -> tuple[str, list[str]]:
    """What may be shown of an answer, and what was wrong with it."""
    text = str(answer.get("answer") or "").strip() if isinstance(answer, dict) else ""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f<>]", " ", text)[:1500]
    if not text or advises(text):
        return "", ["advice, or no answer"]
    known_ones = {s.n for s in sources}
    text = CITED.sub(lambda m: m[0] if int(m[1]) in known_ones else "", text)
    text, wrong = check_numbers(text, known)
    return (text if CITED.search(text) else ""), wrong


async def answer(
    gemini: Gemini,
    name: str,
    question: str,
    sources: list[Source],
    cache: Any,
    now: Callable[[], datetime],
    keep: int = 0,
) -> Given:
    if not sources:
        return Given(text=f"There is nothing stored about {name} from the last 30 days.", by="facts", sources=[])
    if WANTS_ADVICE.search(question):
        return facts(sources, NOT_ADVICE)
    question = PRIVATE.sub("…", question).strip()
    listed = "\n".join(f"[{s.n}] {s.kind}, {s.label}{f', {_when(s.at)}' if s.at else ''}: {s.text}" for s in sources)
    asked = f"Now: {_when(now())}\nCompany: {name}\nSources:\n{listed}\nQuestion: {question}"
    key = "answer:" + hashlib.sha256(json.dumps([name, question.casefold(), listed]).encode()).hexdigest()
    if kept := await cache.get(key):
        return Given.model_validate_json(kept)
    why = "Gemini’s answer was not backed by the stored news, so here are the facts:"
    text, wrong, again = "", [], ""
    try:
        for _ in range(2):
            text, wrong = _usable(
                await gemini.ask(TASK, asked + again, SCHEMA, keep=keep), sources, f"{listed} {question}"
            )
            if text and not wrong:
                break
            again = (
                "\nYour last answer was refused. Every statement needs a source, and every number has to stand in one."
            )
    except NoAnswer as trouble:
        why = f"{trouble} Here are the facts:"
    if not text:
        return facts(sources, why)
    cited = {int(n) for n in CITED.findall(text)}
    given = Given(text=text, by="gemini", sources=[s for s in sources if s.n in cited])
    await cache.set(key, given.model_dump_json(), ex=int(timedelta(minutes=30).total_seconds()))
    return given
