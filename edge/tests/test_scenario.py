"""End-to-end simulation of the classroom demo, without a camera or YOLO.

Three volunteers walk across a calibrated 3 m x 2 m floor area at 1.3, 1.0 and 0.5 m/s,
then stop at the kerb and wait. A simulated camera turns their floor positions into
pixel bounding boxes; everything after that is the real WalkWise code:
calibration -> tracker (speed, walking speed, waiting) -> crossing controller.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np

from calibration import Calibration, rect_world_points
from crossing_timing import CLEARANCE, DONT_WALK, WALK, CrossingController, TimingParams, \
    pedestrians_from_tracks
from pedestrian_tracker import PedestrianTracker

FPS = 15
W, L = 3.0, 2.0
CORNERS_PX = [(100, 420), (540, 420), (430, 180), (210, 180)]   # perspective view
H_TRUE = cv2.getPerspectiveTransform(np.float32(rect_world_points(W, L)),
                                     np.float32(CORNERS_PX))

# id: (walking speed m/s, lane y in metres)
VOLUNTEERS = {1: (1.3, 0.5), 2: (1.0, 1.0), 3: (0.5, 1.5)}
START_X, KERB_X = 0.2, 2.8

PARAMS = TimingParams(crossing_length_m=5.0, walk_start_s=4.0, buffer_s=1.0,
                      min_clearance_s=3.0, max_clearance_s=30.0, unknown_speed_mps=0.9,
                      baseline_speed_mps=1.2, min_vehicle_green_s=5.0, vehicle_amber_s=3.0,
                      all_red_s=1.0, auto_request=True, request_dwell_s=2.0)


def floor_to_box(x, y):
    """Simulated camera: a person standing at floor (x, y) -> pixel bounding box."""
    u, v, w = H_TRUE @ np.array([x, y, 1.0])
    fx, fy = u / w, v / w
    return (fx - 20, fy - 120, fx + 20, fy)


# Zone layout used by test_zones: walk along X, kerb at the far end.
WALKING_ZONE = (0.0, 0.0, 2.0, 2.0)
WAITING_ZONE = (2.2, 0.0, 3.0, 2.0)
BYSTANDER_ID, BYSTANDER_POS = 9, (1.0, 1.2)   # stands still in the walking zone


def simulate(duration_s=30.0, verbose=False, walking_zone=None, waiting_zone=None,
             bystander=False, kerb_x=KERB_X):
    calib = Calibration.from_points(CORNERS_PX, W, L, (640, 480))
    tracker = PedestrianTracker(model_path=None, to_world=calib.to_world,
                                walking_zone=walking_zone)
    ctrl = CrossingController(PARAMS)
    log = []
    for k in range(int(duration_s * FPS)):
        now = k / FPS
        tracks = []
        for tid, (speed, lane_y) in VOLUNTEERS.items():
            x = min(START_X + speed * now, kerb_x)  # walk, then wait at the kerb
            tracks.append(tracker.observe(tid, floor_to_box(x, lane_y), 0.9, now))
        if bystander:
            tracks.append(tracker.observe(BYSTANDER_ID, floor_to_box(*BYSTANDER_POS), 0.9, now))
        waiting = pedestrians_from_tracks(tracks, now, waiting_zone)
        for event in ctrl.update(now, waiting):
            log.append((now, event))
            if verbose:
                print(f"  t={now:5.2f}s  {event}")
    return tracker, ctrl, log


def test_classroom_demo():
    tracker, ctrl, log = simulate()

    # walking speeds remembered after everyone stopped at the kerb
    for tid, (true_speed, _) in VOLUNTEERS.items():
        ws = tracker.tracks[tid].walking_speed
        assert ws is not None and abs(ws - true_speed) / true_speed < 0.1, (tid, ws)
        assert tracker.tracks[tid].speed < 0.2          # currently standing still

    d = ctrl.decision
    assert d is not None and d.pedestrian_count == 3
    assert d.slowest_id == 3 and d.slowest_measured
    assert 14.0 <= d.total_s <= 16.0, d.total_s         # ideal 4 + 5/0.5 + 1 = 15 s
    assert d.total_s > d.baseline_total_s                # slow walker gets more time

    events = [e for _, e in log]
    assert events[0].startswith("Crossing requested (auto)")
    assert any(e.startswith("WALK") for e in events)
    assert any(e.startswith("CLEARANCE") for e in events)
    assert ctrl.cycles >= 1


def test_zones():
    """Speed measured only in the walking zone; only the kerb group counts."""
    # 1) a bystander standing in the walking zone alone must never request a crossing
    calib = Calibration.from_points(CORNERS_PX, W, L, (640, 480))
    tracker = PedestrianTracker(model_path=None, to_world=calib.to_world,
                                walking_zone=WALKING_ZONE)
    ctrl = CrossingController(PARAMS)
    for k in range(10 * FPS):
        now = k / FPS
        t = tracker.observe(BYSTANDER_ID, floor_to_box(*BYSTANDER_POS), 0.9, now)
        ctrl.update(now, pedestrians_from_tracks([t], now, WAITING_ZONE))
    assert not ctrl.request_pending and ctrl.cycles == 0

    # 2) volunteers walk through the walking zone and stop inside the waiting zone
    tracker, ctrl, log = simulate(walking_zone=WALKING_ZONE, waiting_zone=WAITING_ZONE,
                                  bystander=True, kerb_x=2.6)
    for tid, (true_speed, _) in VOLUNTEERS.items():
        ws = tracker.tracks[tid].walking_speed
        assert ws is not None and abs(ws - true_speed) / true_speed < 0.1, (tid, ws)
    d = ctrl.decision
    assert d.pedestrian_count == 3, "bystander outside the waiting zone must not count"
    assert d.slowest_id == 3 and 14.0 <= d.total_s <= 16.0



def test_late_arrival_end_to_end():
    """A waits at the kerb; slow B is still in the walking zone when WALK starts but will
    reach the kerb within the steady green, so the crossing is timed for B."""
    calib = Calibration.from_points(CORNERS_PX, W, L, (640, 480))
    tracker = PedestrianTracker(model_path=None, to_world=calib.to_world,
                                walking_zone=WALKING_ZONE)
    ctrl = CrossingController(PARAMS)
    log = []
    for k in range(int(25 * FPS)):
        now = k / FPS
        a_x = min(START_X + 1.3 * now, 2.6)                 # A: fast, waits from ~1.8 s
        tracks = [tracker.observe(1, floor_to_box(a_x, 0.5), 0.9, now)]
        if now >= 6.0:                                       # B: appears later, 0.4 m/s
            b_x = min(START_X + 0.4 * (now - 6.0), 2.6)
            tracks.append(tracker.observe(2, floor_to_box(b_x, 1.5), 0.9, now))
        peds = pedestrians_from_tracks(tracks, now, WAITING_ZONE, WALKING_ZONE)
        for event in ctrl.update(now, peds):
            log.append((now, event))

    # request ~4.8 s, amber + all-red 4 s -> WALK at ~8.8 s (first crossing: no minimum
    # green); B is then at x ~1.3 m, about 2 s from the waiting zone -> counted in advance
    walk_t = next(t for t, e in log if e.startswith("WALK"))
    assert 8.0 <= walk_t <= 9.5, walk_t
    assert any(e.startswith("Arriving before the steady green ends: ID 2") for _, e in log)
    d = ctrl.decision
    assert set(ctrl.group) == {1, 2} and ctrl.predicted_count == 1
    assert d.slowest_id == 2 and abs(d.slowest_speed_mps - 0.4) < 0.04
    assert 16.5 <= d.total_s <= 18.5, d.total_s           # ideal 4 + 5/0.4 + 1 = 17.5 s
    assert not any("extended" in e for _, e in log)       # predicted, so no jump needed


if __name__ == "__main__":
    print("Simulated classroom demo (3 volunteers at 1.3, 1.0, 0.5 m/s):")
    tracker, ctrl, _ = simulate(verbose=True)
    for tid, t in sorted(tracker.tracks.items()):
        print(f"  ID {tid}: true {VOLUNTEERS[tid][0]:.2f} m/s, "
              f"measured walking speed {t.walking_speed:.3f} m/s")
    from run_tests import run_module
    run_module(sys.modules[__name__])
