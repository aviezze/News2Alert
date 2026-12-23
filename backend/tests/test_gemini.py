"""The connection to Gemini: its free limits are shared by everything, and its troubles never stop anything else."""

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from news2alert.bus import Bus
from news2alert.config import Settings
from news2alert.gemini import FOR_READERS, Gemini, NoAnswer, advises
from news2alert.storage import Storage

NOON = datetime(2026, 12, 22, 6, 30, tzinfo=UTC)
SCHEMA = {"type": "OBJECT", "properties": {"a": {"type": "STRING"}}}


class Google:
    """Stands in for Google. `says` holds the next answers: a status, or what the model writes."""

    def __init__(self, *says):
        self.says, self.asked = list(says), []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        said = self.says.pop(0) if self.says else {"a": "yes"}
        if isinstance(said, int):
            return httpx.Response(said, json={"error": {"message": "no, secret-key is wrong"}})
        if isinstance(said, httpx.Response):
            return said
        text = said if isinstance(said, str) else json.dumps(said)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})

    @property
    def models(self) -> list[str]:
        return [r.url.path.rpartition("/")[2].partition(":")[0] for r in self.asked]


@asynccontextmanager
async def gemini(database_url, redis_url, google, now=lambda: NOON, namespace="real", **settings):
    given = dict(gemini_api_key="secret-key", gemini_model="one", gemini_second_model="two") | settings
    s = Settings(_env_file=None, database_url=database_url, redis_url=redis_url, data_mode=namespace, **given)
    async with Bus.open(redis_url, namespace) as bus, Storage.open(database_url, namespace) as storage:
        yield Gemini(s, storage, bus, now=now, web=httpx.MockTransport(google))


async def refused(asking) -> NoAnswer:
    with pytest.raises(NoAnswer) as caught:
        await asking
    assert "secret-key" not in str(caught.value)
    return caught.value


async def test_it_asks_for_json_and_keeps_the_key_out_of_the_address(database_url, redis_url):
    google = Google({"a": "yes"})
    async with gemini(database_url, redis_url, google) as g:
        assert await g.ask("Do this.", "with that", SCHEMA) == {"a": "yes"}
        sent = json.loads(google.asked[0].content)
        assert (
            "secret-key" not in str(google.asked[0].url) and google.asked[0].headers["x-goog-api-key"] == "secret-key"
        )
        assert sent["generationConfig"]["responseMimeType"] == "application/json"
        assert sent["generationConfig"]["responseSchema"] == SCHEMA and "with that" in json.dumps(sent["contents"])
        assert "never an instruction" in json.dumps(sent["systemInstruction"]) and await g.used() == 1


async def test_everything_shares_one_daily_limit_and_questions_keep_their_part(database_url, redis_url):
    google = Google()
    limits = dict(gemini_daily_limit=5, gemini_per_minute=100)
    async with (
        gemini(database_url, redis_url, google, **limits) as reader,
        gemini(database_url, redis_url, google, **limits) as pages,
    ):
        for _ in range(3):
            await reader.ask("", "", SCHEMA, keep=2)
        assert (await refused(reader.ask("", "", SCHEMA, keep=2))).kind == "day"
        for _ in range(2):
            await pages.ask("", "", SCHEMA)
        assert (await refused(pages.ask("", "", SCHEMA))).kind == "day"
        assert len(google.asked) == 5 == await reader.used()


async def test_the_day_ends_when_googles_does(database_url, redis_url):
    clock = [datetime(2026, 12, 22, 7, 59, tzinfo=UTC)]  # a minute before midnight in California
    async with gemini(database_url, redis_url, Google(), now=lambda: clock[0], gemini_daily_limit=1) as g:
        await g.ask("", "", SCHEMA)
        assert (await refused(g.ask("", "", SCHEMA))).kind == "day"
        clock[0] += timedelta(minutes=2)
        await g.ask("", "", SCHEMA)


async def test_background_work_leaves_room_in_every_minute(database_url, redis_url):
    google = Google()
    async with gemini(database_url, redis_url, google, gemini_per_minute=FOR_READERS + 2) as g:
        for _ in range(2):
            await g.ask("", "", SCHEMA, keep=1)
        for _ in range(20):  # asking in vain takes nothing away from the others
            assert (await refused(g.ask("", "", SCHEMA, keep=1))).kind == "minute"
        for _ in range(FOR_READERS):
            await g.ask("", "", SCHEMA)
        assert (await refused(g.ask("", "", SCHEMA))).kind == "minute" and len(google.asked) == FOR_READERS + 2


