"""Adaptive crossing timing for WalkWise (stage 5).

Two parts:

1. ``decide_timing`` - pure calculation. Given the pedestrians waiting to cross, find the
   slowest walking speed and work out how long the signal must stay green:

       WALK      = walk_start_s                                  (step off the kerb)
       CLEARANCE = crossing_length_m / slowest_speed + buffer_s  (time to walk across)

   CLEARANCE is kept between min_clearance_s and max_clearance_s. Anyone whose speed has
   not been measured is assumed to walk at unknown_speed_mps (a cautious, slow value).

2. ``CrossingController`` - the signal state machine:

       DON'T WALK --(request + vehicles' minimum green over)--> [vehicles stop] --> WALK
        (red)                                                    amber, all-red    (green)
           ^                                                                         |
           +------------------------------ CLEARANCE (flashing green) <--------------+

   There are no vehicle lights in the hardware, but the vehicle phase is modelled (and
   published) so the cycle is realistic: vehicles have GREEN while pedestrians see
   DON'T WALK, are guaranteed at least min_vehicle_green_s, and get AMBER then ALL-RED
   before pedestrians get WALK.

   The timing is decided when WALK starts, for the group in the waiting zone plus anyone
   in the walking zone heading for it who will arrive before the steady green ends
   (late-arrival protection, part 1). If someone still steps into the waiting zone during
   the steady green and is slower, the flashing green is extended (part 2). Arrivals
   during the flashing green wait for the next crossing, as on a real road.

This module has no camera/YOLO code, so it can be tested on its own and reused by the
MQTT / ESP32 stages.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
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

# Vehicle signal (modelled, not wired): GREEN / AMBER / RED.
VEHICLE_GREEN, VEHICLE_AMBER, VEHICLE_RED = "GREEN", "AMBER", "RED"


@dataclass
class TimingParams:
    crossing_length_m: float = config.CROSSING_LENGTH_M
    walk_start_s: float = config.WALK_START_S
    buffer_s: float = config.CLEARANCE_BUFFER_S
    min_clearance_s: float = config.MIN_CLEARANCE_S
    max_clearance_s: float = config.MAX_CLEARANCE_S
    unknown_speed_mps: float = config.UNKNOWN_SPEED_MPS
    baseline_speed_mps: float = config.BASELINE_SPEED_MPS
    min_vehicle_green_s: float = config.MIN_VEHICLE_GREEN_S
    vehicle_amber_s: float = config.VEHICLE_AMBER_S
    all_red_s: float = config.ALL_RED_S
    auto_request: bool = config.AUTO_REQUEST
    request_dwell_s: float = config.REQUEST_DWELL_S
    late_arrivals: bool = config.LATE_ARRIVAL_PROTECTION

    @property
    def vehicle_stop_s(self) -> float:
        """Time from 'vehicles start stopping' to WALK (amber + all-red)."""
        return self.vehicle_amber_s + self.all_red_s


@dataclass
class Pedestrian:
    """What the controller needs to know about one person (independent of YOLO)."""

    track_id: int
    walking_speed: Optional[float]  # m/s while walking; None if not measured yet
    waiting_for_s: float = 0.0      # how long they have been standing still (0 = moving)
    arrives_in_s: float = 0.0       # 0 = in the waiting zone; >0 = walking towards it and
                                    # expected to reach it in this many seconds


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
    speeds_mps: list = field(default_factory=list)  # each person's speed (None = unmeasured)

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
        speeds_mps=[None if ped.walking_speed is None else round(ped.walking_speed, 3)
                    for ped in peds],
    )


def time_to_reach(position: tuple[float, float], velocity: tuple[float, float],
                  zone: tuple) -> Optional[float]:
    """Seconds until someone keeping their current velocity enters the zone (None = never).

    A ray / rectangle intersection: the zone is (x_min, y_min, x_max, y_max) in metres.
    """
    t_enter, t_exit = 0.0, float("inf")
    for p, v, lo, hi in ((position[0], velocity[0], zone[0], zone[2]),
                         (position[1], velocity[1], zone[1], zone[3])):
        if abs(v) < 1e-9:
            if not lo <= p <= hi:
                return None          # moving parallel to the zone, outside it
            continue
        ta, tb = sorted(((lo - p) / v, (hi - p) / v))
        t_enter, t_exit = max(t_enter, ta), min(t_exit, tb)
    return t_enter if t_enter <= t_exit else None


def pedestrians_from_tracks(tracks, now: float, zone: Optional[tuple] = None,
                            walking_zone: Optional[tuple] = None,
                            moving_speed: float = config.MOVING_SPEED_MPS) -> list[Pedestrian]:
    """Everyone the controller may count.

    - in the waiting zone (standing or just arriving): arrives_in_s = 0
    - in the walking zone, walking towards the waiting zone: arrives_in_s = expected
      time to reach it (used for late-arrival protection; they cannot request a crossing)
    """
    peds = []
    for t in tracks:
        waiting_for = 0.0 if t.stationary_since is None else now - t.stationary_since
        if in_zone(t.position, zone):
            peds.append(Pedestrian(t.track_id, t.walking_speed, waiting_for))
            continue
        velocity = getattr(t, "velocity", None)
        if (zone is None or velocity is None or t.speed is None or t.speed < moving_speed
                or not in_zone(t.position, walking_zone)):
            continue
        eta = time_to_reach(t.position, velocity, zone)
        if eta is not None:
            peds.append(Pedestrian(t.track_id, t.walking_speed, 0.0, max(eta, 0.01)))
    return peds


class CrossingController:
    """Pedestrian signal state machine with adaptive green time and a modelled vehicle phase."""

    def __init__(self, params: Optional[TimingParams] = None) -> None:
        self.p = params or TimingParams()
        self.state = DONT_WALK
        self.state_since: Optional[float] = None   # start of the current state
        self.phase_end: Optional[float] = None     # end of WALK / CLEARANCE
        self.stop_start: Optional[float] = None    # when vehicles began stopping (amber)
        self.decision: Optional[TimingDecision] = None
        self.request_pending = False
        self.request_source: Optional[str] = None
        self.request_time: Optional[float] = None
        self.cycles = 0
        self.walk_start: Optional[float] = None
        self.group: dict[int, Pedestrian] = {}     # everyone the current crossing is timed for
        self.predicted_count = 0                   # counted at WALK start before arriving
        self.late_count = 0                        # stepped into the waiting zone during WALK
        self.planned_total_s: Optional[float] = None  # total time decided at WALK start
        self._new_crossing: Optional[dict] = None  # summary of a finished WALK phase

    @property
    def signal(self) -> str:
        return SIGNAL_FOR_STATE[self.state]

    def vehicle_signal(self, now: float) -> str:
        """What the (modelled) vehicle light shows: GREEN, AMBER or RED."""
        if self.state != DONT_WALK:
            return VEHICLE_RED
        if self.stop_start is None:
            return VEHICLE_GREEN
        if now < self.stop_start + self.p.vehicle_amber_s:
            return VEHICLE_AMBER
        return VEHICLE_RED  # all-red: vehicles stopped, pedestrians not released yet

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

    def vehicle_green_remaining_s(self, now: float) -> float:
        """Seconds of the vehicles' guaranteed minimum green still to run.

        The minimum applies *between* crossings. Before the first crossing vehicles have
        had green all along, so a request at start-up does not wait for it.
        """
        if self.state != DONT_WALK or self.state_since is None or self.cycles == 0:
            return 0.0
        return max(0.0, self.p.min_vehicle_green_s - (now - self.state_since))

    def walk_in_s(self, now: float) -> Optional[float]:
        """Seconds until a pending request gets WALK (None if nothing is pending)."""
        if self.state != DONT_WALK or not self.request_pending:
            return None
        if self.stop_start is not None:
            return max(0.0, self.stop_start + self.p.vehicle_stop_s - now)
        return self.vehicle_green_remaining_s(now) + self.p.vehicle_stop_s

    @property
    def extended_s(self) -> float:
        """How much late arrivals lengthened the current / last crossing."""
        if self.decision is None or self.planned_total_s is None:
            return 0.0
        return round(self.decision.total_s - self.planned_total_s, 2)

    def pop_new_crossing(self) -> Optional[dict]:
        """Summary of a crossing once its group is final (when the flashing green starts).
        Returned once, for the dashboard."""
        event, self._new_crossing = self._new_crossing, None
        return event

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
                    self._request(source, now, events)
                elif self.p.auto_request and any(
                        ped.arrives_in_s <= 0 and ped.waiting_for_s >= self.p.request_dwell_s
                        for ped in pedestrians):
                    self._request("auto", now, events)

            # 1) vehicles have had their minimum green -> start stopping them
            if (self.request_pending and self.stop_start is None
                    and self.vehicle_green_remaining_s(now) <= 0):
                self.stop_start = now
                if self.p.vehicle_stop_s > 0:
                    events.append(f"Vehicles stopping: amber {self.p.vehicle_amber_s:.0f} s,"
                                  f" all-red {self.p.all_red_s:.0f} s")

            # 2) vehicles stopped -> pedestrians WALK, timed for the group waiting now
            if self.stop_start is not None and now >= self.stop_start + self.p.vehicle_stop_s:
                start = self.stop_start + self.p.vehicle_stop_s
                waiting = [ped for ped in pedestrians if ped.arrives_in_s <= 0]
                # late-arrival protection, part 1: also time the crossing for people who
                # will reach the waiting zone before the steady green ends
                coming = [ped for ped in pedestrians
                          if 0 < ped.arrives_in_s <= self.p.walk_start_s] \
                    if self.p.late_arrivals else []
                self.group = {ped.track_id: ped for ped in waiting + coming}
                self.decision = d = decide_timing(self.group.values(), self.p)
                self.planned_total_s = d.total_s
                self.predicted_count, self.late_count = len(coming), 0
                self.walk_start = start
                self._enter(WALK, start, start + d.walk_s)
                self.stop_start = None
                if coming:
                    events.append("Arriving before the steady green ends: "
                                  + ", ".join(f"ID {ped.track_id} in {ped.arrives_in_s:.1f} s"
                                              for ped in coming))
                who = f"ID {d.slowest_id}" if d.slowest_id is not None else "nobody detected"
                assumed = "" if d.slowest_measured else " (assumed)"
                events.append(
                    f"WALK: {d.pedestrian_count} pedestrian(s), slowest {d.slowest_speed_mps:.2f}"
                    f" m/s{assumed} [{who}] -> {d.total_s:.1f} s"
                    f" (fixed timing would give {d.baseline_total_s:.1f} s)"
                    + (" [capped at maximum]" if d.capped else ""))

        elif self.state == WALK and now < self.phase_end:
            if self.p.late_arrivals:
                self._add_late_arrivals(pedestrians, events)

        elif self.state == WALK:
            start = self.phase_end  # chain phases exactly, regardless of frame timing
            self._enter(CLEARANCE, start, start + self.decision.clearance_s)
            events.append(f"CLEARANCE: {self.decision.clearance_s:.1f} s to finish crossing")
            # the group is final now: arrivals during the flashing green wait for the next one
            self._new_crossing = {
                "crossing": self.cycles + 1,
                "request_source": self.request_source,
                "wait_s": round(self.walk_start - self.request_time, 1),  # request -> WALK
                **self.decision.to_dict(),
                "predicted_arrivals": self.predicted_count,
                "late_arrivals": self.late_count,
                "extended_s": self.extended_s,
                "planned_total_s": self.planned_total_s,
            }

        elif self.state == CLEARANCE and now >= self.phase_end:
            self._enter(DONT_WALK, self.phase_end, None)
            self.request_pending = False
            self.request_source = None
            self.request_time = None
            self.cycles += 1
            events.append(f"DON'T WALK: crossing #{self.cycles} finished, vehicles green"
                          f" (at least {self.p.min_vehicle_green_s:.0f} s)")

        return events

    def status(self, now: float) -> dict:
        """Snapshot for the display, the ESP32 and the cloud dashboard."""
        rem = self.remaining_s(now)
        cd = self.countdown_s(now)
        walk_in = self.walk_in_s(now)
        return {
            "state": self.state,
            "signal": self.signal,
            "vehicle": self.vehicle_signal(now),
            "remaining_s": None if rem is None else round(rem, 1),
            "countdown_s": None if cd is None else round(cd, 1),
            "request_pending": self.request_pending,
            "request_source": self.request_source,
            "walk_in_s": None if walk_in is None else round(walk_in, 1),
            "cycles": self.cycles,
            "decision": self.decision.to_dict() if self.decision else None,
        }

    def _add_late_arrivals(self, pedestrians: list[Pedestrian], events: list[str]) -> None:
        """Late-arrival protection, part 2: someone not yet counted steps into the waiting
        zone during the steady green. Add them; if they are slower, the flashing green is
        extended. Adding people can only lower the slowest speed, so the time never shrinks."""
        new = [ped for ped in pedestrians
               if ped.arrives_in_s <= 0 and ped.track_id not in self.group]
        if not new:
            return
        for ped in new:
            self.group[ped.track_id] = ped
        self.late_count += len(new)
        old = self.decision
        self.decision = d = decide_timing(self.group.values(), self.p)
        ids = ", ".join(f"ID {ped.track_id}" for ped in new)
        if d.clearance_s > old.clearance_s:
            events.append(f"Late arrival {ids} (slowest now {d.slowest_speed_mps:.2f} m/s): "
                          f"flashing green extended {old.clearance_s:.1f} -> {d.clearance_s:.1f} s")
        else:
            events.append(f"Late arrival {ids}: counted, current time is enough")

    def _request(self, source: str, now: float, events: list[str]) -> None:
        self.request_pending = True
        self.request_source = source
        self.request_time = now
        events.append(f"Crossing requested ({source})")

    def _enter(self, state: str, start: float, phase_end: Optional[float]) -> None:
        self.state = state
        self.state_since = start
        self.phase_end = phase_end
