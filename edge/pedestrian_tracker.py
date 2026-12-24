"""Pedestrian detection and multi-person tracking for WalkWise.

Pipeline per frame:
    1. YOLO detects people (COCO class 0) in the frame.
    2. ByteTrack links detections across frames so each pedestrian keeps a stable ID.
    3. For each track we record the foot point (bottom-centre of the bounding box),
       which is where the person touches the floor, and estimate walking speed from
       how far that point moves over a short time window.

Speeds are in pixels/second until a ``to_world`` function (from camera calibration)
is supplied; after that, positions are in metres and speeds are in metres/second.

With calibration, each track also remembers its *walking speed* (median speed while
moving) and when it stopped moving. People stop at the kerb before crossing, so their
current speed drops to ~0, but the crossing time must use how fast they actually walk.
"""
from __future__ import annotations

import math
import statistics
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Optional

from ultralytics import YOLO

import config
from calibration import Zone, in_zone

PERSON_CLASS_ID = 0  # "person" in the COCO dataset

# Maps an image point (pixels) to a floor point (e.g. metres).
WorldTransform = Callable[[float, float], tuple[float, float]]


@dataclass
class Track:
    """State of one tracked pedestrian."""

    track_id: int
    bbox: tuple[int, int, int, int]      # x1, y1, x2, y2 in pixels
    confidence: float
    foot_px: tuple[int, int]             # bottom-centre of the box in pixels
    position: tuple[float, float]        # foot point in output units (px or m)
    history: deque                       # recent (timestamp, x, y) in output units
    trail_px: deque                      # recent foot points in pixels (for drawing)
    first_seen: float
    last_seen: float
    speed: Optional[float] = None        # units/second, None until enough history
    velocity: Optional[tuple[float, float]] = None  # (vx, vy) units/second: speed + direction
    # --- only filled in when calibrated (metres) ---
    walking_speed: Optional[float] = None     # m/s, median of speeds while moving
    stationary_since: Optional[float] = None  # time they stopped moving (None = moving)
    walk_samples: deque = field(default_factory=lambda: deque(maxlen=90))


