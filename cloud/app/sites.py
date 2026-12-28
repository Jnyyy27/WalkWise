"""The crossings shown on the dashboard.

Crossing 1 is real. Crossing 2 is simulated: it has no hardware yet and only shows how the
dashboard compares two places. Its records are kept in memory, never in the SQLite file.

To make Crossing 2 real: let its laptop send to walkwise/crossing2/..., set CLOUD_MQTT_TOPIC to
walkwise/+/#, and replace SimulatedSite with Site below. The database already stores a
crossing_id with every record.
"""
from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any

from .database import Database
from .demo import COMPANIONS, _poisson, _walking_speed, timing
from .history import HOUR_S, MALAYSIA, midnight
from .insights import get_today
from .live_state import LiveState

RECORDS_DAY = date(2026, 12, 27)       # the day of the first real test at Crossing 1
# (time, walking speed of each person in m/s, how many of them came late); None = not measured
RECORDS = (
    ("08:12", (1.31, 1.24), 0),
    ("08:47", (0.92, 1.18, 1.27), 0),
    ("10:20", (0.78,), 0),
    ("12:31", (1.35, 1.29, 1.22, 1.41), 1),
    ("13:05", (1.26, None), 0),
    ("15:44", (0.71, 1.08), 0),
    ("17:06", (1.28, 1.33, 1.21, 1.37), 0),
    ("17:21", (0.96, 1.25, 1.30, 1.19, 1.34), 1),
    ("17:48", (1.32, 1.23, 1.45), 0),
    ("18:30", (1.27, 1.38), 0),
)


def simulated_records() -> list[dict[str, Any]]:
    events = []
    for number, (clock, speeds, late) in enumerate(RECORDS, 1):
        hours, minutes = map(int, clock.split(":"))
        result = timing(list(speeds))
        planned = timing(list(speeds[:len(speeds) - late]))["total_s"]
        events.append({
            "ts": midnight(RECORDS_DAY) + hours * HOUR_S + minutes * 60 + 7 * number % 60,
            "mode": "camera", "crossing": number, "request_source": "auto", "wait_s": 4.0,
            **result, "predicted_arrivals": 0, "late_arrivals": late,
            "extended_s": round(result["total_s"] - planned, 2), "planned_total_s": planned})
    return events


# The live demo of Crossing 2, in seconds
REQUEST_S = 14                         # from the request to WALK, including:
VEHICLE_AMBER_S, ALL_RED_S = 3, 1
MAX_GROUP = 6
DEMO_TODAY = {"crossings": 20, "people": 68}       # shown all day; playing does not change it


def quiet_time(hour: int) -> tuple[int, int]:
    """Shortest and longest time without a crossing request."""
    if hour < 6 or hour == 23:
        return 300, 900
    return (60, 120) if hour in (7, 8, 12, 13, 17, 18) else (90, 180)


@lru_cache(maxsize=4)
def simulated_day(day: date) -> list[dict[str, Any]]:
    """Every crossing of the live demo on one day. The same date always gives the same day."""
    rng = random.Random(f"crossing2 {day}")
    at, day_end, crossings = midnight(day), midnight(day + timedelta(days=1)), []
    while True:
        hour = int((at - midnight(day)) // HOUR_S)
        request_at = at + rng.randint(*quiet_time(hour))
        people = min(1 + _poisson(rng, COMPANIONS), MAX_GROUP)
        times = timing([_walking_speed(rng, hour) for _ in range(people)])
        walk_at = request_at + REQUEST_S
        at = walk_at + times["total_s"]
        if at >= day_end:
            return crossings
        crossings.append({"request_at": request_at, "walk_at": walk_at, "end_at": at,
                          "ts": walk_at + times["walk_s"], "mode": "camera",      # as in edge/
                          **{k: times[k] for k in ("pedestrian_count", "clearance_s", "total_s",
                                                   "baseline_total_s")}})


class Site:
    simulated = False

    def __init__(self, crossing_id: str, name: str, db: Database, live: LiveState) -> None:
        self.id, self.name, self.db, self._live = crossing_id, name, db, live

    def snapshot(self, now: float) -> dict[str, Any]:
        return self._live.snapshot(self.id, now)

    def last_seen(self, now: float) -> dict[str, Any]:
        """When each part last sent a heartbeat, also before this program started."""
        return {part: at or self.db.last_seen(self.id, part)
                for part, at in self._live.last_seen(self.id).items()}

    def activity(self, now: float) -> dict[str, Any]:
        """Today's totals and the newest crossing, for the live page."""
        return get_today(self.db, self.id, datetime.fromtimestamp(now, MALAYSIA).date())


class SimulatedSite(Site):
    """A live demo: plays the crossings of simulated_day(). They are not records: the database
    only holds the ten in RECORDS, which the other pages show."""
    simulated = True

    def __init__(self, crossing_id: str, name: str) -> None:
        super().__init__(crossing_id, name, Database(":memory:"), LiveState())
        self.db.add_demo_events(crossing_id, simulated_records())

    def last_seen(self, now: float) -> dict[str, Any]:
        return dict.fromkeys(("controller", "camera", "device"), float(math.floor(now)))

    def activity(self, now: float) -> dict[str, Any]:
        today = datetime.fromtimestamp(now, MALAYSIA).date()
        done = [c for c in simulated_day(today) if c["ts"] <= now]
        last = done[-1] if done else simulated_day(today - timedelta(days=1))[-1]
        return {**DEMO_TODAY, "last": last}

    def snapshot(self, now: float) -> dict[str, Any]:
        second = math.floor(now)               # like the laptop: a message every second
        day = simulated_day(datetime.fromtimestamp(now, MALAYSIA).date())
        c = next((c for c in day if c["request_at"] <= second < c["end_at"]), None)
        state, vehicle, countdown, walk_in = "DONT_WALK", "GREEN", None, None
        if c and second < c["walk_at"]:
            walk_in = c["walk_at"] - second
            vehicle = ("RED" if walk_in <= ALL_RED_S
                       else "AMBER" if walk_in <= ALL_RED_S + VEHICLE_AMBER_S else "GREEN")
        elif c:
            state = "WALK" if second < c["ts"] else "CLEARANCE"
            vehicle, countdown = "RED", round(c["end_at"] - second, 1)
        light = {"DONT_WALK": "RED", "WALK": "GREEN", "CLEARANCE": "GREEN_FLASHING"}[state]
        signal = {
            "seq": second, "state": state, "signal": light, "vehicle": vehicle,
            "remaining_s": None, "countdown_s": countdown,
            "clearance_s": c and c["clearance_s"], "request_pending": c is not None,
            "walk_in_s": walk_in, "mode": "camera"}
        device = {"online": True, "signal": light, "link": "ok", "mode": "camera",
                  "rssi": -63, "uptime_s": second % 86_400, "ip": None}
        return {"crossing_id": self.id, "signal": signal, "signal_at": float(second),
                "signal_age_s": now - second, "controller_online": True, "device": device,
                "device_at": float(second), "device_age_s": now - second,
                "device_online": True}
