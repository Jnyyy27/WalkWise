"""Simulated crossings, to show what the dashboard looks like after a long time in use.

They are kept in a separate database in memory, so they can never mix with real records.
The people and their walking speeds are invented; the signal follows the same timing rules as
the real controller. Each date always gives the same crossings.
"""
from __future__ import annotations

import math
import random
import threading
from datetime import date, datetime, timedelta
from typing import Any, Iterator

from .database import Database
from .history import HOUR_S, MALAYSIA, midnight

# The same values as edge/config.py (checked by tests/test_demo.py)
CROSSING_LENGTH_M = 4.0
WALK_START_S = 4.0
CLEARANCE_BUFFER_S = 1.0
MIN_CLEARANCE_S = 3.0
MAX_CLEARANCE_S = 30.0
UNKNOWN_SPEED_MPS = 0.9
BASELINE_SPEED_MPS = 1.2
MIN_VEHICLE_GREEN_S = 30.0
FALLBACK_DONT_WALK_S = 30.0
VEHICLE_STOP_S = 4.0           # amber + all-red

# Invented: groups arriving in each hour of the day, from midnight
WORKDAY = (0.2, 0.1, 0.1, 0.1, 0.2, 1, 4, 16, 10, 4, 3, 4,
           10, 7, 4, 4, 7, 24, 12, 5, 3, 2, 1, 0.5)
WEEKEND = (0.3, 0.2, 0.1, 0.1, 0.1, 0.5, 1, 2, 4, 6, 8, 8,
           6, 5, 4, 5, 7, 9, 10, 8, 6, 4, 2, 1)
COMPANIONS = 0.9               # average number of extra people in a group
WEEKDAY_FACTOR = (1.0, 0.97, 1.0, 1.03, 1.12, 1.0, 0.82)           # Monday first
MONTH_FACTOR = (0.95, 0.85, 1.05, 1.08, 1.05, 0.98, 0.88, 0.85, 1.0, 1.1, 1.08, 0.9)
GROWTH_PER_YEAR = 1.08
OUTAGE_CHANCE = 0.04           # part of the days on which the camera fails for a while


def _poisson(rng: random.Random, mean: float) -> int:
    limit, product, n = math.exp(-mean), rng.random(), 0
    while product > limit:
        product *= rng.random()
        n += 1
    return n


def _walking_speed(rng: random.Random, hour: int) -> float | None:
    if rng.random() < 0.06:
        return None            # not measured
    older = 0.32 if 8 <= hour <= 11 else 0.12       # e.g. going to the market or clinic
    mean, spread = (0.78, 0.13) if rng.random() < older else (1.28, 0.16)
    return round(max(0.3, rng.gauss(mean, spread)), 3)


def timing(speeds: list[float | None]) -> dict[str, Any]:
    """The calculation of edge/crossing_timing.py."""
    def seconds(speed: float) -> float:
        return CROSSING_LENGTH_M / speed + CLEARANCE_BUFFER_S

    slowest = min((s or UNKNOWN_SPEED_MPS for s in speeds), default=UNKNOWN_SPEED_MPS)
    clearance = min(max(seconds(slowest), MIN_CLEARANCE_S), MAX_CLEARANCE_S)
    return {
        "pedestrian_count": len(speeds),
        "unmeasured_count": speeds.count(None),
        "speeds_mps": speeds,
        "slowest_speed_mps": slowest,
        "slowest_id": None,
        "slowest_measured": slowest in speeds,
        "walk_s": WALK_START_S,
        "clearance_s": round(clearance, 2),
        "total_s": round(WALK_START_S + clearance, 2),
        "baseline_total_s": round(WALK_START_S + seconds(BASELINE_SPEED_MPS), 2),
        "capped": seconds(slowest) > MAX_CLEARANCE_S,
    }


