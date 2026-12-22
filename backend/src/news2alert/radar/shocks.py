"""Turns readings into alerts: how serious, when it began, and when it is over."""

from datetime import datetime, timedelta
from enum import StrEnum
from typing import NamedTuple

from .price import Reading, Signal

CALM_BELOW = 14
CALM_FOR = timedelta(minutes=30)


class Severity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


# On 510 real days (June 2024 to October 2026, 33 shares), price and volume alone reached these about
# 2.0, 0.9, 0.3 and 0.1 times a day per 50 shares.
STEPS = ((75, Severity.CRITICAL), (60, Severity.HIGH), (40, Severity.MEDIUM), (25, Severity.LOW))
RANK = {level: i for i, (_, level) in enumerate(reversed(STEPS))}


class Assessment(NamedTuple):
    score: float
    direction: int
    move: float
    reasons: tuple[str, ...]


class Episode(NamedTuple):
    started_at: datetime
    peak_at: datetime
    ended_at: datetime | None
    severity: Severity
    direction: int
    peak: Assessment
    latest: Assessment


def severity(score: float) -> Severity | None:
    return next((level for least, level in STEPS if score >= least), None)


def assess(price: Reading, news: list[Signal]) -> Assessment:
    signals = [*price.signals, *news]
    direction = price.direction or next((s.direction for s in news if s.direction), 0)
    return Assessment(
        score=round(min(100.0, price.points + sum(s.points for s in news)), 1),
        direction=direction,
        move=price.move,
        reasons=tuple(s.text for s in sorted(signals, key=lambda s: -s.points)),
    )


def episodes(steps: list[tuple[datetime, Assessment]]) -> list[Episode]:
    """One entry per event. It stays the same event until half an hour of calm, or until the direction turns."""
    found: list[Episode] = []
    calm_since: datetime | None = None
    for at, now in steps:
        level = severity(now.score)
        current = found[-1] if found and found[-1].ended_at is None else None
        if current is None:
            if level:
                found.append(Episode(at, at, None, level, now.direction, now, now))
                calm_since = None
            continue
        if level and now.direction and current.direction and now.direction != current.direction:
            found[-1] = current._replace(ended_at=at)
            found.append(Episode(at, at, None, level, now.direction, now, now))
            calm_since = None
            continue
        if now.score < CALM_BELOW:
            calm_since = calm_since or at
            if at - calm_since >= CALM_FOR:
                found[-1] = current._replace(ended_at=at, latest=now)
                calm_since = None
                continue
        else:
            calm_since = None
        if now.score > current.peak.score:
            current = current._replace(peak=now, peak_at=at, severity=severity(now.score))
        found[-1] = current._replace(latest=now)
    return found
