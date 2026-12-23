"""Questions about a share are answered from stored news alone, with sources, without advice and without new numbers."""

import json
from datetime import date, datetime, timedelta

import httpx
import pytest
from conftest import make_news
from test_accounts import ANA, BEN, HERE, join, visitor
from test_api import running
from test_gemini import Google
from test_radar_rumours import NOW as THEN
from test_radar_rumours import TALKS, news, told

from news2alert.desk.accounts import Accounts
from news2alert.desk.ask import NOT_ADVICE, check_numbers
from news2alert.gemini import Gemini
from news2alert.market.clock import IST
from news2alert.news.dates import Event, EventStore
from news2alert.news.store import NewsStore
from news2alert.radar.rumours import RumourStore

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=IST)
GEMINI = dict(sign_in=True, gemini_api_key="secret-key", gemini_model="one", gemini_second_model="two")


@pytest.fixture
def google(monkeypatch):
    stand_in = Google()
    monkeypatch.setattr(Gemini, "transport", httpx.MockTransport(stand_in))
    return stand_in


def says(text, *cited) -> dict:
    return {"answer": text, "cited": list(cited)}


async def fill(system) -> None:
    system.now = NOW
    at = NOW - timedelta(hours=3)
    await NewsStore(system.storage).save([
        make_news("order", title="TCS wins Rs 2,500 crore order from a UK bank", published_at=at, seen_at=at),
        make_news("paper", title="TCS: Trading Window", kind="filing", routine="Trading window", published_at=at),
        make_news("post", title="TCS to the moon", kind="social", published_at=at),
        make_news("old", title="TCS news of long ago", published_at=NOW - timedelta(days=50)),
        make_news("infy", title="Infosys opens an office", symbols=("INFY",), published_at=at),
    ])  # fmt: skip
    results = Event(symbol="TCS", kind="results", day=date(2027, 1, 9), title="Results", url=None, filed_at=at)
    await EventStore(system.storage).save([results])


async def ask(client, question="Why is it in the news?", symbol="TCS", **headers):
    return await client.post("/api/ask", json={"symbol": symbol, "question": question}, headers=headers)


