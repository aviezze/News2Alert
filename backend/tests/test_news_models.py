import asyncio
import hashlib
import http.server
import threading

import numpy as np
import pytest
from tiny_model import build

from news2alert.news.download import RemoteFile, fetch
from news2alert.news.onnx_model import OnnxClassifier
from news2alert.news.scoring import Scorer
from news2alert.news.small_model import SmallModel

TRAIN = [("profit jumps on strong demand", 1), ("shares surge after record profit", 1), ("growth beats forecast", 1),
         ("profit falls on weak demand", 0), ("shares sink after loss", 0), ("growth misses forecast", 0),
         ("company to hold annual meeting", 2), ("board meeting on friday", 2), ("firm names new director", 2)] * 6  # fmt: skip


@pytest.mark.parametrize("order", [("positive", "negative", "neutral"), ("negative", "neutral", "positive")])
def test_labels_are_read_from_the_model_not_assumed(tmp_path, order):
    model = OnnxClassifier(build(tmp_path, order))
    bull, bear, neutral = model.predict(["rise", "fall rise fall", "meeting"])
    assert bull.argmax() == 0
    assert bear.argmax() == 1
    assert neutral.argmax() == 2
    assert np.allclose(bull.sum(), 1)


def test_long_and_mixed_length_texts_in_one_batch(tmp_path):
    model = OnnxClassifier(build(tmp_path, token_types=False))
    alone = model.predict(["rise"])[0]
    batched = model.predict(["rise", "meeting " * 5000, ""])
    assert np.allclose(alone, batched[0])
    assert batched.shape == (3, 3)
    assert model.predict([]).shape == (0, 3)


def test_unknown_label_names_are_refused(tmp_path):
    with pytest.raises(ValueError):
        OnnxClassifier(build(tmp_path, ("positive", "negative", "neutral")).joinpath("nowhere"))


def test_small_model_learns_and_survives_saving(tmp_path):
    texts, labels = zip(*TRAIN, strict=True)
    model = SmallModel.train(list(texts), np.array(labels))
    model.save(tmp_path / "small.npz")
    again = SmallModel.load(tmp_path / "small.npz")
    result = again.predict(["record profit and strong growth", "weak demand, shares sink", "annual meeting friday"])
    assert list(result.argmax(axis=1)) == [0, 1, 2]
    assert np.allclose(result.sum(axis=1), 1)


def test_small_model_is_unsure_about_words_it_never_saw():
    texts, labels = zip(*TRAIN, strict=True)
    result = SmallModel.train(list(texts), np.array(labels)).predict(["xylophone quartz"])
    assert result.max() < 0.6


def test_scorer_uses_the_right_model_for_each_kind(tmp_path):
    news = OnnxClassifier(build(tmp_path / "a"))
    social = OnnxClassifier(build(tmp_path / "b", ("negative", "neutral", "positive")))
    scorer = Scorer()
    assert scorer.score([("news", "Infosys profit rise")])[0].model == "words"
    scorer.finbert = news
    assert [s.model for s in scorer.score([("news", "rise"), ("social", "rise"), ("filing", "rise")])] == [
        "finbert", "words", "finbert"]  # fmt: skip
    scorer.roberta = social
    results = scorer.score([("social", "nifty rise"), ("news", "fall")])
    assert [(r.model, r.tone) for r in results] == [("twitter-roberta", "BULLISH"), ("finbert", "BEARISH")]


def test_slang_corrects_the_model_and_is_only_used_on_posts(tmp_path):
    scorer = Scorer(finbert=OnnxClassifier(build(tmp_path)), roberta=OnnxClassifier(build(tmp_path)))
    post, news = scorer.score([("social", "meeting aaj upper circuit tezi 🚀"), ("news", "meeting")])
    assert post.tone == "BULLISH"
    assert news.tone == "NEUTRAL"


def test_only_posts_are_checked_for_promotional_language():
    post, news = Scorer().score([("social", "sure shot call"), ("news", "sure shot call")])
    assert post.promo and not news.promo


def test_the_same_text_is_scored_once(tmp_path):
    class Counting:
        calls = 0

        def predict(self, texts):
            self.calls += len(texts)
            return np.tile([0.8, 0.1, 0.1], (len(texts), 1))

    model = Counting()
    scorer = Scorer(finbert=model)
    scorer.score([("news", "one"), ("news", "one"), ("news", "two")])
    scorer.score([("news", "two")])
    assert model.calls == 2


