"""Spaced repetition: the SM-2 schedule (the one Anki grew from), with a short relearning step.

Grades: 1 Again (forgot), 2 Hard, 3 Good, 4 Easy. A card you forget comes back in ten minutes;
one you know comes back after 1, then about 6 days, then the last gap times its ease (about 2.5),
so a well-known card is seen a handful of times a year instead of every night.
"""
from __future__ import annotations

from dataclasses import dataclass

DAY = 86400.0
RELEARN = 600.0       # an Again comes back in ten minutes
MIN_EASE, MAX_EASE = 1.3, 3.0
MATURE_DAYS = 21      # a card is "mature" once its gap reaches three weeks


@dataclass
class State:
    reps: int = 0           # successful reviews in a row
    interval: float = 0.0   # days until the next review
    ease: float = 2.5
    due: float = 0.0        # unix time
    lapses: int = 0
    last_grade: int = 0


def review(s: State, grade: int, now: float) -> State:
    if grade not in (1, 2, 3, 4):
        raise ValueError("grade is 1 (again), 2 (hard), 3 (good) or 4 (easy)")
    if grade == 1:
        return State(reps=0, interval=0.0, ease=max(MIN_EASE, s.ease - 0.2), due=now + RELEARN, lapses=s.lapses + (1 if s.reps else 0), last_grade=1)
    if s.reps == 0:
        interval = {2: 1.0, 3: 1.0, 4: 4.0}[grade]
    elif s.reps == 1:
        interval = {2: 3.0, 3: 6.0, 4: 8.0}[grade]
    else:
        factor = {2: 1.2, 3: s.ease, 4: s.ease * 1.3}[grade]
        interval = max(s.interval + 1, round(s.interval * factor, 1))
    ease = min(MAX_EASE, max(MIN_EASE, s.ease + {2: -0.15, 3: 0.0, 4: 0.15}[grade]))
    return State(reps=s.reps + 1, interval=interval, ease=round(ease, 3), due=now + interval * DAY, lapses=s.lapses, last_grade=grade)


def strength(s: State) -> float:
    """0 (new or forgotten) to 1 (mature): how well a card is known, for progress bars."""
    if s.reps == 0:
        return 0.0
    return round(min(1.0, s.interval / MATURE_DAYS), 3)
