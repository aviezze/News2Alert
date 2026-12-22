"""Reports from unnamed sources about a company, kept as UNCONFIRMED until the company answers at the exchange.

SEBI's Regulation 30(11) makes large companies confirm, deny or clarify what the main media report about them. Until then a
report is only that. Rules by wording can be wrong, so every rumour links to its reports and to the filing.
"""

import re
from datetime import datetime, timedelta
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel

from ..market.clock import IST
from ..news.models import NewsItem
from ..storage import Storage

SAME_STORY = timedelta(days=7)  # later reports on the same subject join the first one
FILED_BEFORE = timedelta(days=3)  # a report on something just filed is not a rumour
ANSWERS_WITHIN = timedelta(days=7)
GIVEN_UP = timedelta(days=30)
KEEP = timedelta(days=60)
MOST_REPORTS = 20


class Status(StrEnum):
    UNCONFIRMED = "UNCONFIRMED"
    CONFIRMED = "CONFIRMED"
    DENIED = "DENIED"
    CLARIFIED = "CLARIFIED"  # the company answered, and the filing itself has to be read
    NO_ANSWER = "NO_ANSWER"


class Mention(BaseModel):
    id: str
    title: str
    url: str | None
    label: str
    published_at: AwareDatetime


class Rumour(BaseModel):
    id: str
    symbol: str
    topic: str
    status: Status = Status.UNCONFIRMED
    reports: tuple[Mention, ...]  # oldest first
    asked: Mention | None = None  # the exchange asking the company about it
    answer: Mention | None = None  # the filing that settled it
    started_at: AwareDatetime
    changed_at: AwareDatetime


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(patterns), re.IGNORECASE)


CUE = _any(
    r"\bsources?\b", r"\bpeople (?:familiar|aware|close)", r"\bin (?:\w+ )?talks\b", r"\breportedly\b",
    r"\breports?\s*(?:$|say|says|:)|:\s*reports?\b", r"\bsaid to\b", r"\bbuzz\b|\bspeculation\b|\brumou?rs?\b",
    r"\b(?:likely|set|expected|plans?|planning|looking|mulls?|seeks?) to\b", r"\bnears? (?:a )?deal\b",
    r"\b(?:mull|weigh|explor|consider|ey)(?:s|ing|es|e|ering)\b",
    r"\bmay (?:buy|sell|acquire|merge|raise|bid|exit|quit|step|list)",
)  # fmt: skip
CHIEF = r"\b(?:ceo|cfo|md|managing director|chairman|chairperson|chief executive)\b"
GOES = r"\b(?:resign|quit|steps?\b|exit|appoint|replac|success)"
SOLD = r"\b(?:stake|company|rival|unit|arm|business|firm)\b"
TOPICS = [  # name, Gemini's word for it, and the wording in headlines and filings
    ("Change at the top", "people", _any(CHIEF + ".{0,50}" + GOES, GOES + r"\w*\b.{0,50}" + CHIEF)),
    (
        "Demerger or listing of a unit",
        None,
        _any(r"\bdemerg", r"\bspin[\s-]?off", r"\bhive[\s-]?off", r"\bipo\b|\binitial public", r"\blist(?:ing)? (?:its|the)\b"),
    ),
    ("Buyback", None, _any(r"\bbuy[\s-]?back")),
    (
        "Takeover or merger",
        "deal",
        _any(
            r"\bacqui(?:re|ring|sition)", r"\bmerg(?:e|er|ing)\b", r"\bamalgamat", r"\btake ?over\b", r"\bopen offer\b",
            r"\bbuy(?:s|ing)?\b.{0,40}" + SOLD, r"\bbid(?:s|ding)? for\b", r"\bshare purchase agreement",
        ),
    ),
    (
        "Stake sale",
        "stake",
        _any(
            r"\bstake\b", r"\b(?:block|bulk) deal\b", r"\boffload", r"\bdivest", r"\boffer for sale\b",
            r"\bsell(?:s|ing)? (?:its|a|the)\b.{0,30}" + SOLD, r"\bsale or disposal\b",
        ),
    ),
    (
        "Fund raising",
        "funds",
        _any(
            r"\bfund[\s-]?rais", r"\bqip\b", r"\brights issue\b", r"\bpreferential (?:issue|allotment)\b",
            r"\braise (?:up to |about |around )?(?:rs|inr|₹|\$|funds|capital|money|debt)",
        ),
    ),
    ("Order or contract", "order", _any(r"\b(?:orders?|contracts?|tender)\b(?! passed)")),
    ("Partnership", None, _any(r"\bjoint venture\b", r"\bjv\b", r"\bpartner(?:ship)?\b", r"\btie[\s-]?up\b")),
    (
        "Regulator or court",
        "regulator",
        _any(r"\b(?:sebi|ed|cbi|rbi|income[\s-]tax|cci)\b.{0,40}\b(?:probe|notice|raid|search|penalt|ban|investigat|order)"),
    ),
]  # fmt: skip
# A filing that answers the news. A question about late financial results is not one.
ANSWERS = _any(
    r"\brumou?r verification\b", r"\bnews verification\b", r"\bclarification\b", r"\bnews (?:item|report|article)",
    r"\bmedia (?:report|article)", r"\b30 ?\(11\)",
)  # fmt: skip
FINANCIALS = _any(r"\bfinancial results?\b")
ASKING = _any(r"\bsought clarification\b(?!.*\bresponse of the company is (?:enclosed|attached)\b)")
DENIES = _any(
    r"\bden(?:y|ies|ied|ial)\b", r"\bno such\b", r"\bbaseless\b|\bunfounded\b", r"\bincorrect\b|\bfalse\b",
    r"\bnot (?:true|correct|aware)\b", r"\bspeculati",
)  # fmt: skip
CONFIRMS = _any(
    r"\bconfirm", r"\bentered into\b", r"\bsigned\b|\bexecuted\b", r"\bapproved\b", r"\bdefinitive agreement",
    r"\bcomplet(?:ed|ion)\b", r"\bacquired\b", r"\breceived\b|\bawarded\b", r"\bresign(?:ed|ation)\b|\bappoint(?:ed|ment)\b",
)  # fmt: skip
NAME = re.compile(r"\b[A-Z][A-Za-z]{3,}\b")
NO_NAMES = set(
    """limited private company india indian group board meeting exchange report reports sources news clarification regulation
    rumour verification general updates acquisition press release stake deal talks share shares power steel bank finance
    industries january february march april june july august september october november december with from about likely plans
    says said this that their""".split()
)


