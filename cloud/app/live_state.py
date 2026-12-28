"""The latest known state of each crossing, kept in memory for the dashboard."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Optional

CONTROLLER_TIMEOUT_S = 5.0   # the laptop sends the signal every second
DEVICE_TIMEOUT_S = 15.0      # the Feather sends its status every 5 seconds


@dataclass
class _Crossing:
    signal: Optional[dict[str, Any]] = None
    signal_at: Optional[float] = None
    controller_offline_at: Optional[float] = None   # last {"online": false}
    device: Optional[dict[str, Any]] = None
    device_at: Optional[float] = None
    camera_heard_at: Optional[float] = None         # last signal decided with the camera
    device_heard_at: Optional[float] = None         # last heartbeat, not the goodbye message


def _age(now: float, then: Optional[float]) -> Optional[float]:
    return None if then is None else max(0.0, now - then)


class LiveState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._crossings: dict[str, _Crossing] = {}

    def _get(self, crossing_id: str) -> _Crossing:
        return self._crossings.setdefault(crossing_id, _Crossing())

    def set_signal(self, crossing_id: str, signal: dict[str, Any], now: float) -> None:
        with self._lock:
            c = self._get(crossing_id)
            c.signal, c.signal_at = signal, now
            if signal["mode"] == "camera":
                c.camera_heard_at = now

    def set_controller(self, crossing_id: str, status: dict[str, Any], now: float) -> None:
        with self._lock:
            self._get(crossing_id).controller_offline_at = None if status["online"] else now

    def set_device(self, crossing_id: str, status: dict[str, Any], now: float,
                   retained: bool) -> None:
        """A retained message was stored by the broker earlier, so it does not prove that
        the device is alive now."""
        with self._lock:
            c = self._get(crossing_id)
            c.device, c.device_at = status, None if retained else now
            if status["online"] and not retained:
                c.device_heard_at = now

    def last_seen(self, crossing_id: str) -> dict[str, Optional[float]]:
        """The last heartbeat of each part since this program started."""
        with self._lock:
            c = self._crossings.get(crossing_id, _Crossing())
            return {"controller": c.signal_at, "camera": c.camera_heard_at,
                    "device": c.device_heard_at}

    def snapshot(self, crossing_id: str, now: float) -> dict[str, Any]:
        """'online' needs recent messages: a stored {"online": true} alone is not enough."""
        with self._lock:
            c = self._crossings.get(crossing_id, _Crossing())
            signal_age, device_age = _age(now, c.signal_at), _age(now, c.device_at)
            said_goodbye = (c.controller_offline_at is not None and c.signal_at is not None
                            and c.controller_offline_at >= c.signal_at)
            return {
                "crossing_id": crossing_id,
                "signal": c.signal,
                "signal_at": c.signal_at,
                "signal_age_s": signal_age,
                "controller_online": (signal_age is not None and not said_goodbye
                                      and signal_age <= CONTROLLER_TIMEOUT_S),
                "device": c.device,
                "device_at": c.device_at,
                "device_age_s": device_age,
                "device_online": (device_age is not None and c.device["online"]
                                  and device_age <= DEVICE_TIMEOUT_S),
            }
