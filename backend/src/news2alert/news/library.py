"""Gets the models ready: downloads them once, checks them, trains the small one, measures them all."""

import asyncio
import csv
import random
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import NamedTuple

import numpy as np
import structlog
from pydantic import TypeAdapter

from .download import RemoteFile, fetch
from .evaluate import Example, evaluate, indian_examples
from .models import Accuracy, ModelStatus
from .scoring import Scorer
from .small_model import SmallModel

log = structlog.get_logger()

HUB = "https://huggingface.co/"
TONES = {"0": "BEARISH", "1": "BULLISH", "2": "NEUTRAL"}
SAMPLE = 600
ACCURACY = TypeAdapter(list[Accuracy])


class ModelSource(NamedTuple):
    name: str
    label: str
    slot: str  # which Scorer attribute it fills
    files: dict[str, RemoteFile]


def _hub(repo: str, commit: str, path: str, size: int, sha256: str = "", git: str = "") -> RemoteFile:
    return RemoteFile(f"{HUB}{repo}/resolve/{commit}/{path}", size, sha256, git)


_FINBERT = ("Xenova/finbert", "8f269abebfdd9009d7d9b5e96af7e5c6bfe50b20")
_ROBERTA = ("Xenova/twitter-roberta-base-sentiment-latest", "f3ec4d0925f90c3ca7ee7814f52d6ee7cf180445")
_TWEETS = ("datasets/zeroshot/twitter-financial-news-sentiment", "main")

FINBERT = ModelSource("finbert", "FinBERT", "finbert", {
    "config.json": _hub(*_FINBERT, "config.json", 807, git="03a8cbf103c162c52e162efca395d5dc636e1d56"),
    "tokenizer.json": _hub(*_FINBERT, "tokenizer.json", 711396, git="688882a79f44442ddc1f60d70334a7ff5df0fb47"),
    "model.onnx": _hub(*_FINBERT, "onnx/model_int8.onnx", 110248164,
                       sha256="9b433bc285be993b172da20ca2436ea8fa5c803af0ceda0866273bf0df3e5034"),
})  # fmt: skip
ROBERTA = ModelSource("twitter-roberta", "Twitter-RoBERTa", "roberta", {
    "config.json": _hub(*_ROBERTA, "config.json", 887, git="9f80772bb57b9f854b5166d57cc54c56ed64bddc"),
    "tokenizer.json": _hub(*_ROBERTA, "tokenizer.json", 2108615, git="a9ab304f6bc9188f26f4935faf82c7c42e856832"),
    "model.onnx": _hub(*_ROBERTA, "onnx/model_int8.onnx", 125905426,
                       sha256="046f7e4cc46b399558fa9b2de966f6b0d42c69e4b01f582bfb4099b01a0bb5d7"),
})  # fmt: skip
TRAINING = {  # MIT licence
    "train.csv": _hub(*_TWEETS, "sent_train.csv", 858645, git="3fe76ad057bde3c406704aebc2866e1acbb9cacf"),
    "valid.csv": _hub(*_TWEETS, "sent_valid.csv", 217378, git="c69915c8370aff4fe036c1f7e48ff0492a1b62ac"),
}


def _rows(path: Path) -> list[tuple[str, str]]:
    with path.open(encoding="utf-8", newline="") as body:
        return [(r["text"], r["label"]) for r in csv.DictReader(body) if r["label"] in TONES]