def topic_of(item: NewsItem) -> str | None:
    """What the report is about, if it is something that a company has to announce."""
    event = item.reading.event if item.reading else ""
    by_event = next((name for name, word, _ in TOPICS if word == event), None)
    return by_event or next((name for name, _, pattern in TOPICS if pattern.search(item.title)), None)


def _is_rumour(item: NewsItem) -> bool:
    if item.kind != "news" or DENIES.search(item.title):
        return False
    return item.reading.claim == "rumour" if item.reading else bool(CUE.search(item.title))


def _mention(item: NewsItem) -> Mention:
    return Mention(**item.model_dump(include=set(Mention.model_fields)))


def _names(text: str) -> set[str]:
    return {w.lower() for w in NAME.findall(text)} - NO_NAMES


def _answer(filing: NewsItem, open_: list[Rumour]) -> list[Rumour]:
    """The rumours that a filing changes."""
    company, _, text = filing.title.partition(": ")
    at = filing.published_at
    possible = [
        r for r in open_ if r.started_at - timedelta(hours=1) <= at <= r.reports[-1].published_at + ANSWERS_WITHIN
    ]
    topics = {name for name, _, pattern in TOPICS if pattern.search(text)}
    about = [r for r in possible if r.topic in topics]
    if ANSWERS.search(text) and not FINANCIALS.search(text):
        about = about or possible
        if ASKING.search(text):
            return [
                r.model_copy(update={"asked": _mention(filing), "changed_at": at}) for r in about if r.asked is None
            ]
        status = (
            Status.DENIED if DENIES.search(text) else Status.CONFIRMED if CONFIRMS.search(text) else Status.CLARIFIED
        )
        return [r.model_copy(update={"status": status, "answer": _mention(filing), "changed_at": at}) for r in about]
    changed = []
    for r in about:
        # Filings on the same subject can be about another deal. Only a name that both mention makes it this one.
        shared = _names(text) & set().union(*(_names(m.title) for m in r.reports)) - _names(company)
        status = Status.CONFIRMED if shared and CONFIRMS.search(text) else Status.CLARIFIED
        changed.append(r.model_copy(update={"status": status, "answer": _mention(filing), "changed_at": at}))
    return changed


