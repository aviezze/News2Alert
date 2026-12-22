from datetime import datetime, timedelta

import pytest
from conftest import make_bar, make_quote

from news2alert import cli
from news2alert.market.clock import IST
from news2alert.models import Quality, Update
from news2alert.providers.base import ProviderError
from news2alert.providers.demo_pack import load

EVENING = datetime(2026, 12, 21, 19, 0, tzinfo=IST)


class FakeYahoo:
    def __init__(self, update=None, error=None):
        self.update, self.error = update, error

    async def snapshot(self, symbols):
        if self.error:
            raise self.error
        return self.update


def day(**kw):
    old = make_bar().model_copy(update={"ts": make_bar().ts - timedelta(days=3)})
    return Update(quotes=[make_quote(minute=300)], bars=[old, *(make_bar(minute=m, **kw) for m in range(300))])


async def test_record_saves_one_real_session_as_a_demo_pack(tmp_path):
    path = await cli.record(FakeYahoo(day()), tmp_path, EVENING)
    pack = load(path)
    assert path.name == "2026-12-21.json.gz"
    assert pack.kind == "recorded"
    assert "21 Dec 2026" in pack.label
    assert len(pack.bars) == 300
    assert {b.quality for b in pack.bars} == {Quality.DEMO}
    assert pack.prev_close == {"TCS": 99.0}


async def test_record_refuses_while_the_market_is_open(tmp_path):
    with pytest.raises(SystemExit, match="after the market closes"):
        await cli.record(FakeYahoo(day()), tmp_path, EVENING.replace(hour=11))
    assert list(tmp_path.iterdir()) == []


async def test_record_refuses_a_thin_day(tmp_path):
    thin = Update(quotes=[make_quote()], bars=[make_bar()])
    with pytest.raises(SystemExit, match="only 1 minute"):
        await cli.record(FakeYahoo(thin), tmp_path, EVENING)


async def test_check_reports_success_and_failure(capsys):
    assert await cli.check_yahoo(FakeYahoo(Update(quotes=[make_quote(price=3210.5)], bars=[make_bar()]))) is True
    assert "3,210.50" in capsys.readouterr().out
    assert await cli.check_yahoo(FakeYahoo(error=ProviderError("Yahoo is not answering: blocked"))) is False
    assert "blocked" in capsys.readouterr().out


class History:
    def __init__(self, day_close, last_minute, latest):
        self.day_close, self.last_minute, self.latest = day_close, last_minute, latest

    async def snapshot(self, symbols):
        bars = [make_bar(s, minute=374, close=self.last_minute) for s in symbols]
        return Update(quotes=[make_quote(s, price=self.latest, minute=375) for s in symbols], bars=bars)

    async def get_history(self, symbol, interval, start, end):
        bar = make_bar(symbol, close=self.day_close)
        return [bar.model_copy(update={"interval": interval, "ts": bar.ts.replace(hour=0, minute=0)})]


async def test_check_close_shows_every_version_of_the_closing_price(capsys):
    await cli.check_close(History(83277.82, 83160.10, 83165.62), EVENING)
    out = capsys.readouterr().out
    assert "SENSEX" in out and "NIFTY 50" in out
    for figure in ("83,277.82", "83,160.10", "83,165.62"):
        assert figure in out


async def test_check_news_reports_each_source(capsys):
    from feed_server import Site

    from news2alert.news.feeds import FeedSpec

    good, bad = Site(), Site()
    good.add("Infosys wins order", datetime.now(IST))
    bad.status = 403
    feeds = [FeedSpec("a", "Paper", good.url, "news", 45, 1), FeedSpec("b", "Other", bad.url, "news", 45, 1)]
    assert await cli.check_news(feeds, posts_url=bad.url) == 1
    out = capsys.readouterr().out
    assert "Infosys wins order" in out
    assert "403" in out
    good.close(), bad.close()


async def test_wait_models_prints_progress_then_accuracy(capsys):
    from news2alert.news.models import Accuracy, ModelStatus, NewsStatus

    def status(state, progress=None, accuracy=()):
        model = ModelStatus(name="finbert", label="FinBERT", state=state, progress=progress, detail="45 of 111 MB")
        return NewsStatus(sources=[], models=[model], accuracy=list(accuracy))

    done = Accuracy(model="finbert", test_set="indian-examples", items=33, accuracy=0.7, macro_f1=0.69)
    answers = iter([None, status("downloading", 0.4), status("ready"), status("ready", accuracy=[done])])

    async def ask():
        return next(answers)

    assert await cli.wait_models(ask, pause=0) is True
    out = capsys.readouterr().out
    assert "45 of 111 MB" in out
    assert "70%" in out


async def test_check_shocks_replays_a_known_fall(tmp_path, capsys):
    from test_radar_replay import EVENT_DAY, Hourly

    from news2alert.radar.replay import EVENTS

    [event] = [e for e in EVENTS if e.date == EVENT_DAY]
    assert await cli.check_shocks(Hourly(), tmp_path, [event], pause=0) == 1
    out = capsys.readouterr().out
    assert "HCLTECH 14 Jan 2025: SHOCK" in out
    assert "10:15" in out
    assert "Other shares with an alert that day: none" in out


async def test_the_owner_and_a_new_password_from_the_command_line(database_url, redis_url, monkeypatch, capsys):
    from news2alert import cli
    from news2alert.config import Settings
    from news2alert.desk.accounts import Accounts
    from news2alert.storage import Storage

    settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url)
    typed = iter(["Ana@Example.com", ""])
    monkeypatch.setattr("builtins.input", lambda *_: next(typed))
    monkeypatch.setattr(cli.getpass, "getpass", lambda *_: "a long password")
    assert await cli._make_owner(settings) == 0
    monkeypatch.setattr(cli.getpass, "getpass", lambda *_: "another password")
    assert await cli._new_password(settings) == 0
    assert await cli._make_owner(settings) == 0  # says who owns it, and changes nothing
    async with Storage.open(database_url, "real") as storage:
        assert await Accounts(storage).check("ana@example.com", "another password") == 1
    assert "password" not in capsys.readouterr().out.replace("with the new password", "")