class Library:
    def __init__(
        self,
        folder: Path,
        scorer: Scorer,
        models: list[ModelSource],
        training: dict[str, RemoteFile],
        download: bool = True,
        pause: float = 5,
        tries: int = 6,
    ):
        self.folder, self.scorer, self.models, self.training = folder, scorer, models, training
        self._download, self._pause, self._tries = download, pause, tries
        self._status = {
            m: ModelStatus(name=m, label=label, state="off")
            for m, label in [("small", "Small backup model"), *((s.name, s.label) for s in models)]
        }
        self.accuracy: list[Accuracy] = []

    def status(self) -> list[ModelStatus]:
        return list(self._status.values())

    def _set(self, name: str, state: str, detail: str = "", progress: float | None = None) -> None:
        self._status[name] = self._status[name].model_copy(
            update={"state": state, "detail": detail, "progress": progress}
        )

    async def prepare(self, on_ready: Callable[[], Awaitable[None]]) -> bool:
        """Calls `on_ready` after each model that becomes usable. Returns False if something should be tried again."""
        saved = self.folder / "accuracy.json"
        if saved.exists():
            try:
                self.accuracy = ACCURACY.validate_json(saved.read_bytes())
            except ValueError:
                saved.unlink()
        if self._download:
            for source in self.models:
                if not getattr(self.scorer, source.slot):
                    self._set(source.name, "waiting")
        complete = await self._small(on_ready)
        for source in self.models:
            complete &= await self._large(source, on_ready)
        return complete

    async def _small(self, on_ready) -> bool:
        path = self.folder / "small.npz"
        if self.scorer.small:
            return True
        try:
            if not path.exists():
                if not self._download:
                    return True
                self._set("small", "downloading", "Getting its training data (1 MB)")
                for name, file in self.training.items():
                    await fetch(file, self.folder / name, lambda n: None, self._pause, self._tries)
                await asyncio.to_thread(self._train, path)
            self.scorer.small = await asyncio.to_thread(SmallModel.load, path)
        except (OSError, ValueError, KeyError) as error:
            self._set("small", "failed", str(error))
            return False
        self._set("small", "ready")
        await on_ready()
        await self._measure("small")
        return True

    def _train(self, path: Path) -> None:
        texts, labels = zip(*_rows(self.folder / "train.csv"), strict=True)
        SmallModel.train(list(texts), np.array([int(x) for x in labels])).save(path)

    async def _large(self, source: ModelSource, on_ready) -> bool:
        if getattr(self.scorer, source.slot):
            return True
        folder = self.folder / source.name
        have = all((folder / name).exists() for name in source.files)
        if not have and not self._download:
            return True
        total = sum(file.size for file in source.files.values())
        done = 0

        def report(current: int) -> None:
            share = (done + current) / total
            megabytes = f"{(done + current) / 1e6:.0f} of {total / 1e6:.0f} MB"
            self._set(source.name, "downloading", megabytes, share)

        def trouble(problem: str) -> None:
            log.warning("news.download_interrupted", model=source.name, error=problem)
            now = self._status[source.name]
            size = now.detail.partition(". ")[0]
            self._set(source.name, "downloading", f"{size}. The connection dropped; continuing from here", now.progress)

        try:
            for name, file in source.files.items():
                if not have:
                    report(0)
                await fetch(file, folder / name, report, self._pause, self._tries, trouble)
                done += file.size
            from .onnx_model import OnnxClassifier

            setattr(self.scorer, source.slot, await asyncio.to_thread(OnnxClassifier, folder))
        except (OSError, ValueError) as error:
            log.warning("news.model_not_ready", model=source.name, error=str(error))
            self._set(source.name, "failed", str(error))
            return False
        self._set(source.name, "ready")
        await on_ready()
        await self._measure(source.name)
        return True

    async def _measure(self, name: str) -> None:
        if any(a.model == name for a in self.accuracy):
            return
        self.accuracy += await asyncio.to_thread(self._evaluate, name)
        if self.accuracy:
            (self.folder / "accuracy.json").write_bytes(ACCURACY.dump_json(self.accuracy))

    def _evaluate(self, name: str) -> list[Accuracy]:
        kind = "social" if name == "twitter-roberta" else "news"
        # A private scorer: this must not fill the live cache or switch models halfway.
        slot = next((m.slot for m in self.models if m.name == name), "small")
        alone = Scorer(**{slot: getattr(self.scorer, slot)})
        results = []
        valid = self.folder / "valid.csv"
        if valid.exists():
            rows = _rows(valid)
            random.Random(1).shuffle(rows)
            tweets = [Example(kind, TONES[label], text) for text, label in rows[:SAMPLE]]
            results.append(evaluate(alone, name, kind, "us-tweets", tweets))
        own = [e for e in indian_examples() if e.kind == kind or name == "small"]
        results.append(evaluate(alone, name, kind, "indian-examples", own))
        return [r for r in results if r]
