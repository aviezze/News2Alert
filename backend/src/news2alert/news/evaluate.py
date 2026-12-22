"""Measures how often each model is right. The numbers are shown on the Data sources page as they come out."""

import csv
from importlib.resources import files
from typing import NamedTuple

from .models import Accuracy, Tone
from .scoring import Scorer


class Example(NamedTuple):
    kind: str
    tone: str
    text: str


class Measure(NamedTuple):
    accuracy: float
    macro_f1: float


def indian_examples() -> list[Example]:
    """Written by hand for this project, because the public test sets hold no Indian or Hinglish text."""
    text = files("news2alert.news").joinpath("indian_examples.csv").read_text("utf-8")
    return [Example(r["kind"], r["tone"], r["text"]) for r in csv.DictReader(text.splitlines())]


def measure(truth: list[str], guess: list[str]) -> Measure:
    pairs = list(zip(truth, guess, strict=True))
    f1 = []
    for tone in (Tone.BULLISH, Tone.BEARISH, Tone.NEUTRAL):  # all that these models know
        right = sum(t == g == tone for t, g in pairs)
        total = sum(t == tone for t, _ in pairs) + sum(g == tone for _, g in pairs)
        f1.append(2 * right / total if total else 0.0)
    return Measure(sum(t == g for t, g in pairs) / len(pairs), sum(f1) / len(f1))


def evaluate(scorer: Scorer, model: str, kind: str, test_set: str, examples: list[Example]) -> Accuracy | None:
    if scorer.best(kind) != model or not examples:
        return None
    guess = [s.tone for s in scorer.score([(kind, e.text) for e in examples])]
    accuracy, macro_f1 = measure([e.tone for e in examples], guess)
    return Accuracy(model=model, test_set=test_set, items=len(examples), accuracy=accuracy, macro_f1=macro_f1)