async def test_the_answer_cites_what_is_stored_and_nothing_else_is_sent(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        await fill(system)
        google.says = [says("TCS won an order worth Rs 2,500 crore [1]. Results come on 9 January 2027 [2].", 1, 2)]
        await join(system, ben, BEN)
        given = (await ask(ben)).json()
        assert given["by"] == "gemini" and given["text"].startswith("TCS won an order")
        assert [(s["n"], s["kind"]) for s in given["sources"]] == [(1, "News"), (2, "Calendar")]
        assert given["sources"][0]["url"] == "https://example.com/a" and given["left"] == 9
        sent = json.loads(google.asked[0].content)["contents"][0]["parts"][0]["text"]
        assert "2,500 crore" in sent and "9 January 2027" in sent and "Why is it in the news?" in sent
        for private in ("ben@example.com", "to the moon", "Trading Window", "long ago", "Infosys"):
            assert private not in sent


async def test_a_number_from_nowhere_is_taken_out(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        await fill(system)
        made_up = says("TCS won an order worth Rs 2,500 crore [1]. That is 14% of its sales [1].", 1)
        google.says = [made_up, made_up]
        given = (await ask(ana)).json()
        assert (
            given["text"] == "TCS won an order worth Rs 2,500 crore [1]." and len(google.asked) == 2
        )  # asked once more


@pytest.mark.parametrize(
    "bad",
    [
        says("You should buy TCS now [1].", 1),
        says("The stock will rise after the order [1].", 1),
        says("TCS is a large company."),  # no source
        says("TCS won an order [7].", 7),  # a source that was not given
        "not json",
        503,
    ],
)
async def test_an_unusable_answer_becomes_the_plain_facts(database_url, redis_url, google, bad):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        await fill(system)
        google.says = [bad] * 4
        given = (await ask(ana)).json()
        assert given["by"] == "facts" and "2,500 crore order" in given["text"] and "[1]" in given["text"]
        assert "secret-key" not in json.dumps(given)


async def test_whether_to_buy_is_never_answered(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        await fill(system)
        for question in (
            "Should I buy TCS?",
            "Is it a good time to sell?",
            "What is the target price?",
            "Will it go up tomorrow?",
        ):
            given = (await ask(ana, question)).json()
            assert given["text"].startswith(NOT_ADVICE) and given["by"] == "facts"
        assert google.asked == []


async def test_each_person_has_a_limit_and_it_does_not_touch_the_others(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        await fill(system)
        for n in range(10):
            google.says = [says("It won an order [1].", 1)]
            assert (await ask(ben, f"What is new, part {n}?")).status_code == 200
        refused = await ask(ben, "One more?")
        assert refused.status_code == 429 and "10 questions" in refused.json()["detail"]
        google.says = [says("It won an order [1].", 1)]
        assert (await ask(ana, "And me?")).status_code == 200


async def test_the_same_question_is_sent_once(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        await fill(system)
        google.says = [says("It won an order [1].", 1)]
        first, second = (await ask(ana, "What is new?")).json(), (await ask(ben, " what is NEW? ")).json()
        assert first["text"] == second["text"] and len(google.asked) == 1


async def test_private_details_in_a_question_stay_here(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        await fill(system)
        google.says = [says("It won an order [1].", 1)]
        await ask(ana, "Mail me at ana@example.com or call +91 98765 43210, what is new?")
        sent = google.asked[0].content.decode()
        assert "ana@example.com" not in sent and "98765" not in sent and "what is new" in sent


async def test_only_people_who_signed_in_can_ask_and_only_from_the_site(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana:
        assert (await ask(ana)).status_code == 401
        await ana.post("/api/auth/sign-up", json=ANA)
        assert (await ask(ana, Origin="https://x.example")).status_code == 403
        assert (await ask(ana, symbol="NOPE")).status_code == 404
        assert (await ask(ana, question="x" * 400)).status_code == 422


async def test_with_nothing_stored_it_says_so_and_without_gemini_it_lists_the_facts(database_url, redis_url, google):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        await fill(system)
        nothing = (await ask(ana, symbol="ITC")).json()
        assert nothing["sources"] == [] and "nothing" in nothing["text"].lower()
        assert (await ask(ana)).json()["by"] == "facts" and google.asked == []


async def test_rumours_are_told_as_rumours(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        system.now = THEN
        await NewsStore(system.storage).save([news("a", TALKS)])
        await RumourStore(system.storage).save(told([news("a", TALKS)]))
        google.says = [says("There is an unconfirmed report of talks [2].", 2)]
        given = (await ask(ana, symbol="TATASTEEL")).json()
        assert [(s["n"], s["kind"]) for s in given["sources"]] == [(2, "Unconfirmed report")]


async def test_the_site_is_not_offered_where_googles_free_plan_is_not(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        for country, code in (("DE", 403), ("GB", 403), ("CH", 403), ("IN", 200), ("US", 200)):
            answer = await ana.get("/api/news", headers={"Cf-Ipcountry": country})
            assert answer.status_code == code, country
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-in", json=ANA)
        assert (
            await ana.get("/api/news", headers={"Cf-Ipcountry": "DE"})
        ).status_code == 200  # no Gemini, no such rule


def test_numbers_may_be_rounded_but_not_invented():
    known = "Profit rose 12.46% to Rs 1,234.5 crore on 9 January 2027"
    for fine in (
        "Profit rose 12.5%.",
        "It was Rs 1,234 crore.",
        "On 9 January 2027.",
        "Two or 3 reports.",
        "Up 12.46% [12].",
    ):
        assert check_numbers(fine, known) == (fine, [])
    kept, wrong = check_numbers("Profit rose 12.46%. Sales rose 40%.", known)
    assert kept == "Profit rose 12.46%." and wrong == ["40"]


async def test_questions_keep_budget_for_the_news_reader():
    """Even many questions must not use up the day's Gemini budget that the alerts need."""
    from news2alert.desk import ask as ask_module

    class Recorder:
        on = True

        def __init__(self):
            self.keep = None

        async def ask(self, task, text, schema, keep=0, second=False):
            self.keep = keep
            return {"answer": "TCS won an order [1].", "cited": [1]}

    class Cache:
        async def get(self, key):
            return None

        async def set(self, key, value, ex=None):
            return None

    rec = Recorder()
    source = ask_module.Source(n=1, kind="News", text="TCS won an order", label="BS", at=NOW)
    given = await ask_module.answer(rec, "TCS", "What happened?", [source], Cache(), lambda: NOW, keep=90)
    assert rec.keep == 90 and given.by == "gemini"


async def test_the_daily_question_limit_is_not_reset_by_leaving_and_rejoining(database_url, redis_url, google):
    async with running(database_url, redis_url, **GEMINI) as system, visitor(system) as zoe:
        await Accounts(system.storage).create_owner("owner@example.com", "owns the site")  # so zoe is a visitor
        await fill(system)
        google.says = [says("TCS won an order [1].", 1)] * 5
        who = {"email": "zoe@example.com", "password": "a long password"}
        await join(system, zoe, who)
        assert (await ask(zoe, **HERE)).json()["left"] == 9
        assert (await zoe.post("/api/auth/delete", json={"password": who["password"]}, headers=HERE)).status_code == 200
        await join(system, zoe, who)  # same address, new account row
        assert (await ask(zoe, **HERE)).json()["left"] == 8  # not back to 9
