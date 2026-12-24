"""Crossing history and statistics for the dashboard, read from SQLite."""
from __future__ import annotations

import json
from typing import Any, Literal

from .database import DAY_S, Database

Period = Literal["today", "7d", "30d"]
PERIOD_DAYS = {"today": 1, "7d": 7, "30d": 30}
UTC_OFFSET_S = 8 * 3600        # Malaysia time (no daylight saving); days start at midnight
HOUR_S = 3600
MAX_EVENTS = 200               # newest crossings sent to the browser

EVENT_COLUMNS = ("id, ts, mode, request_source, pedestrian_count, speeds_mps, "
                 "slowest_speed_mps, slowest_measured, wait_s, total_s, baseline_total_s, "
                 "late_arrivals, extended_s, capped")


def _average(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 3) if values else None


def summarise(events: list[dict[str, Any]]) -> dict[str, Any]:
    # In fallback mode the camera is down: nobody is measured, so those crossings are
    # counted but left out of the averages.
    adaptive = [e for e in events if e["mode"] != "fallback"]
    measured = [e["slowest_speed_mps"] for e in adaptive if e["slowest_measured"]]
    return {
        "crossings": len(events),
        "pedestrians": sum(e["pedestrian_count"] for e in events),
        "avg_pedestrians": _average([e["pedestrian_count"] for e in adaptive]),
        "avg_wait_s": _average([e["wait_s"] for e in events]),
        "slowest_speed_mps": min(measured, default=None),
        "avg_total_s": _average([e["total_s"] for e in adaptive]),
        "avg_baseline_s": _average([e["baseline_total_s"] for e in adaptive]),
        "avg_extra_s": _average([e["total_s"] - e["baseline_total_s"] for e in adaptive]),
        "late_arrivals": sum(e["late_arrivals"] or 0 for e in events),
    }


def get_history(db: Database, crossing_id: str, period: Period, include_test: bool,
                now: float) -> dict[str, Any]:
    """Everything the history section shows, for one period, so all numbers agree."""
    today = (now + UTC_OFFSET_S) // DAY_S * DAY_S - UTC_OFFSET_S
    days = PERIOD_DAYS[period]
    start, end = today - (days - 1) * DAY_S, today + DAY_S

    # Anything that is not from the real controller (e.g. "simulator") is test data.
    where = "" if include_test else "AND mode IN ('camera', 'fallback')"
    events = db.query(
        f"SELECT {EVENT_COLUMNS} FROM crossing_events "
        f"WHERE crossing_id = ? AND ts >= ? AND ts < ? {where} ORDER BY ts",
        (crossing_id, start, end))
    for e in events:
        e["speeds_mps"] = json.loads(e["speeds_mps"]) if e["speeds_mps"] else []

    step = HOUR_S if period == "today" else DAY_S
    counts = [0] * int((end - start) // step)
    for e in events:
        counts[int((e["ts"] - start) // step)] += 1
    return {
        "period": period,
        "include_test": include_test,
        "summary": summarise(events),
        "bucket": "hour" if step == HOUR_S else "day",
        "counts": [{"start": start + i * step, "crossings": n} for i, n in enumerate(counts)],
        "events": events[-MAX_EVENTS:],
    }
