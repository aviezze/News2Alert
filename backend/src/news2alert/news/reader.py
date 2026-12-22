"""Gemini reads each headline about a followed share: is it really about that company, who says it, is it good or bad, and
how much does it matter. Important news is read twice, by two models.

Unread stories wait in the news table, so a restart loses nothing. Until Gemini has read a story, or when it cannot be
asked, the story keeps the tone that the word list or the local model gave it. Posts by people are never sent.
"""

import asyncio
import json
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import structlog
from pydantic import BaseModel, ValidationError

from ..gemini import Gemini, NoAnswer, advises
from ..market.universe import instruments
from ..radar.news import important
from .models import EVENTS, NewsItem, ReaderStatus, Reading, Tone
from .text import plain

if TYPE_CHECKING:
    from .worker import NewsDesk

log = structlog.get_logger()

BATCH = 8
TRIES = 3
RECENT = timedelta(days=2)
GATHER = timedelta(seconds=90)  # the free plan counts questions, so a few ordinary stories share one
IMPORTANT = 2
FROM = {"filing": "stock exchange filing", "official": "regulator"}
TONES = {"positive": Tone.BULLISH, "negative": Tone.BEARISH, "neutral": Tone.NEUTRAL, "mixed": Tone.MIXED}
CLAIMS = ["official", "report", "rumour", "opinion"]
TASK = """You read headlines about Indian companies. Each line is one headline with the shares it may be about. Answer once for \
every share of every headline, and judge only what the headline says about that company.
about: false when the company is only mentioned in passing, is one of many in a list, or when the word means something else.
claim: official = the company, the exchange, a regulator or a court says it; report = a journalist reports it as a fact; \
rumour = not confirmed, such as sources, in talks, may or plans; opinion = a view, tip, target or forecast.
tone: what the news itself means for the company's business. Use mixed when it cuts both ways or the direction is not clear.
impact: 0 = nothing new; 1 = small; 2 = clearly matters to the company; 3 = major, such as results far from what was \
expected, a very large deal, a serious step by a regulator, or the sudden exit of a top person. A headline that only reports \
a price move, a tip or a preview is 1 at most.
reason: one short, factual sentence in plain English, 20 words at most. Never write "fraud"; write "allegation" or \
"irregularities"."""
AGAIN = """
This is a second, independent reading of headlines that looked important. Be sceptical: use neutral or mixed when the \
headline does not clearly say how the business is affected."""
SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "INTEGER"},
            "share": {"type": "STRING"},
            "about": {"type": "BOOLEAN"},
            "event": {"type": "STRING", "enum": list(EVENTS)},
            "claim": {"type": "STRING", "enum": CLAIMS},
            "tone": {"type": "STRING", "enum": list(TONES)},
            "impact": {"type": "INTEGER"},
            "reason": {"type": "STRING"},
        },
        "required": ["id", "share", "about", "event", "claim", "tone", "impact", "reason"],
    },
}


class View(BaseModel):
    """One reading of one headline for one share."""

    about: bool
    reading: Reading


Views = dict[str, dict[str, View]]  # by story, then by share


def check(answer: Any, items: list[NewsItem]) -> Views:
    """Only complete, sensible answers to what was asked. The source knows better than the model what is official."""
    found: Views = {}
    for a in answer if isinstance(answer, list) else []:
        try:
            item, share = items[int(a["id"]) - 1], str(a["share"])
            if int(a["id"]) < 1 or share not in item.symbols or not isinstance(a["about"], bool):
                continue
            filed = item.kind != "news"
            claim = "official" if filed else "report" if a["claim"] == "official" else a["claim"]
            reason = plain(str(a["reason"]), 200)
            reading = Reading(
                event=a["event"], claim=claim, tone=TONES[a["tone"]], impact=a["impact"],
                reason="" if advises(reason) or "fraud" in reason.lower() else reason,
            )  # fmt: skip
        except (KeyError, IndexError, TypeError, ValueError, ValidationError):
            continue
        # An exchange filing carries the name of its company.
        found.setdefault(item.id, {})[share] = View(about=a["about"] or item.kind == "filing", reading=reading)
    return {i.id: found[i.id] for i in items if set(found.get(i.id, ())) == set(i.symbols)}


def settle(first: View, second: View | None) -> Reading | None:
    """One reading from two. None: the story is not about this share."""
    if not first.about:
        return None
    mine = first.reading
    if second is None:
        return mine
    if not second.about:
        return mine.model_copy(update={"tone": Tone.MIXED, "impact": min(mine.impact, 1), "agreed": False})
    both = min(mine.impact, second.reading.impact)
    if second.reading.tone is mine.tone:
        return mine.model_copy(update={"impact": max(both, 1), "agreed": True})
    return mine.model_copy(update={"tone": Tone.MIXED, "impact": both, "agreed": False})


class Reader:
    def __init__(self, gemini: Gemini, desk: "NewsDesk", now: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.gemini, self.desk, self.now = gemini, desk, now
        self.tries: Counter[str] = Counter()
        self.status = ReaderStatus(state="up" if gemini.on else "off", limit=gemini.daily)
        self._names = {i.symbol: i.name for i in instruments()}

    async def step(self) -> bool:
        """Reads the next stories. False: too few are waiting, or Gemini cannot be asked."""
        waiting = [i for i in await self.desk.store.unread(self.now() - RECENT, 200) if self.tries[i.id] < TRIES]
        # One that failed before is asked alone, so that it cannot spoil the answer about others.
        batch = [i for i in waiting if not self.tries[i.id]][:BATCH] or waiting[:1]
        if not batch or (len(batch) < BATCH and not any(self._urgent(i) for i in batch)):
            return False
        try:
            first = await self._read(batch)
        except NoAnswer as trouble:
            if trouble.kind == "unreadable":
                self.tries.update(i.id for i in batch)
            self.status = self.status.model_copy(update={"state": "resting", "detail": str(trouble)})
            return False
        self.tries.update(i.id for i in batch if i.id not in first)
        matter = [
            i for i in batch if any(v.about and v.reading.impact >= IMPORTANT for v in first.get(i.id, {}).values())
        ]
        second: Views = {}
        if matter:
            try:
                second = await self._read(matter, again=True)
            except NoAnswer:
                pass  # the first reading stands
        await self.desk.read(
            {
                id: {share: settle(view, second.get(id, {}).get(share)) for share, view in views.items()}
                for id, views in first.items()
            }
        )
        self.status = self.status.model_copy(update={"state": "up", "detail": "", "read_at": self.now()})
        return True

    def _urgent(self, item: NewsItem) -> bool:
        return self.now() - item.seen_at >= GATHER or important(item.title) is not None

    async def _read(self, items: list[NewsItem], again: bool = False) -> Views:
        lines = [
            json.dumps(
                {
                    "id": n,
                    "shares": {s: self._names.get(s, s) for s in item.symbols},
                    "from": FROM.get(item.kind, "news site"),
                    "headline": item.title,
                },
                ensure_ascii=False,
            )
            for n, item in enumerate(items, 1)
        ]
        keep = self.gemini.daily // 2 if again else self.gemini.daily * 3 // 8
        answer = await self.gemini.ask(TASK + AGAIN * again, "\n".join(lines), SCHEMA, keep=keep, second=again)
        return check(answer, items)

    async def run(self) -> None:
        while self.gemini.on:  # noqa: ASYNC110 (a rhythm that lets stories gather, not a wait for an event)
            await asyncio.sleep(2 if await self.step() else 15)
