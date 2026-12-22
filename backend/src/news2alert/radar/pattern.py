"""Two models that learn what two hours of trading usually look like, and say how rare the latest two are.

An Isolation Forest finds points that are easy to separate from the rest. The second one squeezes each window
into a few numbers, rebuilds it, and measures the error: a linear autoencoder. An LSTM could do that step too, but
it needs PyTorch (about 900 MB). This form trains in seconds.
"""

import numpy as np

WINDOW = 8  # quarter-hours
KEPT = 5  # numbers each window is squeezed into
ENOUGH = 500
MOST = 40_000


def windows(moves: np.ndarray, volumes: np.ndarray) -> np.ndarray:
    """Every run of WINDOW quarter-hours within each day. Both inputs: one row per day, scaled to what is usual."""
    both = np.stack([moves, volumes], axis=-1)
    return np.concatenate([both[:, i : i + WINDOW] for i in range(both.shape[1] - WINDOW + 1)])


class PatternModel:
    def __init__(self, middle, spread, parts, forest, forest_marks, error_marks):
        self._middle, self._spread, self._parts = middle, spread, parts
        self._forest, self._forest_marks, self._error_marks = forest, forest_marks, error_marks

    @classmethod
    def train(cls, seen: np.ndarray) -> "PatternModel | None":
        """`seen` must be in time order: the last fifth is only used to learn which scores are rare."""
        flat = seen.reshape(len(seen), -1)
        flat = flat[np.isfinite(flat).all(axis=1)]
        if len(flat) < ENOUGH:
            return None
        cut = int(len(flat) * 0.8)
        early, late = flat[:cut], flat[cut:]
        early = early[:: max(1, len(early) // MOST)]
        middle, spread = np.median(early, axis=0), early.std(axis=0) + 1e-9
        scaled = np.clip((early - middle) / spread, -10, 10)
        parts = np.linalg.svd(scaled, full_matrices=False)[2][:KEPT]
        from sklearn.ensemble import IsolationForest

        forest = IsolationForest(n_estimators=100, max_samples=512, random_state=0).fit(scaled)
        model = cls(middle, spread, parts, forest, None, None)
        forest_scores, errors = model._scores(late)
        model._forest_marks, model._error_marks = np.sort(forest_scores), np.sort(errors)
        return model

    def _scores(self, flat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        scaled = np.clip((flat - self._middle) / self._spread, -10, 10)
        rebuilt = scaled @ self._parts.T @ self._parts
        return -self._forest.score_samples(scaled), ((scaled - rebuilt) ** 2).mean(axis=1)

    def rarity(self, window: np.ndarray) -> float | None:
        """0 to 1: the share of past windows that were more ordinary, averaged over the two models."""
        flat = window.reshape(1, -1)
        if not np.isfinite(flat).all():
            return None
        ranks = [
            np.searchsorted(marks, score[0]) / len(marks)
            for score, marks in zip(self._scores(flat), (self._forest_marks, self._error_marks), strict=True)
        ]
        return float(np.mean(ranks))
