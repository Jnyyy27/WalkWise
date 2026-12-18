"""Camera-to-floor calibration for WalkWise.

A camera looking down at an angle sees the floor in perspective: one metre near the
camera covers more pixels than one metre far away. A *homography* (a 3x3 matrix) undoes
that perspective for points that lie on the floor plane, which is why the tracker uses
each pedestrian's foot point.

Calibration: tape a rectangle of known size (e.g. 3 m x 2 m) on the floor and click its
four corners in the image (see ``calibrate.py``). The floor coordinate system is then:

        D (0, L) ----------- C (W, L)
          |                    |
          |      floor         |       W = rectangle width  (metres)
          |                    |       L = rectangle length (metres)
        A (0, 0) ----------- B (W, 0)

A is the origin, X runs from A towards B, and Y runs from A towards D.

The calibration also stores two floor zones (rectangles in metres, drawn in calibrate.py):
    walking zone - where people walk towards the crossing; walking speed is measured here
    waiting zone - the kerb; people standing here are waiting to cross
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

CORNER_LABELS = ("A", "B", "C", "D")

# A floor zone: (x_min, y_min, x_max, y_max) in metres.
Zone = tuple[float, float, float, float]


def make_zone(p: tuple[float, float], q: tuple[float, float]) -> Zone:
    """Zone from any two opposite corners (in metres)."""
    return (round(min(p[0], q[0]), 3), round(min(p[1], q[1]), 3),
            round(max(p[0], q[0]), 3), round(max(p[1], q[1]), 3))


def rect_world_points(width_m: float, length_m: float) -> list[tuple[float, float]]:
    """Floor coordinates (metres) of corners A, B, C, D."""
    return [(0.0, 0.0), (width_m, 0.0), (width_m, length_m), (0.0, length_m)]


@dataclass
class Calibration:
    """Maps image pixels to floor metres and back."""

    homography: np.ndarray                    # 3x3, image pixels -> floor metres
    image_size: tuple[int, int]               # (width, height) of the frames it applies to
    rect_size_m: tuple[float, float]          # (W, L) of the calibration rectangle
    image_points: list[tuple[float, float]]   # clicked pixel positions of A, B, C, D
    walking_zone: Optional[Zone] = None       # speed is measured here (None = anywhere)
    waiting_zone: Optional[Zone] = None       # kerb where people wait (None = anywhere)
    _inverse: np.ndarray = field(init=False, repr=False, default=None)

    def __post_init__(self) -> None:
        self.homography = np.asarray(self.homography, dtype=np.float64).reshape(3, 3)
        self._inverse = np.linalg.inv(self.homography)

    # --- construction --------------------------------------------------------------

    @classmethod
    def from_points(
        cls,
        image_points: list[tuple[float, float]],
        width_m: float,
        length_m: float,
        image_size: tuple[int, int],
    ) -> "Calibration":
        """Build a calibration from the four clicked corners A, B, C, D."""
        if len(image_points) != 4:
            raise ValueError("Exactly four corner points (A, B, C, D) are required")
        src = np.asarray(image_points, dtype=np.float32)
        dst = np.asarray(rect_world_points(width_m, length_m), dtype=np.float32)
        h = cv2.getPerspectiveTransform(src, dst)
        return cls(h, tuple(image_size), (width_m, length_m),
                   [tuple(map(float, p)) for p in image_points])

    # --- conversions -----------------------------------------------------------------

    def to_world(self, x: float, y: float) -> tuple[float, float]:
        """Image pixel -> floor position in metres."""
        return _apply(self.homography, x, y)

    def to_pixel(self, x_m: float, y_m: float) -> tuple[float, float]:
        """Floor position in metres -> image pixel."""
        return _apply(self._inverse, x_m, y_m)

    def adapted_to(self, frame_width: int, frame_height: int) -> "Calibration":
        """Return a copy that works on frames of a different resolution.

        Only valid if the camera has not moved and only the capture resolution changed.
        """
        cw, ch = self.image_size
        if (cw, ch) == (frame_width, frame_height):
            return self
        sx, sy = cw / frame_width, ch / frame_height
        scale = np.diag([sx, sy, 1.0])  # new-resolution pixel -> calibration pixel
        pts = [(x / sx, y / sy) for x, y in self.image_points]
        return Calibration(self.homography @ scale, (frame_width, frame_height),
                           self.rect_size_m, pts, self.walking_zone, self.waiting_zone)

    # --- persistence -------------------------------------------------------------

    def save(self, path: str | Path) -> None:
        data = {
            "homography": self.homography.tolist(),
            "image_size": list(self.image_size),
            "rect_size_m": list(self.rect_size_m),
            "image_points": [list(p) for p in self.image_points],
            "corner_order": "A(0,0) B(W,0) C(W,L) D(0,L)",
            "walking_zone_m": list(self.walking_zone) if self.walking_zone else None,
            "waiting_zone_m": list(self.waiting_zone) if self.waiting_zone else None,
            "zone_format": "x_min, y_min, x_max, y_max (metres)",
        }
        Path(path).write_text(json.dumps(data, indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "Calibration":
        data = json.loads(Path(path).read_text())
        return cls(
            np.array(data["homography"], dtype=np.float64),
            tuple(data["image_size"]),
            tuple(data["rect_size_m"]),
            [tuple(p) for p in data["image_points"]],
            _zone(data.get("walking_zone_m")),
            _zone(data.get("waiting_zone_m")),
        )


def in_zone(position: tuple[float, float], zone: Optional[Zone]) -> bool:
    """True if a floor position (metres) is inside the zone. No zone = everywhere."""
    if zone is None:
        return True
    x, y = position
    x_min, y_min, x_max, y_max = zone
    return x_min <= x <= x_max and y_min <= y <= y_max


def _zone(value) -> Optional[Zone]:
    return tuple(float(v) for v in value) if value else None


def _apply(m: np.ndarray, x: float, y: float) -> tuple[float, float]:
    u, v, w = m @ np.array([x, y, 1.0])
    return float(u / w), float(v / w)


def points_look_valid(image_points: list[tuple[float, float]]) -> bool:
    """True if A-B-C-D form a convex quadrilateral (i.e. were clicked in order)."""
    pts = np.asarray(image_points, dtype=np.float32).reshape(-1, 1, 2)
    return len(image_points) == 4 and bool(cv2.isContourConvex(pts))