def trace(
    symbol: str, items: list[NewsItem], known: list[Rumour], now: datetime, wait: timedelta = timedelta(0)
) -> tuple[list[Rumour], list[str]]:
    """What is new about one share: rumours to save, and the ids of those that turned out to be none.

    It goes through the same stories at every pass and adds only what is not there yet, so a restart changes nothing.
    """
    rumours = {r.id: r for r in known}
    before = dict(rumours)
    filed: list[tuple[datetime, set[str]]] = []
    facts = {i.id for i in items if i.reading and i.reading.claim in ("report", "official")}
    gone = [r.id for r in known if r.status is Status.UNCONFIRMED and all(m.id in facts for m in r.reports)]
    for id in gone:
        del rumours[id]
    for item in sorted(items, key=lambda i: i.published_at):
        if item.kind == "filing":
            filed.append((item.published_at, {name for name, _, pattern in TOPICS if pattern.search(item.title)}))
            open_ = [r for r in rumours.values() if r.status is Status.UNCONFIRMED]
            rumours |= {r.id: r for r in _answer(item, open_)}
            continue
        if (
            not _is_rumour(item)
            or (topic := topic_of(item)) is None
            or (not item.readings and now - item.seen_at < wait)
        ):
            continue
        at = item.published_at
        same = [r for r in rumours.values() if r.topic == topic and at - r.started_at <= SAME_STORY]
        if any(item.id == m.id for r in same for m in r.reports) or any(
            r.status is not Status.UNCONFIRMED for r in same
        ):
            continue
        if same:
            r = same[-1]
            reports = tuple(sorted((*r.reports, _mention(item)), key=lambda m: m.published_at))[:MOST_REPORTS]
            rumours[r.id] = r.model_copy(update={"reports": reports, "changed_at": max(at, r.changed_at)})
        elif not any(timedelta(0) <= at - when <= FILED_BEFORE and topic in topics for when, topics in filed):
            new = Rumour(
                id=f"{symbol}:{item.id}",
                symbol=symbol,
                topic=topic,
                reports=(_mention(item),),
                started_at=at,
                changed_at=at,
            )
            rumours[new.id] = new
    for r in list(rumours.values()):
        if r.status is Status.UNCONFIRMED and now - r.started_at >= GIVEN_UP:
            rumours[r.id] = r.model_copy(update={"status": Status.NO_ANSWER, "changed_at": now})
    return [r for id, r in rumours.items() if r != before.get(id)], gone


def words(r: Rumour) -> str:
    """What an alert says when a rumour is settled."""
    first = r.reports[0]
    says = {
        Status.CONFIRMED: "The company confirms the report",
        Status.DENIED: "The company denies the report",
    }.get(r.status, "The company has answered the report")
    more = "" if r.status in (Status.CONFIRMED, Status.DENIED) else " Read the filing to see what it says."
    return f"{says} of {first.published_at.astimezone(IST):%-d %B}: “{first.title}”.{more}"


class RumourStore:
    def __init__(self, storage: Storage):
        self._pool, self._table = storage.pool, f"{storage.namespace}.rumours"

    async def save(self, rumours: list[Rumour]) -> None:
        await self._pool.executemany(
            f"""INSERT INTO {self._table} VALUES ($1, $2, $3, $4)
                ON CONFLICT (id) DO UPDATE SET changed_at = EXCLUDED.changed_at, value = EXCLUDED.value""",
            [(r.id, r.symbol, r.changed_at, r.model_dump_json()) for r in rumours],
        )

    async def drop(self, ids: list[str]) -> None:
        await self._pool.execute(f"DELETE FROM {self._table} WHERE id = ANY($1)", ids)

    async def recent(self, since: datetime, symbol: str | None = None) -> list[Rumour]:
        """The newest change first."""
        rows = await self._pool.fetch(
            f"""SELECT value FROM {self._table} WHERE changed_at >= $1 AND ($2::text IS NULL OR symbol = $2)
                ORDER BY changed_at DESC, id LIMIT 500""",
            since,
            symbol,
        )
        return [Rumour.model_validate_json(r["value"]) for r in rows]
