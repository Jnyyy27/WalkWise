"""Unit tests for the adaptive timing calculation and the signal state machine."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dataclasses import replace

from crossing_timing import (CLEARANCE, DONT_WALK, WALK, CrossingController, Pedestrian,
                             TimingParams, decide_timing, in_zone, time_to_reach)

# Fixed parameters so tests don't change when config.py is tuned. No amber / all-red here,
# so the pedestrian timings are easy to follow; the vehicle phase has its own tests below.
P = TimingParams(crossing_length_m=5.0, walk_start_s=4.0, buffer_s=1.0,
                 min_clearance_s=3.0, max_clearance_s=30.0, unknown_speed_mps=0.9,
                 baseline_speed_mps=1.2, min_vehicle_green_s=5.0, vehicle_amber_s=0.0,
                 all_red_s=0.0, auto_request=True, request_dwell_s=2.0, late_arrivals=True)
# Realistic road: vehicles get at least 30 s green, then 3 s amber + 1 s all-red.
ROAD = replace(P, min_vehicle_green_s=30.0, vehicle_amber_s=3.0, all_red_s=1.0)


def approx(a, b, tol=0.01):
    return abs(a - b) <= tol


def running(params=P):
    """A controller in the middle of the day: a crossing has just finished, so the vehicles'
    minimum green applies from t = 0 (at start-up it does not, see the test below)."""
    c = CrossingController(params)
    c.cycles = 1
    return c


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
    c = running()
    peds = [Pedestrian(1, 0.5)]
    c.update(0.0, peds)
    assert c.state == DONT_WALK and not c.request_pending

    c.update(1.0, peds, button=True)          # pressed during vehicles' minimum green
    assert c.request_pending and c.state == DONT_WALK

    run_until(c, 1.1, 5.0, peds)              # red has lasted 5 s -> WALK
    assert c.state == WALK and approx(c.decision.total_s, 15.0)

    run_until(c, 5.1, 9.0, peds)              # WALK lasts 4 s
    assert c.state == CLEARANCE

    run_until(c, 9.1, 19.9, peds)             # CLEARANCE lasts 11 s
    assert c.state == CLEARANCE
    run_until(c, 20.0, 20.1, peds)
    assert c.state == DONT_WALK and c.cycles == 2 and not c.request_pending


def test_countdown_for_display():
    c = running()
    c.update(0.0, [Pedestrian(1, 0.5)], button=True)
    assert c.countdown_s(1.0) is None                    # red: nothing to count down
    run_until(c, 0.1, 5.0, [Pedestrian(1, 0.5)])         # WALK starts at 5.0 (15 s total)
    assert approx(c.countdown_s(5.0), 15.0)
    assert approx(c.countdown_s(7.0), 13.0)              # WALK: 2 s left + 11 s clearance
    run_until(c, 5.1, 10.0, [Pedestrian(1, 0.5)])        # now in CLEARANCE
    assert c.state == CLEARANCE and approx(c.countdown_s(10.0), 10.0)
    assert c.status(10.0)["countdown_s"] == 10.0


def test_auto_request_after_waiting():
    c = running()
    c.update(0.0, [Pedestrian(1, 1.0, waiting_for_s=1.0)])
    assert not c.request_pending                         # not waited long enough
    c.update(0.5, [Pedestrian(1, 1.0, waiting_for_s=2.5)])
    assert c.request_pending and c.request_source == "auto"


def test_no_request_no_walk():
    c = running()
    run_until(c, 0.0, 20.0, [Pedestrian(1, 1.0)])        # walking past, never waiting
    assert c.state == DONT_WALK and c.cycles == 1


def test_arrival_during_flashing_green_waits_for_next_crossing():
    """Late-arrival cut-off: someone reaching the kerb during CLEARANCE is not counted."""
    c = running()
    c.update(0.0, [Pedestrian(1, 1.2)], button=True)
    run_until(c, 0.1, 9.0, [Pedestrian(1, 1.2)])          # WALK 5-9 s, then CLEARANCE
    assert c.state == CLEARANCE
    total = c.decision.total_s
    run_until(c, 9.1, 10.0, [Pedestrian(1, 1.2), Pedestrian(2, 0.4)])
    assert c.decision.total_s == total and 2 not in c.group


def test_late_arrival_during_steady_green_extends_time():
    """Part 2: a slower person steps into the waiting zone 2 s into WALK."""
    c = running()
    c.update(0.0, [Pedestrian(1, 1.2)], button=True)
    run_until(c, 0.1, 5.0, [Pedestrian(1, 1.2)])          # WALK starts at 5 s
    assert approx(c.decision.clearance_s, 5.0 / 1.2 + 1.0)
    events = run_until(c, 5.1, 7.0, [Pedestrian(1, 1.2), Pedestrian(2, 0.5)])
    assert any("extended" in e for e in events)
    assert approx(c.decision.clearance_s, 5.0 / 0.5 + 1.0) and c.decision.slowest_id == 2
    assert c.late_count == 1 and approx(c.extended_s, (5.0 / 0.5) - (5.0 / 1.2))
    assert approx(c.countdown_s(7.0), 2.0 + 11.0)          # display jumps up to cover them
    run_until(c, 7.1, 9.0, [Pedestrian(1, 1.2), Pedestrian(2, 0.5)])
    assert c.state == CLEARANCE and approx(c.remaining_s(9.0), 11.0)


def test_faster_late_arrival_does_not_change_time():
    c = running()
    c.update(0.0, [Pedestrian(1, 0.6)], button=True)
    run_until(c, 0.1, 5.0, [Pedestrian(1, 0.6)])
    total = c.decision.total_s
    run_until(c, 5.1, 6.0, [Pedestrian(1, 0.6), Pedestrian(2, 1.4)])
    assert c.decision.total_s == total and c.late_count == 1 and c.extended_s == 0


def test_approaching_pedestrian_counted_at_walk_start():
    """Part 1: someone 3.3 s from the kerb when WALK starts is timed for from the start."""
    c = running()
    waiting = Pedestrian(1, 1.2, waiting_for_s=5.0)
    near = Pedestrian(2, 0.6, arrives_in_s=3.3)            # arrives before WALK ends (4 s)
    far = Pedestrian(3, 0.3, arrives_in_s=6.0)             # arrives during flashing: not counted
    c.update(0.0, [waiting], button=True)
    run_until(c, 0.1, 5.0, [waiting, near, far])
    assert c.state == WALK and set(c.group) == {1, 2} and c.predicted_count == 1
    assert c.decision.slowest_id == 2 and approx(c.decision.clearance_s, 5.0 / 0.6 + 1.0)


def test_approaching_people_cannot_request():
    c = running()
    run_until(c, 0.0, 10.0, [Pedestrian(1, 1.0, waiting_for_s=9.0, arrives_in_s=2.0)])
    assert not c.request_pending


def test_late_arrival_protection_can_be_switched_off():
    c = running(replace(P, late_arrivals=False))
    c.update(0.0, [Pedestrian(1, 1.2)], button=True)
    run_until(c, 0.1, 5.0, [Pedestrian(1, 1.2), Pedestrian(2, 0.6, arrives_in_s=2.0)])
    total = c.decision.total_s
    run_until(c, 5.1, 6.0, [Pedestrian(1, 1.2), Pedestrian(2, 0.6)])
    assert c.decision.total_s == total and set(c.group) == {1}


def test_time_to_reach():
    kerb = (2.0, 0.0, 3.0, 2.0)
    assert approx(time_to_reach((0.0, 1.0), (1.0, 0.0), kerb), 2.0)   # 2 m away at 1 m/s
    assert time_to_reach((0.0, 1.0), (-1.0, 0.0), kerb) is None       # walking away
    assert time_to_reach((0.0, 5.0), (1.0, 0.0), kerb) is None        # passing beside it
    assert approx(time_to_reach((0.0, 3.0), (1.0, -1.0), kerb), 2.0)  # diagonal approach


def test_first_request_after_startup_does_not_wait_for_minimum_green():
    """Before the first crossing vehicles have had green all along: only amber + all-red."""
    c = CrossingController(ROAD)
    c.update(0.0, [])
    c.update(1.0, [Pedestrian(1, 1.2)], button=True)
    assert c.vehicle_signal(1.0) == "AMBER" and approx(c.walk_in_s(1.0), 4.0)
    run_until(c, 1.1, 5.0, [Pedestrian(1, 1.2)])
    assert c.state == WALK
    run_until(c, 5.1, 20.0, [Pedestrian(1, 1.2)])         # crossing over (ends ~14.2 s)
    assert c.cycles == 1 and 20.0 < c.vehicle_green_remaining_s(20.0) < 30.0  # now it applies


def test_vehicle_phase_before_walk():
    """Request during the vehicles' minimum green: GREEN until 30 s, AMBER 3 s, ALL-RED 1 s."""
    c = running(ROAD)
    peds = [Pedestrian(1, 0.5)]
    c.update(0.0, peds)
    c.update(10.0, peds, button=True)
    assert c.request_pending and c.vehicle_signal(10.0) == "GREEN"
    assert approx(c.walk_in_s(10.0), 20.0 + 4.0)          # 20 s more green + amber + all-red

    run_until(c, 10.1, 29.9, peds)
    assert c.state == DONT_WALK and c.vehicle_signal(29.9) == "GREEN"
    run_until(c, 30.0, 30.0, peds)                        # minimum green over -> amber
    assert c.vehicle_signal(30.0) == "AMBER" and c.state == DONT_WALK
    run_until(c, 30.1, 32.9, peds)
    assert c.vehicle_signal(32.9) == "AMBER"
    run_until(c, 33.0, 33.9, peds)                        # all-red: nobody moves
    assert c.vehicle_signal(33.5) == "RED" and c.state == DONT_WALK and c.signal == "RED"
    run_until(c, 34.0, 34.0, peds)                        # pedestrians released
    assert c.state == WALK and c.vehicle_signal(34.0) == "RED"
    assert approx(c.countdown_s(34.0), 15.0)              # 4 s WALK + 11 s CLEARANCE

    run_until(c, 34.1, 49.0, peds)                        # crossing over -> vehicles green
    assert c.state == DONT_WALK and c.vehicle_signal(49.0) == "GREEN"
    assert approx(c.vehicle_green_remaining_s(49.0), 30.0)


