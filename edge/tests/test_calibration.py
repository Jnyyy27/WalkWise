"""Tests for the pixel <-> floor-metre calibration."""
import math
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np

from calibration import Calibration, in_zone, make_zone, points_look_valid, rect_world_points

W, L = 3.0, 2.0
CORNERS_PX = [(100, 420), (540, 420), (430, 180), (210, 180)]
H_TRUE = cv2.getPerspectiveTransform(np.float32(rect_world_points(W, L)),
                                     np.float32(CORNERS_PX))


def floor_to_px(x, y):
    u, v, w = H_TRUE @ np.array([x, y, 1.0])
    return u / w, v / w


def make():
    return Calibration.from_points(CORNERS_PX, W, L, (640, 480))


def test_round_trip_is_exact():
    c = make()
    for x, y in [(0.5, 0.5), (2.9, 1.7), (1.5, 1.0), (3.5, 2.5), (-0.5, 0.2)]:
        xm, ym = c.to_world(*floor_to_px(x, y))
        assert math.hypot(xm - x, ym - y) < 1e-9
        px = c.to_pixel(xm, ym)
        assert math.dist(px, floor_to_px(x, y)) < 1e-6


def test_perspective_is_corrected():
    """1 m far from the camera is fewer pixels than 1 m near it, but both map to 1 m."""
    c = make()
    near = (floor_to_px(1, 0.1), floor_to_px(2, 0.1))
    far = (floor_to_px(1, 1.9), floor_to_px(2, 1.9))
    assert math.dist(*far) < math.dist(*near)
    for a, b in (near, far):
        assert abs(math.dist(c.to_world(*a), c.to_world(*b)) - 1.0) < 1e-9


def test_corner_order_check():
    assert points_look_valid(CORNERS_PX)
    assert not points_look_valid([CORNERS_PX[i] for i in (0, 2, 1, 3)])


def test_resolution_change():
    c = make().adapted_to(1280, 960)
    px, py = floor_to_px(2.0, 1.5)
    xm, ym = c.to_world(px * 2, py * 2)
    assert abs(xm - 2.0) < 1e-9 and abs(ym - 1.5) < 1e-9


def test_save_and_load():
    c = make()
    path = Path(tempfile.mkdtemp()) / "calibration.json"
    c.save(path)
    c2 = Calibration.load(path)
    assert np.allclose(c.homography, c2.homography)
    assert c2.image_size == (640, 480) and c2.rect_size_m == (W, L)


def test_zones_saved_with_calibration():
    c = make()
    c.walking_zone = make_zone((2.0, 1.5), (0.0, 0.0))   # corners in any order
    c.waiting_zone = (2.2, 0.0, 3.0, 2.0)
    assert c.walking_zone == (0.0, 0.0, 2.0, 1.5)
    path = Path(tempfile.mkdtemp()) / "calibration.json"
    c.save(path)
    c2 = Calibration.load(path)
    assert c2.walking_zone == c.walking_zone and c2.waiting_zone == c.waiting_zone
    assert c2.adapted_to(1280, 960).waiting_zone == c.waiting_zone   # metres don't scale


def test_old_calibration_without_zones_loads():
    c = make()
    path = Path(tempfile.mkdtemp()) / "calibration.json"
    c.save(path)
    assert Calibration.load(path).walking_zone is None


def test_in_zone():
    assert in_zone((1, 1), None)
    assert in_zone((1, 1), (0, 0, 2, 2)) and not in_zone((3, 1), (0, 0, 2, 2))


if __name__ == "__main__":
    from run_tests import run_module
    run_module(sys.modules[__name__])
