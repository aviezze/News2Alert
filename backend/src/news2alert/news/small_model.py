"""A small, fast classifier: TF-IDF features and logistic regression, in plain numpy."""

import re
from pathlib import Path

import numpy as np

# The training labels are 0 bearish, 1 bullish, 2 neutral. Results are always bullish, bearish, neutral.
ORDER = [1, 0, 2]


def _features(text: str) -> list[str]:
    text = re.sub(r"https?://\S+|[@$#]\w+", " ", text.lower())
    words = ["0" if w[0].isdigit() else w for w in re.findall(r"[a-z]+|\d[\d.,]*", text)]
    return words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]


class SmallModel:
    def __init__(self, vocabulary: list[str], idf: np.ndarray, weights: np.ndarray, bias: np.ndarray):
        self._index = {word: i for i, word in enumerate(vocabulary)}
        self._idf, self._weights, self._bias = idf, weights, bias

    def _rows(self, texts: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Row, column and value of every non-zero feature, each text scaled to length one."""
        rows, columns, values = [], [], []
        for row, text in enumerate(texts):
            counts: dict[int, int] = {}
            for feature in _features(text):
                if (column := self._index.get(feature)) is not None:
                    counts[column] = counts.get(column, 0) + 1
            if counts:
                cols = np.fromiter(counts, int)
                vals = (1 + np.log(np.fromiter(counts.values(), float))) * self._idf[cols]
                rows.append(np.full(len(cols), row))
                columns.append(cols)
                values.append(vals / np.linalg.norm(vals))
        if not rows:
            return np.empty(0, int), np.empty(0, int), np.empty(0)
        return np.concatenate(rows), np.concatenate(columns), np.concatenate(values)

    @classmethod
    def train(cls, texts: list[str], labels: np.ndarray, steps: int = 300, rate: float = 0.1, penalty: float = 1e-5):
        seen: dict[str, int] = {}
        for text in texts:
            for feature in set(_features(text)):
                seen[feature] = seen.get(feature, 0) + 1
        vocabulary = sorted(f for f, n in seen.items() if n >= 2)
        idf = np.log((1 + len(texts)) / (1 + np.array([seen[f] for f in vocabulary]))) + 1
        model = cls(vocabulary, idf, np.zeros((len(vocabulary), 3)), np.zeros(3))
        rows, columns, values = model._rows(texts)
        target = np.eye(3)[labels]
        weight = target / np.sqrt(target.mean(axis=0))  # rarer classes count for more
        moment = [np.zeros_like(model._weights), np.zeros(3)]
        spread = [np.zeros_like(model._weights), np.zeros(3)]
        for step in range(1, steps + 1):
            error = (model._softmax(rows, columns, values, len(texts)) - target) * weight.sum(axis=1, keepdims=True)
            error /= len(texts)
            slope = np.stack([np.bincount(columns, values * error[rows, k], len(vocabulary)) for k in range(3)], axis=1)
            for i, (param, grad) in enumerate(
                ((model._weights, slope + penalty * model._weights), (model._bias, error.sum(axis=0)))
            ):
                moment[i] = 0.9 * moment[i] + 0.1 * grad
                spread[i] = 0.999 * spread[i] + 0.001 * grad**2
                param -= rate * (moment[i] / (1 - 0.9**step)) / (np.sqrt(spread[i] / (1 - 0.999**step)) + 1e-8)
        return model

    def _softmax(self, rows, columns, values, count: int) -> np.ndarray:
        logits = np.stack([np.bincount(rows, values * self._weights[columns, k], count) for k in range(3)], axis=1)
        logits = logits + self._bias
        shifted = np.exp(logits - logits.max(axis=1, keepdims=True))
        return shifted / shifted.sum(axis=1, keepdims=True)

    def predict(self, texts: list[str]) -> np.ndarray:
        return self._softmax(*self._rows(texts), len(texts))[:, ORDER]

    def save(self, path: Path) -> None:
        temporary = path.with_suffix(".tmp.npz")
        np.savez_compressed(
            temporary, words=np.array(list(self._index)), idf=self._idf, weights=self._weights, bias=self._bias
        )
        temporary.replace(path)

    @classmethod
    def load(cls, path: Path) -> "SmallModel":
        with np.load(path, allow_pickle=False) as data:
            return cls([str(w) for w in data["words"]], data["idf"], data["weights"], data["bias"])
