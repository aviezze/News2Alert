import hashlib

import pytest
from test_news_models import TRAIN
from tiny_model import build

from news2alert.news.download import RemoteFile
from news2alert.news.evaluate import indian_examples, measure
from news2alert.news.library import Library, ModelSource
from news2alert.news.scoring import Scorer


@pytest.fixture
def shelf(tmp_path):
    """Serves a tiny model and training file over HTTP, like Hugging Face."""
    import functools
    import http.server
    import threading

    origin = build(tmp_path / "origin")
    rows = "".join(f'"{text}",{label}\n' for text, label in TRAIN)
    (origin / "train.csv").write_text("text,label\n" + rows)
    (origin / "valid.csv").write_text("text,label\n" + rows)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=origin))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def remote(name):
        body = (origin / name).read_bytes()
        return RemoteFile(f"http://127.0.0.1:{httpd.server_port}/{name}", len(body), hashlib.sha256(body).hexdigest())

    yield remote, origin
    httpd.shutdown()


def library(remote, folder, scorer, **kw):
    files = {n: remote(n) for n in ("model.onnx", "tokenizer.json", "config.json")}
    return Library(
        folder,
        scorer,
        models=[ModelSource("finbert", "FinBERT", "finbert", files)],
        training={"train.csv": remote("train.csv"), "valid.csv": remote("valid.csv")},
        pause=0,
        **kw,
    )


async def test_fetches_trains_loads_and_measures(shelf, tmp_path):
    remote, _ = shelf
    scorer, ready = Scorer(), []

    async def on_ready():
        ready.append(scorer.best("news"))

    shelf_ = library(remote, tmp_path / "models", scorer)
    await shelf_.prepare(on_ready)
    assert ready == ["small", "finbert"]
    assert [m.state for m in shelf_.status()] == ["ready", "ready"]
    assert {(a.model, a.test_set) for a in shelf_.accuracy} >= {("finbert", "us-tweets"), ("small", "indian-examples")}
    assert all(0 <= a.accuracy <= 1 and a.items > 0 for a in shelf_.accuracy)


async def test_a_restart_needs_no_connection(shelf, tmp_path):
    remote, origin = shelf
    folder = tmp_path / "models"

    async def nothing():
        pass

    first = library(remote, folder, Scorer())
    await first.prepare(nothing)
    offline = {
        n: remote(n)._replace(url="http://127.0.0.1:1/x") for n in ("model.onnx", "tokenizer.json", "config.json")
    }
    scorer = Scorer()
    second = Library(folder, scorer, [ModelSource("finbert", "FinBERT", "finbert", offline)], {}, pause=0)
    await second.prepare(nothing)
    assert scorer.best("news") == "finbert"
    assert scorer.small is not None
    assert second.accuracy == first.accuracy


async def test_a_failed_download_is_reported_and_the_rest_goes_on(shelf, tmp_path):
    remote, origin = shelf
    broken = {
        n: remote(n)._replace(url="http://127.0.0.1:1/x") for n in ("model.onnx", "tokenizer.json", "config.json")
    }
    scorer = Scorer()
    shelf_ = Library(
        tmp_path / "m",
        scorer,
        [ModelSource("finbert", "FinBERT", "finbert", broken)],
        {"train.csv": remote("train.csv"), "valid.csv": remote("valid.csv")},
        pause=0,
        tries=1,
    )

    async def nothing():
        pass

    assert await shelf_.prepare(nothing) is False
    states = {m.name: m for m in shelf_.status()}
    assert states["finbert"].state == "failed" and states["finbert"].detail
    assert states["small"].state == "ready"
    assert scorer.best("news") == "small"


async def test_without_permission_nothing_is_downloaded(shelf, tmp_path):
    remote, _ = shelf
    scorer = Scorer()
    shelf_ = library(remote, tmp_path / "m", scorer, download=False)

    async def nothing():
        pass

    await shelf_.prepare(nothing)
    assert {m.state for m in shelf_.status()} == {"off"}
    assert not (tmp_path / "m").exists() or not any((tmp_path / "m").rglob("*.onnx"))


def test_measure():
    result = measure(["BULLISH", "BULLISH", "BEARISH", "NEUTRAL"], ["BULLISH", "NEUTRAL", "BEARISH", "NEUTRAL"])
    assert result.accuracy == 0.75
    assert result.macro_f1 == pytest.approx((2 / 3 + 1 + 2 / 3) / 3)


def test_the_indian_examples_are_balanced_enough_to_mean_something():
    rows = indian_examples()
    assert len(rows) >= 60
    for tone in ("BULLISH", "BEARISH", "NEUTRAL"):
        assert sum(r.tone == tone for r in rows) >= 15
    assert {r.kind for r in rows} == {"news", "social"}


async def test_models_that_wait_their_turn_say_so(shelf, tmp_path):
    remote, _ = shelf
    shelf_ = library(remote, tmp_path / "m", Scorer())
    seen = []

    async def look():
        seen.append({m.name: m.state for m in shelf_.status()})

    await shelf_.prepare(look)
    assert seen[0] == {"small": "ready", "finbert": "waiting"}