class PedestrianTracker:
    """Wraps YOLO + ByteTrack and keeps per-pedestrian history and speed."""

    def __init__(
        self,
        model_path: str = config.MODEL_PATH,
        img_size: int = config.IMG_SIZE,
        conf: float = config.CONF_THRESHOLD,
        tracker_cfg: str = config.TRACKER_CFG,
        speed_window_s: float = config.SPEED_WINDOW_S,
        min_speed_span_s: float = config.MIN_SPEED_SPAN_S,
        stale_after_s: float = config.STALE_AFTER_S,
        moving_speed: float = config.MOVING_SPEED_MPS,
        min_walk_samples: int = config.MIN_WALK_SAMPLES,
        to_world: Optional[WorldTransform] = None,
        walking_zone: Optional[Zone] = None,
    ) -> None:
        # model_path=None skips loading YOLO (used by tests that feed boxes via observe())
        self.model = YOLO(model_path) if model_path else None
        self.img_size = img_size
        self.conf = conf
        self.tracker_cfg = tracker_cfg
        self.speed_window_s = speed_window_s
        self.min_speed_span_s = min_speed_span_s
        self.stale_after_s = stale_after_s
        self.moving_speed = moving_speed
        self.min_walk_samples = min_walk_samples
        self.to_world = to_world
        self.walking_zone = walking_zone  # speed is only measured here (None = anywhere)
        self.tracks: dict[int, Track] = {}
        self.total_unique = 0

    @property
    def speed_unit(self) -> str:
        return "m/s" if self.to_world else "px/s"

    def update(self, frame, timestamp: Optional[float] = None) -> list[Track]:
        """Process one frame and return the pedestrians visible in it."""
        now = time.time() if timestamp is None else timestamp

        result = self.model.track(
            frame,
            persist=True,                # keep tracker state between calls
            classes=[PERSON_CLASS_ID],
            tracker=self.tracker_cfg,
            imgsz=self.img_size,
            conf=self.conf,
            verbose=False,
        )[0]

        visible: list[Track] = []
        boxes = result.boxes
        # boxes.id is None when no confirmed tracks exist in this frame
        if boxes is not None and boxes.id is not None:
            xyxy = boxes.xyxy.cpu().numpy()
            ids = boxes.id.int().cpu().tolist()
            confs = boxes.conf.cpu().tolist()
            for box, tid, c in zip(xyxy, ids, confs):
                visible.append(self.observe(tid, tuple(box), c, now))

        self._drop_stale(now)
        return visible

    def observe(self, tid: int, box: tuple[float, float, float, float], conf: float,
                now: float) -> Track:
        """Record one tracked detection: foot point, position, speed, walking state."""
        x1, y1, x2, y2 = box
        foot_px = (int((x1 + x2) / 2), int(y2))
        position = self.to_world(*foot_px) if self.to_world else foot_px

        track = self.tracks.get(tid)
        if track is None:
            track = Track(
                track_id=tid,
                bbox=(0, 0, 0, 0),
                confidence=0.0,
                foot_px=foot_px,
                position=position,
                history=deque(maxlen=120),
                trail_px=deque(maxlen=30),
                first_seen=now,
                last_seen=now,
            )
            self.tracks[tid] = track
            self.total_unique += 1

        track.bbox = (int(x1), int(y1), int(x2), int(y2))
        track.confidence = float(conf)
        track.foot_px = foot_px
        track.position = (float(position[0]), float(position[1]))
        track.last_seen = now
        track.history.append((now, track.position[0], track.position[1]))
        track.trail_px.append(foot_px)
        track.velocity = self._estimate_velocity(track.history, now)
        track.speed = None if track.velocity is None else math.hypot(*track.velocity)
        if self.to_world is not None:
            self._update_walking(track, now)
        return track

    def _estimate_velocity(self, history: deque, now: float
                           ) -> Optional[tuple[float, float]]:
        """Velocity = straight-line displacement / time over the recent window.

        Displacement (not summed path length) is used because bounding boxes jitter
        slightly every frame; summing tiny jitters would overestimate speed. Its length
        is the speed; its direction shows where the person is heading.
        """
        window = [p for p in history if now - p[0] <= self.speed_window_s]
        if len(window) < 2:
            return None
        t0, x0, y0 = window[0]
        t1, x1, y1 = window[-1]
        span = t1 - t0
        if span < self.min_speed_span_s:
            return None
        return (x1 - x0) / span, (y1 - y0) / span

    def _update_walking(self, track: Track, now: float) -> None:
        """Update the remembered walking speed and the standing-still timer."""
        if track.speed is None:
            return
        if track.speed >= self.moving_speed:
            track.stationary_since = None
            if not self._window_in_walking_zone(track, now):
                return  # moving, but not where we measure walking speed
            track.walk_samples.append(track.speed)
            if len(track.walk_samples) >= self.min_walk_samples:
                # median ignores the odd jumpy sample (e.g. a bounding-box glitch)
                track.walking_speed = statistics.median(track.walk_samples)
        elif track.stationary_since is None:
            track.stationary_since = now

    def _window_in_walking_zone(self, track: Track, now: float) -> bool:
        """True if the whole speed window (start and end) lies inside the walking zone."""
        if self.walking_zone is None:
            return True
        start = next(p for p in track.history if now - p[0] <= self.speed_window_s)
        return (in_zone(track.position, self.walking_zone)
                and in_zone((start[1], start[2]), self.walking_zone))

    def _drop_stale(self, now: float) -> None:
        stale = [tid for tid, t in self.tracks.items() if now - t.last_seen > self.stale_after_s]
        for tid in stale:
            del self.tracks[tid]
