"""Replay files: one trading day of minute bars.

`recorded` packs come from a real session. `simulated` packs are random walks: every stock starts at
exactly 1,000 and every index at 10,000, so nobody can mistake them for real prices.
"""

import gzip
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import AwareDatetime, BaseModel

from ..market.clock import IST
from ..market.universe import instruments
from ..models import Bar, Quality

SIMULATED_DAY = datetime(2026, 12, 18, 9, 15, tzinfo=IST)
MINUTES = 375
CRASH = ("INFY", 90, 12, 0.075)  # share, minute, length, size


class Headline(BaseModel):
    title: str
    url: str | None = None
    label: str
    published_at: AwareDatetime
    symbol: str


class PackPast(BaseModel):
    """What was usual before the recorded day: closes, and percent moves and volumes per quarter-hour of each day."""

    closes: list[float]
    moves: list[list[float | None]]
    volumes: list[list[float | None]]


class Pack(BaseModel):
    kind: Literal["recorded", "simulated"]
    label: str
    prev_close: dict[str, float]
    bars: list[Bar]
    headlines: list[Headline] = []
    past: dict[str, PackPast] = {}


def simulate(symbols: list[str], seed: int = 7) -> Pack:
    rng = np.random.default_rng(seed)
    info = {i.symbol: i for i in instruments()}
    market = rng.normal(0, 0.00025, MINUTES)
    sectors = {s: rng.normal(0, 0.00025, MINUTES) for s in sorted({info[x].sector for x in symbols})}
    # Trading is busiest near the open and the close.
    shape = 1 + 2.5 * np.linspace(-1, 1, MINUTES) ** 2

    bars, prev_close = [], {}
    for symbol in symbols:
        item = info[symbol]
        is_index = item.kind == "index"
        base = 15.0 if symbol == "INDIA VIX" else 10_000.0 if is_index else 1_000.0
        prev_close[symbol] = base
        own = rng.normal(0, 0.0001 if is_index else 0.0005, MINUTES)
        drift = (-6 if symbol == "INDIA VIX" else 1) * market + (0 if is_index else sectors[item.sector])
        closes = base * np.exp(np.cumsum(drift + own) + rng.normal(0, 0.001 if is_index else 0.004))
        crash = np.ones(MINUTES)
        if symbol == CRASH[0]:
            _, start, length, size = CRASH
            crash[start : start + length] = np.linspace(1, 1 - size, length)
            crash[start + length :] = 1 - size
        closes = closes * crash
        opens = np.concatenate([[closes[0] * (1 - own[0])], closes[:-1]])
        wick = np.abs(rng.normal(0, 0.0003, (2, MINUTES)))
        highs = np.maximum(opens, closes) * (1 + wick[0])
        lows = np.minimum(opens, closes) * (1 - wick[1])
        volumes = None if is_index else (rng.gamma(2, 4_000, MINUTES) * shape).astype(int)
        if symbol == CRASH[0]:
            volumes[CRASH[1] : CRASH[1] + 40] *= 8
        for i in range(MINUTES):
            o, h, lo, c = (round(float(x[i]), 2) for x in (opens, highs, lows, closes))
            bars.append(
                Bar(
                    symbol=symbol,
                    interval="1m",
                    ts=SIMULATED_DAY + timedelta(minutes=i),
                    open=o,
                    high=max(h, o, c),
                    low=min(lo, o, c),
                    close=c,
                    volume=None if volumes is None else int(volumes[i]),
                    source="simulated",
                    quality=Quality.DEMO,
                )
            )
    headlines = [
        Headline(
            title=f"Simulated: {info[s].name} profit misses estimates",
            label="Simulated news",
            published_at=SIMULATED_DAY + timedelta(minutes=CRASH[1] - 2),
            symbol=s,
        )
        for s in symbols
        if s == CRASH[0]
    ]
    return Pack(
        kind="simulated",
        label="Simulated prices, not real",
        prev_close=prev_close,
        bars=bars,
        headlines=headlines,
        past={s: _simulated_past(rng, info[s].kind == "index", shape) for s in symbols if s != "INDIA VIX"},
    )


def _simulated_past(rng, is_index: bool, shape: np.ndarray, days: int = 45) -> PackPast:
    step = 0.6 if is_index else 1.3  # percent a day, as in the simulated day itself
    quarters = 8_000 * shape.reshape(25, 15).sum(axis=1)
    return PackPast(
        closes=(1_000 * np.exp(np.cumsum(rng.normal(0, step / 100, days)))).tolist(),
        moves=rng.normal(0, step / 5, (days, 25)).tolist(),
        volumes=[[None if is_index else float(q) for q in quarters]] * days,
    )


def save(pack: Pack, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(gzip.compress(pack.model_dump_json().encode(), mtime=0))
    temp.replace(path)
    return path


def load(path: Path) -> Pack:
    return Pack.model_validate_json(gzip.decompress(path.read_bytes()))


def choose_pack(name: str, folder: Path, symbols: list[str]) -> Pack:
    if name == "simulated":
        return simulate(symbols)
    if name == "auto":
        recorded = sorted(p for p in folder.glob("*.json.gz") if not p.name.startswith("event-"))
        return load(recorded[-1]) if recorded else simulate(symbols)
    path = folder / f"{name}.json.gz"
    if not path.exists():
        raise FileNotFoundError(f"No recording called {name} in {folder}")
    return load(path)
