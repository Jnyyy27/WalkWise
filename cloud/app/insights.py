"""Numbers and records of one crossing between two dates, for the dashboard pages."""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta
from typing import Any

from .database import Database
from .history import HOUR_S, MALAYSIA_OFFSET_S, midnight

DESIGN_SPEED_MPS = 1.2     # what fixed timing assumes (BASELINE_SPEED_MPS in edge/config.py)
SPEED_STEPS = 10           # speeds are counted in steps of 0.2 m/s; the last is "1.8+"
MAX_SHOWN = 40             # up to this many crossings, the page draws each one
MAX_RECORDS = 500
REAL = "mode IN ('camera', 'fallback')"    # anything else is a test (simulator, video)

COLUMNS = ("id, ts, mode, request_source, wait_s, walk_s, pedestrian_count, speeds_mps, "
           "slowest_speed_mps, slowest_measured, total_s, baseline_total_s, late_arrivals, "
           "extended_s")


def _rows(db: Database, crossing_id: str, start: date, end: date, where: str = REAL,
          order: str = "ts") -> list[dict[str, Any]]:
    """Crossings from the first moment of 'start' to the last moment of 'end'."""
    rows = db.query(f"SELECT {COLUMNS} FROM crossing_events WHERE crossing_id = ? "
                    f"AND ts >= ? AND ts < ? AND {where} ORDER BY {order}",
                    (crossing_id, midnight(start), midnight(end + timedelta(days=1))))
    for row in rows:
        row["speeds_mps"] = json.loads(row["speeds_mps"] or "[]")
    return rows


def _average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def get_insights(db: Database, crossing_id: str, start: date, end: date) -> dict[str, Any]:
    rows = _rows(db, crossing_id, start, end)
    # nobody can be measured while the camera is off (fallback)
    measured = [r for r in rows if r["mode"] == "camera" and r["pedestrian_count"] > 0]
    speeds = [s for r in measured for s in r["speeds_mps"] if s is not None]
    extra = [r["total_s"] - r["baseline_total_s"] for r in measured]

    days = [start + timedelta(days=d) for d in range((end - start).days + 1)]
    weekdays: list[list[int] | None] = [None] * 7       # Monday first; None = not in the dates
    for day in days[:7]:
        weekdays[day.weekday()] = [0] * 24
    hours = [0] * 24
    for r in rows:
        local = int((r["ts"] + MALAYSIA_OFFSET_S) // HOUR_S)
        hours[local % 24] += r["pedestrian_count"]
        # day 0 (1 Jan 1970) was a Thursday
        weekdays[(local // 24 + 3) % 7][local % 24] += r["pedestrian_count"]
    busiest = max(range(24), key=hours.__getitem__)

    if start == end:
        starts, step = [midnight(start) + h * HOUR_S for h in range(24)], HOUR_S
    else:
        starts = [midnight(day) for day in days]
        step = 24 * HOUR_S
    buckets = [{"start": s, "people": 0, "crossings": 0, "_extra": []} for s in starts]
    for r in rows:
        bucket = buckets[int((r["ts"] - starts[0]) // step)]
        bucket["people"] += r["pedestrian_count"]
        bucket["crossings"] += 1
        if r in measured:
            bucket["_extra"].append(r["total_s"] - r["baseline_total_s"])
    for bucket in buckets:
        bucket["avg_extra_s"] = _average(bucket.pop("_extra"))

    # ROUND: 1.2 * 5 must not become 5.999
    steps = Counter(min(int(round(s * 5, 6)), SPEED_STEPS - 1) for s in speeds)
    return {
        "summary": {
            "people": sum(r["pedestrian_count"] for r in rows),
            "crossings": len(rows),
            "camera_offline": sum(r["mode"] == "fallback" for r in rows),
            "peak_hour": {"hour": busiest, "people": hours[busiest]} if hours[busiest] else None,
            "avg_speed_mps": _average(speeds),
            "speeds": len(speeds),
            "slow_walkers": sum(s < DESIGN_SPEED_MPS for s in speeds),
            "measured": len(measured),
            "fixed_too_short": sum(e > 0 for e in extra),
            "avg_extra_s": _average(extra),
            "avg_total_s": _average([r["total_s"] for r in measured]),
            "avg_fixed_s": _average([r["baseline_total_s"] for r in measured]),
            "late_arrivals": sum(r["late_arrivals"] or 0 for r in rows),
        },
        "bucket": "hour" if start == end else "day",
        "over_time": buckets,
        "hours": hours,
        "weekdays": weekdays,
        "speeds": [steps[i] for i in range(SPEED_STEPS)],
        "crossings": [{k: r[k] for k in ("id", "ts", "total_s", "baseline_total_s",
                                         "slowest_speed_mps", "pedestrian_count")}
                      for r in measured] if len(measured) <= MAX_SHOWN else None,
    }


def get_records(db: Database, crossing_id: str, start: date, end: date,
                kind: str) -> list[dict[str, Any]]:
    """Newest first. kind: real, camera, offline, test or all."""
    where = {"real": REAL, "camera": "mode = 'camera'", "offline": "mode = 'fallback'",
             "test": f"NOT {REAL}", "all": "1"}[kind]
    rows = _rows(db, crossing_id, start, end, where, f"ts DESC LIMIT {MAX_RECORDS}")
    for r in rows:
        # The laptop sends the record when the steady green ends (and flashing starts).
        r["walk_at"] = r["ts"] - r["walk_s"]
        r["request_at"] = None if r["wait_s"] is None else r["walk_at"] - r["wait_s"]
        r["crossing_id"] = crossing_id
    return rows


def get_today(db: Database, crossing_id: str, today: date) -> dict[str, Any]:
    """For the live page: today so far, and the newest crossing."""
    rows = _rows(db, crossing_id, today, today)
    last = db.query(f"SELECT ts, pedestrian_count, total_s, baseline_total_s, mode "
                    f"FROM crossing_events WHERE crossing_id = ? AND {REAL} "
                    "ORDER BY ts DESC LIMIT 1", (crossing_id,))
    return {"people": sum(r["pedestrian_count"] for r in rows), "crossings": len(rows),
            "last": last[0] if last else None}
