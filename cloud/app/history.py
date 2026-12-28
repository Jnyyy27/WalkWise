"""Crossing history and statistics for the dashboard, read from SQLite.

SQLite adds up the crossings of each hour. Everything on the page is then built from those
hourly rows, so a year is as easy to show as a day and all numbers agree.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Literal

from .database import Database

Period = Literal["day", "week", "month", "year"]
MALAYSIA = timezone(timedelta(hours=8))    # no daylight saving
MALAYSIA_OFFSET_S = 8 * 3600
HOUR_S = 3600
MAX_EVENTS = 200               # newest crossings sent to the browser
MAX_SPEED_STEP = 20            # speeds are counted in steps of 0.1 m/s; the last is "2.0+"

EVENT_COLUMNS = ("id, ts, mode, pedestrian_count, slowest_speed_mps, slowest_measured, "
                 "wait_s, total_s, baseline_total_s, extended_s")

# Two kinds of crossing are counted but left out of the averages, because nobody was measured:
# - fallback mode: the camera is down and the signal runs by itself
# - nobody counted: whoever asked to cross had left, or was lost by the camera, before WALK
MEASURED = "mode != 'fallback' AND pedestrian_count > 0"
ADAPTIVE = f"FILTER (WHERE {MEASURED})"
HOURLY_SUMS = f"""
    COUNT(*)                         AS crossings,
    COUNT(*) {ADAPTIVE}              AS adaptive,
    COUNT(*) FILTER (WHERE mode = 'fallback') AS offline,
    SUM(pedestrian_count)            AS pedestrians,
    COUNT(wait_s) {ADAPTIVE}         AS waits,
    TOTAL(wait_s) {ADAPTIVE}         AS wait_s,
    TOTAL(total_s) {ADAPTIVE}        AS total_s,
    TOTAL(baseline_total_s) {ADAPTIVE} AS baseline_s,
    COUNT(*) FILTER (WHERE {MEASURED} AND total_s > baseline_total_s) AS longer,
    COALESCE(SUM(late_arrivals), 0)  AS late_arrivals"""
SUM_NAMES = ("crossings", "adaptive", "offline", "pedestrians", "waits", "wait_s",
             "total_s", "baseline_s", "longer", "late_arrivals")


# --- periods -----------------------------------------------------------------------------

def _month_start(year: int, month: int) -> date:
    """month may be 0 or 13: the last month of the year before, the first of the next."""
    return date(year + (month - 1) // 12, (month - 1) % 12 + 1, 1)


def period_dates(period: Period, day: date) -> tuple[date, date, date, date]:
    """First day and end of the period containing 'day', then of the one to compare with.

    A day is compared with the same weekday one week earlier: a Monday is not like a Sunday.
    """
    if period == "day":
        start, end = day, day + timedelta(days=1)
    elif period == "week":     # Monday to Sunday
        start = day - timedelta(days=day.weekday())
        end = start + timedelta(days=7)
    elif period == "month":
        start, end = day.replace(day=1), _month_start(day.year, day.month + 1)
        return start, end, _month_start(day.year, day.month - 1), start
    else:
        start, end = date(day.year, 1, 1), date(day.year + 1, 1, 1)
        return start, end, date(day.year - 1, 1, 1), start
    week = timedelta(days=7)
    return start, end, start - week, end - week


def midnight(day: date) -> float:
    return datetime(day.year, day.month, day.day, tzinfo=MALAYSIA).timestamp()


def _bucket_starts(period: Period, start: date, end: date) -> list[float]:
    """Where each bar of the 'over time' chart starts: hours, days or months."""
    if period == "day":
        return [midnight(start) + hour * HOUR_S for hour in range(24)]
    if period == "year":
        return [midnight(_month_start(start.year, month)) for month in range(1, 13)]
    return [midnight(start + timedelta(days=i)) for i in range((end - start).days)]


# --- statistics --------------------------------------------------------------------------

def _ratio(total: float, count: float) -> float | None:
    return round(total / count, 3) if count else None


def _averages(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Adds up hourly rows, then calculates the averages."""
    s = dict.fromkeys(SUM_NAMES, 0)
    for row in rows:
        for name in SUM_NAMES:
            s[name] += row[name]
    return {
        "crossings": s["crossings"],
        "pedestrians": s["pedestrians"],
        "camera_offline": s["offline"],
        "nobody_counted": s["crossings"] - s["offline"] - s["adaptive"],
        "late_arrivals": s["late_arrivals"],
        "avg_pedestrians": _ratio(s["pedestrians"], s["adaptive"]),
        "avg_wait_s": _ratio(s["wait_s"], s["waits"]),
        "avg_total_s": _ratio(s["total_s"], s["adaptive"]),
        "avg_baseline_s": _ratio(s["baseline_s"], s["adaptive"]),
        "avg_extra_s": _ratio(s["total_s"] - s["baseline_s"], s["adaptive"]),
        "longer_share": _ratio(s["longer"], s["adaptive"]),
    }


