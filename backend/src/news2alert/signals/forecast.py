"""A LightGBM forecast of the next week, always judged on years it had not seen."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, NamedTuple

import numpy as np

from .. import turns
from .indicators import ENOUGH, NAMES

if TYPE_CHECKING:
    import lightgbm as lgb
    import pandas as pd

AHEAD = 5  # trading days
FIRST_YEARS = 3  # learned from before the first forecast
FEATURES = list(NAMES)
THREADS = int(os.environ.get("OMP_NUM_THREADS", 2))  # more than the server has only wastes its time
SETTINGS = dict(
    objective="huber", alpha=2.0, learning_rate=0.03, num_leaves=15, min_child_samples=400, subsample=0.7,
    subsample_freq=1, colsample_bytree=0.5, reg_lambda=20, n_estimators=200, verbose=-1, n_jobs=THREADS, seed=1,
)  # fmt: skip


class Metrics(NamedTuple):
    first_year: int
    last_year: int
    forecasts: int
    right: float  # share of weeks whose direction it got right
    always_up: float  # the same for someone who always says "up"
    error: float  # average miss, in percent
    error_no_change: float  # the same for someone who always says "no change"


def table(measures: dict[str, pd.DataFrame], closes: dict[str, pd.Series]) -> pd.DataFrame:
    import pandas as pd

    rows = []
    for symbol, f in measures.items():
        part = f.iloc[ENOUGH - 1 :].copy()
        part["symbol"], part["day"] = symbol, part.index
        part["later"] = np.log(closes[symbol].shift(-AHEAD) / closes[symbol]).reindex(part.index)
        rows.append(part)
    return pd.concat(rows, ignore_index=True)


def fit(rows: pd.DataFrame) -> lgb.LGBMRegressor:
    import lightgbm as lgb

    rows = rows.dropna(subset=["later"])
    aim = rows["later"] / rows["atr"] / np.sqrt(AHEAD)
    return lgb.LGBMRegressor(**SETTINGS).fit(rows[FEATURES], aim, callbacks=[lambda _: turns.after_pages()])


def walk_forward(rows: pd.DataFrame) -> tuple[pd.Series, Metrics | None]:
    """For each year, a model that learned only from the years before it. Returns forecasts by row, in usual swings."""
    import pandas as pd

    days = np.sort(rows["day"].unique())
    out = pd.Series(np.nan, index=rows.index)
    years = sorted(rows["day"].dt.year.unique())
    for year in years[FIRST_YEARS:]:
        start = np.searchsorted(days, np.datetime64(f"{year}-01-01"))
        if start <= AHEAD:
            continue
        # The last week before the year is left out: its outcome lies inside the year.
        past = rows[rows["day"] < days[start - AHEAD]]
        test = rows["day"].dt.year == year
        out[test] = fit(past).predict(rows.loc[test, FEATURES])
    seen = out.notna() & rows["later"].notna() & (rows["later"] != 0)
    if not seen.any():
        return out, None
    said, later = out[seen], rows.loc[seen, "later"]
    size = said * rows.loc[seen, "atr"] * np.sqrt(AHEAD)
    spans = rows.loc[seen, "day"].dt.year
    return out, Metrics(
        int(spans.min()), int(spans.max()), int(seen.sum()), float(((said > 0) == (later > 0)).mean()),
        float((later > 0).mean()), float(100 * (later - size).abs().mean()), float(100 * later.abs().mean()),
    )  # fmt: skip


def leaning(model: lgb.LGBMRegressor, row: pd.DataFrame, most: int = 2) -> list[str]:
    """What moved this forecast most, by SHAP value, in the direction of the forecast."""
    shares = model.predict(row[FEATURES], pred_contrib=True)[0]
    sign = np.sign(shares.sum()) or 1
    order = np.argsort(-sign * shares[:-1])
    return [NAMES[FEATURES[i]] for i in order[:most] if sign * shares[i] > 0]
