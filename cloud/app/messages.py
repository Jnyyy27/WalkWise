"""Checks MQTT messages before they are stored.

The formats are defined by the senders: edge/signal_link.py (laptop) and
firmware/walkwise_signal/walkwise_signal.ino (Maker Feather). Extra fields are allowed, so
the senders can add information without breaking the cloud.
"""
from __future__ import annotations

import json
from typing import Any, Optional

MAX_PAYLOAD_BYTES = 8192          # real messages are well under 1 KB
MAX_FUTURE_S = 300                # a laptop clock may be a few minutes ahead
MAX_LATE_S = 7 * 86_400           # the broker keeps crossings while this program is off
MAX_SPEED_MPS = 5.0               # faster than people run across a road
MAX_WAIT_S = 300.0
MAX_CROSSING_S = 120.0
ROUNDING = 0.05                   # the laptop rounds its numbers

KINDS = {
    "signal": "signal",
    "event": "event",
    "controller/status": "controller",
    "device/status": "device",
}

SIGNAL_FOR_STATE = {"DONT_WALK": "RED", "WALK": "GREEN", "CLEARANCE": "GREEN_FLASHING"}
VEHICLE = ("GREEN", "AMBER", "RED")


class InvalidMessage(ValueError):
    """The message is broken and must be skipped."""


def parse_topic(topic: str) -> Optional[tuple[str, str]]:
    """'walkwise/crossing1/device/status' -> ('crossing1', 'device'); None if not ours."""
    parts = topic.split("/", 2)
    if len(parts) != 3 or parts[0] != "walkwise" or not parts[1]:
        return None
    kind = KINDS.get(parts[2])
    return (parts[1], kind) if kind else None


def _no_constant(name: str) -> None:
    raise InvalidMessage(f"{name} is not a valid number")


def parse_json(payload: bytes) -> dict[str, Any]:
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise InvalidMessage(f"message too large ({len(payload)} bytes)")
    try:
        data = json.loads(payload.decode("utf-8"), parse_constant=_no_constant)
    except InvalidMessage:
        raise
    except (ValueError, RecursionError) as e:
        raise InvalidMessage(f"not valid JSON: {e}") from None
    if not isinstance(data, dict):
        raise InvalidMessage("not a JSON object")
    return data


# --- field checks ------------------------------------------------------------------------

def _get(data: dict, name: str, required: bool) -> Any:
    value = data.get(name)
    if value is None and required:
        raise InvalidMessage(f"missing field: {name}")
    return value


def _number(data: dict, name: str, required: bool = False, low: float = -1e6,
            high: float = 1e6) -> Optional[float]:
    value = _get(data, name, required)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidMessage(f"{name} must be a number")
    if not low <= value <= high:
        raise InvalidMessage(f"{name} is out of range: {value}")
    return float(value)


def _positive(data: dict, name: str, required: bool = False,
              high: float = MAX_CROSSING_S) -> Optional[float]:
    """For speeds and green times, where zero is as impossible as a negative number."""
    value = _number(data, name, required, low=0, high=high)
    if value == 0:
        raise InvalidMessage(f"{name} must be more than 0")
    return value


def _whole(data: dict, name: str, required: bool = False, low: int = 0,
           high: int = 2**32) -> Optional[int]:
    value = _get(data, name, required)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidMessage(f"{name} must be a whole number")
    if not low <= value <= high:
        raise InvalidMessage(f"{name} is out of range: {value}")
    return value


def _flag(data: dict, name: str, required: bool = False) -> Optional[bool]:
    value = _get(data, name, required)
    if value is not None and not isinstance(value, bool):
        raise InvalidMessage(f"{name} must be true or false")
    return value


def _text(data: dict, name: str, required: bool = False) -> Optional[str]:
    value = _get(data, name, required)
    if value is not None and (not isinstance(value, str) or not 0 < len(value) <= 64):
        raise InvalidMessage(f"{name} must be a short text")
    return value


# --- one check per message type ----------------------------------------------------------