def _typical_day(rows: list[dict[str, Any]], now: float) -> list[dict[str, Any]]:
    """24 hours of an average day. Days without any crossing (system off) do not count, and
    hours of today that have not started yet do not count either."""
    days = {row["day"] for row in rows}
    now_hour = int((now // HOUR_S) + 8)          # hours since 1970, Malaysia time
    result = []
    for hour in range(24):
        in_hour = [row for row in rows if row["hour"] == hour]
        started = sum(day * 24 + hour <= now_hour for day in days)
        stats = _averages(in_hour)
        result.append({"hour": hour, **stats,
                       "people_per_day": _ratio(stats["pedestrians"], started)})
    return result


def _summary(rows: list[dict[str, Any]], now: float) -> dict[str, Any]:
    busiest = max(_typical_day(rows, now), key=lambda h: h["people_per_day"] or 0)
    peak = {k: busiest[k] for k in ("hour", "people_per_day")}
    return {**_averages(rows), "peak_hour": peak if peak["people_per_day"] else None}


def get_history(db: Database, crossing_id: str, period: Period, day: date,
                include_test: bool, now: float) -> dict[str, Any]:
    """Everything the history section shows, for the period that contains 'day'."""
    first, last, previous_first, previous_last = period_dates(period, day)
    start, end = midnight(first), midnight(last)
    previous_start, previous_end = midnight(previous_first), midnight(previous_last)

    # Anything that is not from the real controller (e.g. "simulator") is test data.
    where = "crossing_id = ? AND ts >= ? AND ts < ?"
    if not include_test:
        where += " AND mode IN ('camera', 'fallback')"

    def hourly(since: float, until: float) -> list[dict[str, Any]]:
        rows = db.query(f"SELECT CAST(ts / {HOUR_S} AS INTEGER) + 8 AS local_hour, "
                        f"{HOURLY_SUMS} FROM crossing_events WHERE {where} GROUP BY 1",
                        (crossing_id, since, until))
        for row in rows:
            row["day"], row["hour"] = divmod(row["local_hour"], 24)     # days since 1970
        return rows

    def over_time(rows: list[dict[str, Any]], starts: list[float]) -> list[dict[str, Any]]:
        groups: list[list] = [[] for _ in starts]
        index = 0
        for row in rows:       # in time order
            at = (row["local_hour"] - 8) * HOUR_S
            while index + 1 < len(starts) and at >= starts[index + 1]:
                index += 1
            groups[index].append(row)
        return [{"start": s, **_averages(group)} for s, group in zip(starts, groups)]

    rows, previous_rows = hourly(start, end), hourly(previous_start, previous_end)

    # An unfinished period is compared with the same part of the previous one.
    compared_end, compared_rows = previous_end, previous_rows
    if start <= now < end and previous_start + (now - start) < previous_end:
        compared_end = previous_start + (now - start)
        hour = int(compared_end // HOUR_S)       # the last hour is only partly included
        compared_rows = [row for row in previous_rows if row["local_hour"] - 8 < hour]
        compared_rows += hourly(hour * HOUR_S, compared_end)

    weekdays = []              # Monday first
    for weekday in range(7):   # day 0 (1 Jan 1970) was a Thursday
        of_weekday = [row for row in rows if (row["day"] + 3) % 7 == weekday]
        weekdays.append([h["people_per_day"] for h in _typical_day(of_weekday, now)])

    params = (crossing_id, start, end)
    speeds = db.query(          # ROUND: 0.7 * 10 must not become 6.999
        f"SELECT MIN(CAST(ROUND(slowest_speed_mps * 10, 6) AS INTEGER), {MAX_SPEED_STEP}) "
        "AS step, COUNT(*) AS crossings, SUM(total_s > baseline_total_s) AS longer "
        f"FROM crossing_events WHERE {where} AND {MEASURED} AND slowest_measured "
        "GROUP BY 1 ORDER BY 1", params)
    events = db.query(f"SELECT {EVENT_COLUMNS} FROM crossing_events WHERE {where} "
                      f"ORDER BY ts DESC LIMIT {MAX_EVENTS}", params)
    return {
        "period": period,
        "date": day.isoformat(),
        "previous_start": previous_start,
        "previous_end": compared_end,
        "unfinished": now < end,
        "summary": _summary(rows, now),
        "previous": _summary(compared_rows, now),
        "over_time": over_time(rows, _bucket_starts(period, first, last)),
        "previous_over_time": over_time(
            previous_rows, _bucket_starts(period, previous_first, previous_last)),
        "typical_day": _typical_day(rows, now),
        "weekdays": weekdays,
        "speeds": speeds,
        "events": events,      # newest first
    }
