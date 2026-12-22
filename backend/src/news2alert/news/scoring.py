"""Decides bullish, bearish or neutral with the best model that is ready."""

import re
from collections import OrderedDict
from typing import Protocol

import numpy as np
import structlog

from .models import Sentiment
from .words import make, promo, slang, words_only

log = structlog.get_logger()

SLANG_SHARE = 0.6  # the models were never taught words like "tezi", so slang outweighs them
REMEMBER = 5000


class Classifier(Protocol):
    def predict(self, texts: list[str]) -> np.ndarray: ...


def _tweet(text: str) -> str:
    """The form Twitter-RoBERTa was trained on."""
    return re.sub(r"https?://\S+", "http", re.sub(r"(?<!\w)@\w[\w.]*", "@user", text))


class Scorer:
    def __init__(
        self,
        finbert: Classifier | None = None,
        roberta: Classifier | None = None,
        small: Classifier | None = None,
    ):
        self.finbert, self.roberta, self.small = finbert, roberta, small
        self._cache: OrderedDict[tuple[str, str], tuple[float, float, float]] = OrderedDict()

    def best(self, kind: str) -> str:
        """The name of the model that this kind of item gets now."""
        if kind == "social" and self.roberta:
            return "twitter-roberta"
        if kind != "social" and self.finbert:
            return "finbert"
        return "small" if self.small else "words"

    def score(self, items: list[tuple[str, str]]) -> list[Sentiment]:
        """items: (kind, text) pairs."""
        by_model: dict[str, list[str]] = {}
        for kind, text in items:
            by_model.setdefault(self.best(kind), []).append(text)
        for name, texts in by_model.items():
            self._predict(name, texts)
        results = []
        for kind, text in items:
            known = self._cache.get((self.best(kind), text))
            base = make(*known, self.best(kind)) if known else words_only(text)
            results.append(self._with_slang(base, text) if kind == "social" else base)
        while len(self._cache) > REMEMBER:
            self._cache.popitem(last=False)
        return results

    def _predict(self, name: str, texts: list[str]) -> None:
        model = {"finbert": self.finbert, "twitter-roberta": self.roberta, "small": self.small}.get(name)
        new = [t for t in dict.fromkeys(texts) if (name, t) not in self._cache]
        if model is None or not new:
            return
        try:
            rows = model.predict([_tweet(t) for t in new] if name == "twitter-roberta" else new)
        except Exception as error:  # a damaged model must not stop the news
            log.warning("news.model_failed", model=name, error=str(error))
            return
        for text, row in zip(new, rows, strict=True):
            self._cache[(name, text)] = tuple(float(x) for x in row)

    @staticmethod
    def _with_slang(base: Sentiment, text: str) -> Sentiment:
        reasons, lean = promo(text), slang(text)
        if lean is None:
            return base.model_copy(update={"promo": reasons})
        keep = 1 - SLANG_SHARE
        return make(
            keep * base.bullish + SLANG_SHARE * max(lean, 0),
            keep * base.bearish + SLANG_SHARE * max(-lean, 0),
            keep * base.neutral + SLANG_SHARE * (1 - abs(lean)),
            base.model,
            reasons,
        )