def check_signal(data: dict) -> dict[str, Any]:
    state, signal = _text(data, "state", True), _text(data, "signal", True)
    if state not in SIGNAL_FOR_STATE:
        raise InvalidMessage(f"unknown state: {state}")
    if signal != SIGNAL_FOR_STATE[state]:
        raise InvalidMessage(f"signal {signal} does not match state {state}")
    vehicle = _text(data, "vehicle")
    if vehicle is not None and vehicle not in VEHICLE:
        raise InvalidMessage(f"unknown vehicle signal: {vehicle}")
    return {
        "seq": _whole(data, "seq"),
        "state": state,
        "signal": signal,
        "vehicle": vehicle,
        "remaining_s": _number(data, "remaining_s", low=0),
        "countdown_s": _number(data, "countdown_s", low=0),
        "clearance_s": _number(data, "clearance_s", low=0),
        "request_pending": _flag(data, "request_pending"),
        "walk_in_s": _number(data, "walk_in_s", low=0),
        "mode": _text(data, "mode", True),
    }


def check_status(data: dict) -> dict[str, Any]:
    """Controller or device status. When offline, only 'online' is present."""
    return {
        "online": _flag(data, "online", True),
        "signal": _text(data, "signal"),
        "link": _text(data, "link"),
        "mode": _text(data, "mode"),
        "rssi": _whole(data, "rssi", low=-200, high=100),
        "uptime_s": _whole(data, "uptime_s"),
        "ip": _text(data, "ip"),
    }


def _check_together(event: dict[str, Any], speeds: Optional[list]) -> None:
    """Each value can be fine alone while the crossing as a whole is impossible."""
    people = event["pedestrian_count"]
    if people == 0 and event["mode"] != "fallback":   # in fallback nobody can be counted
        raise InvalidMessage("nobody was counted although the camera was working")
    if abs(event["walk_s"] + event["clearance_s"] - event["total_s"]) > ROUNDING:
        raise InvalidMessage("total_s is not walk_s + clearance_s")
    if speeds is None:
        return
    if len(speeds) != people:
        raise InvalidMessage(f"{len(speeds)} speeds for {people} pedestrians")
    measured = [speed for speed in speeds if speed is not None]
    if measured and event["slowest_speed_mps"] > min(measured) + ROUNDING:
        raise InvalidMessage("slowest_speed_mps is not the slowest speed")


def check_event(data: dict, received_at: float) -> dict[str, Any]:
    speeds = data.get("speeds_mps")
    if speeds is not None:
        if not isinstance(speeds, list):
            raise InvalidMessage("speeds_mps must be a list")
        for speed in speeds:
            _positive({"speeds_mps": speed}, "speeds_mps", high=MAX_SPEED_MPS)
    event = {
        "ts": _number(data, "ts", True, received_at - MAX_LATE_S, received_at + MAX_FUTURE_S),
        "mode": _text(data, "mode", True),
        "request_source": _text(data, "request_source"),
        "crossing": _whole(data, "crossing"),
        "wait_s": _number(data, "wait_s", low=0, high=MAX_WAIT_S),
        "pedestrian_count": _whole(data, "pedestrian_count", True),
        "unmeasured_count": _whole(data, "unmeasured_count"),
        "speeds_mps": None if speeds is None else json.dumps(speeds),
        "slowest_speed_mps": _positive(data, "slowest_speed_mps", True, MAX_SPEED_MPS),
        "slowest_id": _whole(data, "slowest_id"),
        "slowest_measured": _flag(data, "slowest_measured"),
        "walk_s": _positive(data, "walk_s", True),
        "clearance_s": _positive(data, "clearance_s", True),
        "total_s": _positive(data, "total_s", True),
        "baseline_total_s": _positive(data, "baseline_total_s", True),
        "capped": _flag(data, "capped"),
        "predicted_arrivals": _whole(data, "predicted_arrivals"),
        "late_arrivals": _whole(data, "late_arrivals"),
        "extended_s": _number(data, "extended_s", low=0),
        "planned_total_s": _positive(data, "planned_total_s"),
    }
    _check_together(event, speeds)
    return event