def test_a_model_that_breaks_does_not_stop_the_news():
    class Broken:
        def predict(self, texts):
            raise RuntimeError("bad file")

    [result] = Scorer(finbert=Broken()).score([("news", "Profit rises")])
    assert result.model == "words"


BODY = bytes(range(256)) * 4000


class Handler(http.server.BaseHTTPRequestHandler):
    cut_after = None
    ignore_range = False
    ranges = []

    def do_GET(self):
        start = 0
        if (r := self.headers.get("Range")) and not self.ignore_range:
            type(self).ranges.append(r)
            start = int(r.split("=")[1].rstrip("-"))
        if start >= len(BODY):
            self.send_response(416)
            self.end_headers()
            return
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(BODY) - start))
        self.end_headers()
        chunk = BODY[start:]
        if self.cut_after:
            chunk, type(self).cut_after = chunk[: self.cut_after], None
        self.wfile.write(chunk)
        self.close_connection = True

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    class Fresh(Handler):
        ranges = []

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fresh)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield Fresh, f"http://127.0.0.1:{httpd.server_port}/model.onnx"
    httpd.shutdown()


def remote(url, body=BODY):
    return RemoteFile(url=url, size=len(body), sha256=hashlib.sha256(body).hexdigest())


async def test_download_continues_after_a_dropped_connection(server, tmp_path):
    handler, url = server
    handler.cut_after = 300_000
    seen = []
    path = tmp_path / "model.onnx"
    await fetch(remote(url), path, seen.append, pause=0)
    assert path.read_bytes() == BODY
    assert handler.ranges == ["bytes=300000-"]
    assert seen == sorted(seen) and seen[-1] == len(BODY)


async def test_a_finished_download_is_not_repeated(server, tmp_path):
    handler, url = server
    path = tmp_path / "model.onnx"
    path.write_bytes(BODY)
    await fetch(remote("http://127.0.0.1:1/never"), path, lambda n: None)


async def test_a_wrong_file_is_never_used(server, tmp_path):
    handler, url = server
    path = tmp_path / "model.onnx"
    wrong = RemoteFile(url=url, size=len(BODY), sha256="0" * 64)
    with pytest.raises(OSError, match="checksum"):
        await fetch(wrong, path, lambda n: None, pause=0, tries=2)
    assert not path.exists()
    assert not list(tmp_path.glob("*.part"))


async def test_a_server_that_cannot_resume_starts_over(server, tmp_path):
    handler, url = server
    handler.ignore_range = True
    (tmp_path / "model.onnx.part").write_bytes(b"x" * 1000)
    await fetch(remote(url), tmp_path / "model.onnx", lambda n: None, pause=0)
    assert (tmp_path / "model.onnx").read_bytes() == BODY


async def test_no_connection_gives_up_after_its_tries(tmp_path):
    with pytest.raises(OSError):
        await asyncio.wait_for(
            fetch(remote("http://127.0.0.1:1/x"), tmp_path / "m", lambda n: None, pause=0, tries=2), 5
        )


async def test_git_checksums_work_for_small_files(server, tmp_path):
    handler, url = server
    blob = hashlib.sha1(b"blob %d\0" % len(BODY) + BODY).hexdigest()
    await fetch(RemoteFile(url=url, size=len(BODY), git=blob), tmp_path / "c.json", lambda n: None)
    assert (tmp_path / "c.json").exists()


async def test_a_server_that_likes_to_compress_does_not_spoil_the_checksum(tmp_path):
    import gzip

    class Zipping(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            zipped = "gzip" in self.headers.get("Accept-Encoding", "")
            body = gzip.compress(BODY) if zipped else BODY
            self.send_response(200)
            if zipped:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Zipping)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    await fetch(
        remote(f"http://127.0.0.1:{httpd.server_port}/x"), tmp_path / "t.json", lambda n: None, pause=0, tries=1
    )
    assert (tmp_path / "t.json").read_bytes() == BODY
    httpd.shutdown()


async def test_a_stalled_download_says_so_and_continues(server, tmp_path):
    handler, url = server
    handler.cut_after = 300_000
    said = []
    await fetch(remote(url), tmp_path / "m", lambda n: None, pause=0, on_trouble=said.append)
    assert len(said) == 1
