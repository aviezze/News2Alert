"""What the pages show: signals for a risk profile, how past ones turned out, and the backtest."""

from datetime import date, timedelta

import numpy as np

from . import backtest
from .engine import STOP, TARGET, USUAL, Weights, act, price_points
from .forecast import AHEAD
from .models import Call, History, Result, Signal, SignalBoard, Signals, Study

SIDE = {"BUY": 1, "ACCUMULATE": 1, "REDUCE": -1, "SELL": -1}
MOST_CALLS = 60


def show(board: SignalBoard | None, profile: str) -> Signals:
    if board is None:
        return Signals(status=None, profile=profile, items=[])
    items = []
    for s in board.items:
        action = act(s.score, profile, s.unusual)
        buying = SIDE.get(action) == 1
        items.append(
            Signal(
                symbol=s.symbol, action=action, score=s.score, price=s.price, reasons=s.reasons,
                stop=round(s.price - STOP * s.atr, 2) if buying else None,
                target=round(s.price + TARGET * s.atr, 2) if buying else None,
                odds=board.status.odds.get(profile, {}).get(action),
            )
        )  # fmt: skip
    return Signals(status=board.status, profile=profile, items=sorted(items, key=lambda i: -i.score))


def _scores(study: Study, weights: Weights = USUAL) -> np.ndarray:
    import pandas as pd

    return price_points(pd.DataFrame(study.parts), weights).sum(axis=1).to_numpy()


def history(study: Study, live: dict[date, tuple[float, int]], profile: str) -> History:
    """The past year. A signal that stands for days counts once every five trading days, so weeks do not overlap."""
    scores = _scores(study)
    first = max(0, len(study.days) - 250)
    calls: list[Call] = []
    free, before = first, None
    for i in range(first, len(study.days)):
        kept = live.get(study.days[i])
        action = act(kept[0], profile, kept[1]) if kept else act(scores[i], profile)
        if action not in SIDE or (action == before and i < free):
            before = action
            continue
        before, free = action, i + AHEAD
        later = None if i + AHEAD >= len(study.days) else 100 * (study.closes[i + AHEAD] / study.closes[i] - 1)
        calls.append(
            Call(
                day=study.days[i], action=action, price=study.closes[i], live=kept is not None,
                later=None if later is None else round(later, 1), right=None if later is None else later * SIDE[action] > 0,
            )
        )  # fmt: skip
    judged = [c for c in calls if c.right is not None]
    return History(calls=calls[::-1][:MOST_CALLS], right=sum(c.right for c in judged), judged=len(judged))


def test(study: Study, years: int, weights: Weights, profile: str) -> Result:
    start = study.days[-1] - timedelta(days=365 * years)
    first = next(i for i, d in enumerate(study.days) if d >= start)
    return backtest.run(
        study.days[first:], np.array(study.opens[first:]), np.array(study.closes[first:]),
        _scores(study, weights)[first:], profile,
    )  # fmt: skip
