"""Adaptive crossing timing for WalkWise (stage 5).

Two parts:

1. ``decide_timing`` - pure calculation. Given the pedestrians waiting to cross, find the
   slowest walking speed and work out how long the signal must stay green:

       WALK      = walk_start_s                                  (step off the kerb)
       CLEARANCE = crossing_length_m / slowest_speed + buffer_s  (time to walk across)

   CLEARANCE is kept between min_clearance_s and max_clearance_s. Anyone whose speed has
   not been measured is assumed to walk at unknown_speed_mps (a cautious, slow value).

2. ``CrossingController`` - the signal state machine:

       DON'T WALK --(request + minimum red time over)--> WALK --> CLEARANCE --> DON'T WALK
        (red)                                           (green)  (flashing green)

   The timing is decided once, when WALK starts, from the group waiting at that moment.

This module has no camera/YOLO code, so it can be tested on its own and reused by the
MQTT / ESP32 stages.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable, Optional

import config
from calibration import in_zone  # noqa: F401  (re-exported for callers)

DONT_WALK, WALK, CLEARANCE = "DONT_WALK", "WALK", "CLEARANCE"

# What the pedestrian signal LEDs should show in each state.
SIGNAL_FOR_STATE = {
    DONT_WALK: "RED",
    WALK: "GREEN",
    CLEARANCE: "GREEN_FLASHING",
}

MIN_SPEED_FOR_DIVISION = 0.1  # m/s, guards against dividing by ~0


@dataclass
class TimingParams:
    crossing_length_m: float = config.CROSSING_LENGTH_M
    walk_start_s: float = config.WALK_START_S
    buffer_s: float = config.CLEARANCE_BUFFER_S
    min_clearance_s: float = config.MIN_CLEARANCE_S
    max_clearance_s: float = config.MAX_CLEARANCE_S
    unknown_speed_mps: float = config.UNKNOWN_SPEED_MPS
    baseline_speed_mps: float = config.BASELINE_SPEED_MPS
    min_dont_walk_s: float = config.MIN_DONT_WALK_S
    auto_request: bool = config.AUTO_REQUEST
    request_dwell_s: float = config.REQUEST_DWELL_S


@dataclass
class Pedestrian:
    """What the controller needs to know about one person (independent of YOLO)."""

    track_id: int
    walking_speed: Optional[float]  # m/s while walking; None if not measured yet
    waiting_for_s: float = 0.0      # how long they have been standing still (0 = moving)


@dataclass
class TimingDecision:
    """The result of one timing calculation; also what gets sent to the dashboard."""

    pedestrian_count: int
    unmeasured_count: int              # people given unknown_speed_mps
    slowest_speed_mps: float           # speed used for the calculation
    slowest_id: Optional[int]          # who it belongs to (None if nobody detected)
    slowest_measured: bool             # False if the slowest value is the assumed one
    walk_s: float
    clearance_s: float
    total_s: float
    baseline_total_s: float            # what a fixed-time crossing would give
    capped: bool                       # True if max_clearance_s limited the time

    def to_dict(self) -> dict:
        return asdict(self)


def decide_timing(pedestrians: Iterable[Pedestrian], p: TimingParams) -> TimingDecision:
    """Crossing time for a group, based on its slowest member."""
    peds = list(pedestrians)
    speeds = [
        (ped.walking_speed if ped.walking_speed is not None else p.unknown_speed_mps,
         ped.walking_speed is not None,
         ped.track_id)
        for ped in peds
    ]
    if speeds:
        slowest, measured, slowest_id = min(speeds, key=lambda s: s[0])
    else:  # e.g. button pressed but nobody detected: behave like a normal crossing
        slowest, measured, slowest_id = p.unknown_speed_mps, False, None

    raw_clearance = p.crossing_length_m / max(slowest, MIN_SPEED_FOR_DIVISION) + p.buffer_s
    clearance = min(max(raw_clearance, p.min_clearance_s), p.max_clearance_s)
    baseline_clearance = p.crossing_length_m / p.baseline_speed_mps + p.buffer_s

    return TimingDecision(
        pedestrian_count=len(peds),
        unmeasured_count=sum(1 for ped in peds if ped.walking_speed is None),
        slowest_speed_mps=round(slowest, 3),
        slowest_id=slowest_id,
        slowest_measured=measured,
        walk_s=p.walk_start_s,
        clearance_s=round(clearance, 2),
        total_s=round(p.walk_start_s + clearance, 2),
        baseline_total_s=round(p.walk_start_s + baseline_clearance, 2),
        capped=raw_clearance > p.max_clearance_s,
    )


def pedestrians_from_tracks(tracks, now: float, zone: Optional[tuple] = None) -> list[Pedestrian]:
    """The waiting group: everyone inside the waiting zone (standing or just arriving)."""
    return [
        Pedestrian(
            track_id=t.track_id,
            walking_speed=t.walking_speed,
            waiting_for_s=0.0 if t.stationary_since is None else now - t.stationary_since,
        )
        for t in tracks
        if in_zone(t.position, zone)
    ]


class CrossingController:
    """Pedestrian signal state machine with adaptive green time."""

    def __init__(self, params: Optional[TimingParams] = None) -> None:
        self.p = params or TimingParams()
        self.state = DONT_WALK
        self.state_since: Optional[float] = None
        self.phase_end: Optional[float] = None
        self.decision: Optional[TimingDecision] = None
        self.request_pending = False
        self.request_source: Optional[str] = None
        self.cycles = 0

    @property
    def signal(self) -> str:
        return SIGNAL_FOR_STATE[self.state]

    def remaining_s(self, now: float) -> Optional[float]:
        """Seconds left in WALK/CLEARANCE (None during DON'T WALK)."""
        return None if self.phase_end is None else max(0.0, self.phase_end - now)

    def countdown_s(self, now: float) -> Optional[float]:
        """Seconds until DON'T WALK returns (what the TM1637 shows). None when red."""
        rem = self.remaining_s(now)
        if rem is None:
            return None
        if self.state == WALK and self.decision:
            rem += self.decision.clearance_s
        return rem

    def dont_walk_elapsed_s(self, now: float) -> float:
        """How long the signal has been DON'T WALK (0 if it is not)."""
        if self.state != DONT_WALK or self.state_since is None:
            return 0.0
        return max(0.0, now - self.state_since)

    def dont_walk_remaining_s(self, now: float) -> float:
        """Seconds until a pending request can start WALK (minimum red time)."""
        if self.state != DONT_WALK or self.state_since is None:
            return 0.0
        return max(0.0, self.p.min_dont_walk_s - (now - self.state_since))

    def update(self, now: float, pedestrians: list[Pedestrian],
               button: bool = False, source: str = "button") -> list[str]:
        """Advance the state machine. Returns human-readable events (for logging).

        button: an explicit crossing request (key press, or the fixed-time fallback);
        source: how to label that request in the logs / dashboard.
        """
        events: list[str] = []
        if self.state_since is None:
            self.state_since = now

        if self.state == DONT_WALK:
            if not self.request_pending:
                if button:
                    self._request(source, events)
                elif self.p.auto_request and any(
                        ped.waiting_for_s >= self.p.request_dwell_s for ped in pedestrians):
                    self._request("auto", events)

            if self.request_pending and self.dont_walk_remaining_s(now) <= 0:
                self.decision = d = decide_timing(pedestrians, self.p)
                self._enter(WALK, now, now + d.walk_s)
                who = f"ID {d.slowest_id}" if d.slowest_id is not None else "nobody detected"
                assumed = "" if d.slowest_measured else " (assumed)"
                events.append(
                    f"WALK: {d.pedestrian_count} pedestrian(s), slowest {d.slowest_speed_mps:.2f}"
                    f" m/s{assumed} [{who}] -> {d.total_s:.1f} s"
                    f" (fixed timing would give {d.baseline_total_s:.1f} s)"
                    + (" [capped at maximum]" if d.capped else ""))

        elif self.state == WALK and now >= self.phase_end:
            start = self.phase_end  # chain phases exactly, regardless of frame timing
            self._enter(CLEARANCE, start, start + self.decision.clearance_s)
            events.append(f"CLEARANCE: {self.decision.clearance_s:.1f} s to finish crossing")

        elif self.state == CLEARANCE and now >= self.phase_end:
            self._enter(DONT_WALK, self.phase_end, None)
            self.request_pending = False
            self.request_source = None
            self.cycles += 1
            events.append(f"DON'T WALK: crossing #{self.cycles} finished")

        return events

    def status(self, now: float) -> dict:
        """Snapshot for the display, the ESP32 and the cloud dashboard."""
        rem = self.remaining_s(now)
        cd = self.countdown_s(now)
        return {
            "state": self.state,
            "signal": self.signal,
            "remaining_s": None if rem is None else round(rem, 1),
            "countdown_s": None if cd is None else round(cd, 1),
            "request_pending": self.request_pending,
            "request_source": self.request_source,
            "cycles": self.cycles,
            "decision": self.decision.to_dict() if self.decision else None,
        }

    def _request(self, source: str, events: list[str]) -> None:
        self.request_pending = True
        self.request_source = source
        events.append(f"Crossing requested ({source})")

    def _enter(self, state: str, start: float, phase_end: Optional[float]) -> None:
        self.state = state
        self.state_since = start
        self.phase_end = phase_end
