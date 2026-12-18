"""Unit tests for the adaptive timing calculation and the signal state machine."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crossing_timing import (CLEARANCE, DONT_WALK, WALK, CrossingController, Pedestrian,
                             TimingParams, decide_timing, in_zone)

# Fixed parameters so tests don't change when config.py is tuned.
P = TimingParams(crossing_length_m=5.0, walk_start_s=4.0, buffer_s=1.0,
                 min_clearance_s=3.0, max_clearance_s=30.0, unknown_speed_mps=0.9,
                 baseline_speed_mps=1.2, min_dont_walk_s=5.0, auto_request=True,
                 request_dwell_s=2.0)


def approx(a, b, tol=0.01):
    return abs(a - b) <= tol


def test_slowest_pedestrian_sets_time():
    d = decide_timing([Pedestrian(1, 1.3), Pedestrian(2, 0.5), Pedestrian(3, 1.0)], P)
    assert d.slowest_id == 2 and d.slowest_measured
    assert approx(d.clearance_s, 5.0 / 0.5 + 1.0)        # 11 s
    assert approx(d.total_s, 4.0 + 11.0)                 # 15 s
    assert approx(d.baseline_total_s, 4.0 + 5.0 / 1.2 + 1.0)
    assert d.pedestrian_count == 3 and not d.capped


def test_fast_group_gets_shorter_time_than_fixed():
    d = decide_timing([Pedestrian(1, 1.5), Pedestrian(2, 1.4)], P)
    assert d.total_s < d.baseline_total_s


def test_unmeasured_person_uses_cautious_default():
    d = decide_timing([Pedestrian(1, 1.3), Pedestrian(2, None)], P)
    assert d.slowest_id == 2 and not d.slowest_measured
    assert d.slowest_speed_mps == 0.9 and d.unmeasured_count == 1


def test_no_pedestrians_uses_default():
    d = decide_timing([], P)
    assert d.slowest_id is None and d.slowest_speed_mps == 0.9


def test_limits():
    very_slow = decide_timing([Pedestrian(1, 0.05)], P)
    assert very_slow.clearance_s == 30.0 and very_slow.capped
    very_fast = decide_timing([Pedestrian(1, 10.0)], P)
    assert very_fast.clearance_s == 3.0 and not very_fast.capped


def test_in_zone():
    assert in_zone((1, 1), None)
    assert in_zone((1, 1), (0, 0, 2, 2))
    assert not in_zone((3, 1), (0, 0, 2, 2))


def run_until(ctrl, t0, t1, peds, step=0.1):
    t, events = t0, []
    while t <= t1 + 1e-9:
        events += ctrl.update(t, peds)
        t = round(t + step, 6)
    return events


def test_full_cycle_with_button():
    c = CrossingController(P)
    peds = [Pedestrian(1, 0.5)]
    c.update(0.0, peds)
    assert c.state == DONT_WALK and not c.request_pending

    c.update(1.0, peds, button=True)          # pressed during minimum red time
    assert c.request_pending and c.state == DONT_WALK

    run_until(c, 1.1, 5.0, peds)              # red has lasted 5 s -> WALK
    assert c.state == WALK and approx(c.decision.total_s, 15.0)

    run_until(c, 5.1, 9.0, peds)              # WALK lasts 4 s
    assert c.state == CLEARANCE

    run_until(c, 9.1, 19.9, peds)             # CLEARANCE lasts 11 s
    assert c.state == CLEARANCE
    run_until(c, 20.0, 20.1, peds)
    assert c.state == DONT_WALK and c.cycles == 1 and not c.request_pending


def test_countdown_for_display():
    c = CrossingController(P)
    c.update(0.0, [Pedestrian(1, 0.5)], button=True)
    assert c.countdown_s(1.0) is None                    # red: nothing to count down
    run_until(c, 0.1, 5.0, [Pedestrian(1, 0.5)])         # WALK starts at 5.0 (15 s total)
    assert approx(c.countdown_s(5.0), 15.0)
    assert approx(c.countdown_s(7.0), 13.0)              # WALK: 2 s left + 11 s clearance
    run_until(c, 5.1, 10.0, [Pedestrian(1, 0.5)])        # now in CLEARANCE
    assert c.state == CLEARANCE and approx(c.countdown_s(10.0), 10.0)
    assert c.status(10.0)["countdown_s"] == 10.0


def test_auto_request_after_waiting():
    c = CrossingController(P)
    c.update(0.0, [Pedestrian(1, 1.0, waiting_for_s=1.0)])
    assert not c.request_pending                         # not waited long enough
    c.update(0.5, [Pedestrian(1, 1.0, waiting_for_s=2.5)])
    assert c.request_pending and c.request_source == "auto"


def test_no_request_no_walk():
    c = CrossingController(P)
    run_until(c, 0.0, 20.0, [Pedestrian(1, 1.0)])        # walking past, never waiting
    assert c.state == DONT_WALK and c.cycles == 0


def test_timing_locked_when_walk_starts():
    """A slower person arriving during WALK does not change the current cycle."""
    c = CrossingController(P)
    c.update(0.0, [Pedestrian(1, 1.2)], button=True)
    run_until(c, 0.1, 5.0, [Pedestrian(1, 1.2)])
    total = c.decision.total_s
    c.update(5.5, [Pedestrian(1, 1.2), Pedestrian(2, 0.4)])
    assert c.decision.total_s == total


if __name__ == "__main__":
    from run_tests import run_module
    run_module(sys.modules[__name__])