def crossings_of(day: date) -> Iterator[dict[str, Any]]:
    """The crossings of one day, in the format the laptop sends."""
    rng = random.Random(f"walkwise {day}")
    day_start = midnight(day)
    arrivals = WEEKEND if day.weekday() >= 5 else WORKDAY
    busy = (WEEKDAY_FACTOR[day.weekday()] * MONTH_FACTOR[day.month - 1]
            * GROWTH_PER_YEAR ** (day.year - 2026) * rng.lognormvariate(0, 0.12))
    outage = (0.0, 0.0)
    if rng.random() < OUTAGE_CHANCE:
        begin = rng.uniform(7, 20) * HOUR_S
        outage = (begin, begin + rng.uniform(0.3, 1.5) * HOUR_S)

    now, red_since, number = 0.0, -math.inf, 0
    while True:
        fallback = outage[0] <= now < outage[1]
        if fallback:           # nobody can be detected: a crossing after every 30 s of red
            requested = max(now, red_since + FALLBACK_DONT_WALK_S)
        else:                  # small steps, because the number of people changes hourly
            requested = now
            while requested < 24 * HOUR_S:
                per_second = arrivals[int(requested // HOUR_S)] * busy / HOUR_S
                gap = rng.expovariate(per_second)
                if gap < 600:
                    requested += gap
                    break
                requested += 600
            if now < outage[0] <= requested:
                now = outage[0]
                continue
        if requested >= 24 * HOUR_S - 60:
            return
        walk = max(requested, red_since + MIN_VEHICLE_GREEN_S) + VEHICLE_STOP_S
        hour = int(requested // HOUR_S)

        speeds, late = [], 0
        if not fallback:
            companions = _poisson(rng, COMPANIONS)
            joining = _poisson(rng, arrivals[hour] * busy / HOUR_S * (walk - requested))
            speeds = [_walking_speed(rng, hour) for _ in range(1 + companions + joining)]
            late = _poisson(rng, arrivals[hour] * busy / HOUR_S * WALK_START_S)
        result = timing(speeds)
        planned = result["total_s"]
        if late:
            speeds += [_walking_speed(rng, hour) for _ in range(late)]
            result = timing(speeds)
        number += 1
        sent = walk + WALK_START_S       # when the flashing green starts
        yield {
            "ts": round(day_start + sent, 3),
            "mode": "fallback" if fallback else "camera",
            "crossing": number,
            "request_source": "fixed-time" if fallback else "auto",
            "wait_s": round(walk - requested, 1),
            **result,
            "predicted_arrivals": 0,
            "late_arrivals": late,
            "extended_s": round(result["total_s"] - planned, 2),
            "planned_total_s": planned,
        }
        now, red_since = sent, walk + result["total_s"]


class DemoData:
    """The demo database. Dates are added when they are first needed: a year takes seconds."""

    def __init__(self, crossing_id: str) -> None:
        self._crossing_id = crossing_id
        self._lock = threading.Lock()
        self._db: Database | None = None
        self._first = date.max     # everything from here ...
        self._until = 0.0          # ... to here has been added

    def database(self, first: date, now: float) -> Database:
        """The database with every simulated crossing from 'first' until now."""
        today = datetime.fromtimestamp(now, MALAYSIA).date()
        first = max(first, date(today.year - 3, 1, 1))      # the demo goes back 3 years
        with self._lock:
            if self._db is None:
                self._db = Database(":memory:")
                self._first, self._until = today, midnight(today)
            self._add(first, self._first, now)
            self._first = min(first, self._first)
            newest = datetime.fromtimestamp(self._until, MALAYSIA).date()
            self._add(newest, today + timedelta(days=1), now, after=self._until)
            self._until = max(self._until, now)
            return self._db

    def _add(self, day: date, end: date, now: float, after: float = 0.0) -> None:
        events = []
        while day < end:
            events += [e for e in crossings_of(day) if after < e["ts"] <= now]
            day += timedelta(days=1)
        self._db.add_demo_events(self._crossing_id, events)