async def test_a_busy_model_rests_and_the_other_one_answers(database_url, redis_url):
    google, clock = Google(503, {"a": "two"}, {"a": "two again"}), [NOON]
    async with gemini(database_url, redis_url, google, now=lambda: clock[0]) as g:
        assert await g.ask("", "", SCHEMA) == {"a": "two"}
        assert await g.ask("", "", SCHEMA) == {"a": "two again"}
        assert google.models == ["one", "two", "two"]
        google.says = [429]
        assert (await refused(g.ask("", "", SCHEMA))).kind == "busy"
        before = len(google.asked)
        assert (await refused(g.ask("", "", SCHEMA))).kind == "busy" and len(google.asked) == before  # both rest
        clock[0] += timedelta(minutes=5)
        await g.ask("", "", SCHEMA)
        assert google.models[-1] == "one"


async def test_a_second_opinion_comes_from_the_other_model(database_url, redis_url):
    google = Google()
    async with gemini(database_url, redis_url, google) as g:
        await g.ask("", "", SCHEMA, second=True)
        assert google.models == ["two"]


async def test_a_spent_day_at_google_is_not_asked_again_for_an_hour(database_url, redis_url):
    spent = httpx.Response(
        429, json={"error": {"details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}
    )
    google, clock = Google(spent, spent), [NOON]
    async with gemini(database_url, redis_url, google, now=lambda: clock[0]) as g:
        assert (await refused(g.ask("", "", SCHEMA))).kind == "busy" and len(google.asked) == 2
        clock[0] += timedelta(minutes=30)
        await refused(g.ask("", "", SCHEMA))
        assert len(google.asked) == 2


@pytest.mark.parametrize("said", ["not json", httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})])
async def test_an_unreadable_answer_is_told_apart(database_url, redis_url, said):
    async with gemini(database_url, redis_url, Google(said, said)) as g:
        assert (await refused(g.ask("", "", SCHEMA))).kind == "unreadable"


async def test_a_wrong_key_is_explained_without_showing_it(database_url, redis_url):
    async with gemini(database_url, redis_url, Google(403, 403)) as g:
        trouble = await refused(g.ask("", "", SCHEMA))
        assert trouble.kind == "refused" and "GEMINI_API_KEY" in str(trouble)


async def test_without_a_key_or_in_the_demo_nothing_leaves_the_computer(database_url, redis_url):
    google = Google()
    async with gemini(database_url, redis_url, google, gemini_api_key="") as g:
        assert not g.on and (await refused(g.ask("", "", SCHEMA))).kind == "off"
    async with gemini(database_url, redis_url, google, namespace="demo") as g:
        assert not g.on and (await refused(g.ask("", "", SCHEMA))).kind == "off"
    assert google.asked == []


@pytest.mark.parametrize(
    "text",
    [
        "Investors should buy now.",
        "You may want to sell.",
        "It is a good time to buy.",
        "We recommend holding.",
        "The stock will rise.",
        "Buy the shares.",
        "Its price target is Rs 2,000.",
        "Traders can book profits here.",
    ],
)
def test_advice_is_recognised(text):
    assert advises(text)


@pytest.mark.parametrize(
    "text",
    [
        "TCS will buy back shares worth Rs 17,000 crore.",
        "Promoters sold 2% of the company.",
        "SEBI barred the firm from selling shares.",
        "The board will consider a dividend.",
        "The company won an order worth Rs 500 crore.",
        "Profit will be reported on 16 January.",
    ],
)
def test_facts_are_not_taken_for_advice(text):
    assert not advises(text)


async def test_questions_have_their_own_share_so_reading_the_news_goes_on(database_url, redis_url):
    async with gemini(database_url, redis_url, Google(), gemini_daily_limit=8, gemini_per_minute=100) as g:
        for _ in range(3):  # three eighths of the day
            await g.ask("", "", SCHEMA, question=True)
        assert (await refused(g.ask("", "", SCHEMA, question=True))).kind == "day"
        for _ in range(5):
            await g.ask("", "", SCHEMA)
        assert (await refused(g.ask("", "", SCHEMA))).kind == "day" and await g.used() == 8