def test_request_after_minimum_green_stops_vehicles_at_once():
    c = running(ROAD)
    c.update(0.0, [])
    run_until(c, 0.1, 60.0, [])                            # long quiet period, no request
    assert c.vehicle_signal(60.0) == "GREEN" and c.cycles == 1
    c.update(60.1, [Pedestrian(1, 1.2)], button=True)
    assert c.vehicle_signal(60.1) == "AMBER"
    run_until(c, 60.2, 64.1, [Pedestrian(1, 1.2)])
    assert c.state == WALK


def test_status_and_crossing_event():
    c = running(ROAD)
    peds = [Pedestrian(1, 1.3), Pedestrian(2, 0.6), Pedestrian(3, None)]
    c.update(0.0, peds)
    c.update(5.0, peds, button=True, source="auto")
    st = c.status(5.0)
    assert st["vehicle"] == "GREEN" and st["request_pending"] and approx(st["walk_in_s"], 29.0)
    assert c.pop_new_crossing() is None                   # no crossing started yet

    run_until(c, 5.1, 34.0, peds)
    assert c.state == WALK and c.pop_new_crossing() is None     # group may still grow
    run_until(c, 34.1, 38.0, peds)                              # steady green over
    assert c.state == CLEARANCE
    event = c.pop_new_crossing()
    assert event is not None and c.pop_new_crossing() is None   # delivered once
    assert event["late_arrivals"] == 0 and event["extended_s"] == 0
    assert event["crossing"] == 2 and event["request_source"] == "auto"
    assert approx(event["wait_s"], 29.0)                  # requested at 5 s, WALK at 34 s
    assert event["pedestrian_count"] == 3 and event["unmeasured_count"] == 1
    assert event["speeds_mps"] == [1.3, 0.6, None]
    assert event["slowest_id"] == 2 and approx(event["total_s"], 4.0 + 5.0 / 0.6 + 1.0)


if __name__ == "__main__":
    from run_tests import run_module
    run_module(sys.modules[__name__])
