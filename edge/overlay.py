"""Drawing helpers for the live WalkWise camera view."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

import cv2
import numpy as np

if TYPE_CHECKING:  # type hints only; avoids loading YOLO in tools like calibrate.py
    from calibration import Calibration
    from pedestrian_tracker import Track

FONT = cv2.FONT_HERSHEY_SIMPLEX


def _px(p: tuple[float, float]) -> tuple[int, int]:
    return int(round(p[0])), int(round(p[1]))


def draw_floor(frame, calib: Calibration, grid_step_m: float = 0.5) -> None:
    """Draw the calibrated floor rectangle with a metre grid projected into the image.

    If the calibration is good, the grid lines follow the floor markings and squares
    look equally sized on the real floor.
    """
    w_m, l_m = calib.rect_size_m
    grid = (170, 170, 170)

    def line(p, q, colour, thickness):
        cv2.line(frame, _px(calib.to_pixel(*p)), _px(calib.to_pixel(*q)), colour,
                 thickness, cv2.LINE_AA)

    x = grid_step_m
    while x < w_m - 1e-6:
        line((x, 0), (x, l_m), grid, 1)
        x += grid_step_m
    y = grid_step_m
    while y < l_m - 1e-6:
        line((0, y), (w_m, y), grid, 1)
        y += grid_step_m

    corners = [(0, 0), (w_m, 0), (w_m, l_m), (0, l_m)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        line(a, b, (0, 215, 255), 2)
    cv2.putText(frame, "A (0,0)", _px(calib.to_pixel(0, 0)), FONT, 0.5, (0, 215, 255), 2)


def _colour_for(track_id: int) -> tuple[int, int, int]:
    """Stable, distinct BGR colour per track ID."""
    palette = [
        (0, 200, 0), (255, 128, 0), (0, 128, 255), (200, 0, 200),
        (0, 220, 220), (255, 0, 0), (128, 0, 255), (0, 255, 128),
    ]
    return palette[track_id % len(palette)]


def _label(frame, text: str, x: int, y_bottom: int, colour) -> int:
    """Filled label whose bottom edge is at y_bottom; returns its top y."""
    (tw, th), _ = cv2.getTextSize(text, FONT, 0.5, 1)
    top = y_bottom - th - 8
    cv2.rectangle(frame, (x, top), (x + tw + 6, y_bottom), colour, -1)
    cv2.putText(frame, text, (x + 3, y_bottom - 5), FONT, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    return top


def draw_tracks(frame, tracks: list[Track], unit: str,
                slowest_id: int | None = None) -> None:
    """Box per person with ID and current speed; the slowest one is marked."""
    for t in tracks:
        colour = _colour_for(t.track_id)
        x1, y1, x2, y2 = t.bbox
        cv2.rectangle(frame, (x1, y1), (x2, y2), colour, 2)
        speed = f"{t.speed:.2f} {unit}" if t.speed is not None else "measuring..."
        top = _label(frame, f"ID {t.track_id} | {speed}", x1, y1, colour)
        if slowest_id is not None and t.track_id == slowest_id:
            _label(frame, "SLOWEST", x1, top, (0, 0, 200))
        cv2.circle(frame, t.foot_px, 5, (0, 0, 255), -1)


WALKING_ZONE_COLOUR = (255, 0, 200)   # purple
WAITING_ZONE_COLOUR = (255, 255, 0)   # cyan


def draw_zone(frame, calib: Calibration, zone: tuple, label: str, colour) -> None:
    """Outline a floor zone (metres) on the image, with a label."""
    x0, y0, x1, y1 = zone
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pts = [_px(calib.to_pixel(*c)) for c in corners]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        cv2.line(frame, a, b, colour, 2, cv2.LINE_AA)
    cx = sum(p[0] for p in pts) // 4
    cy = sum(p[1] for p in pts) // 4
    (tw, _), _ = cv2.getTextSize(label, FONT, 0.5, 2)
    org = (cx - tw // 2, cy + 5)
    cv2.putText(frame, label, org, FONT, 0.5, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(frame, label, org, FONT, 0.5, colour, 2, cv2.LINE_AA)


def draw_zones(frame, calib: Calibration, walking_zone, waiting_zone) -> None:
    if walking_zone:
        draw_zone(frame, calib, walking_zone, "WALKING ZONE", WALKING_ZONE_COLOUR)
    if waiting_zone:
        draw_zone(frame, calib, waiting_zone, "WAITING ZONE", WAITING_ZONE_COLOUR)


def _zone_status(t, now, walking_zone, waiting_zone, in_zone) -> str:
    """Where a person is and what they are doing, for the side panel."""
    if waiting_zone is None or in_zone(t.position, waiting_zone):
        if t.stationary_since is not None:
            return f"WAITING {now - t.stationary_since:.0f}s"
        return "at kerb" if waiting_zone else "moving"
    if t.stationary_since is not None:
        return "standing"
    if walking_zone is not None and in_zone(t.position, walking_zone):
        return "walking"
    return "passing"


PANEL_W = 320
SIGNAL_COLOURS = {"RED": (0, 0, 200), "GREEN": (0, 170, 0), "GREEN_FLASHING": (0, 170, 0)}
VEHICLE_COLOURS = {"GREEN": (0, 200, 0), "AMBER": (0, 190, 255), "RED": (0, 0, 230)}


def side_panel(height: int, controller, tracks: list[Track], now: float,
               walking_zone=None, waiting_zone=None, notes: list[str] | None = None
               ) -> np.ndarray:
    """Information panel shown to the right of the video: signal, timing, pedestrians."""
    from calibration import in_zone  # local imports keep overlay.py light
    from crossing_timing import DONT_WALK, WALK

    panel = np.full((height, PANEL_W, 3), 30, np.uint8)
    white, grey, red = (255, 255, 255), (170, 170, 170), (80, 80, 255)
    y = 0

    def put(text, colour=white, scale=0.5, thick=1, dy=22, x=12):
        nonlocal y
        y += dy
        cv2.putText(panel, text, (x, y), FONT, scale, colour, thick, cv2.LINE_AA)

    # --- signal -----------------------------------------------------------------
    st, d = controller.state, controller.decision
    rem = controller.remaining_s(now)
    flash_off = controller.signal == "GREEN_FLASHING" and int(now * 2) % 2 == 1
    cv2.rectangle(panel, (0, 0), (PANEL_W, 70),
                  (60, 60, 60) if flash_off else SIGNAL_COLOURS[controller.signal], -1)
    title = {DONT_WALK: "DON'T WALK", WALK: "WALK"}.get(st, "WALK - CLEARING")
    put(title, white, 0.85, 2, dy=32)
    if rem is not None:
        put(f"{rem:.0f} s left", white, 0.6, 1, dy=26)
    y = 70

    # --- vehicles (modelled: no vehicle lights in the hardware) -------------------------
    veh = controller.vehicle_signal(now)
    put("Vehicles:", grey, 0.5, 1)
    cv2.circle(panel, (110, y - 5), 7, VEHICLE_COLOURS[veh], -1, cv2.LINE_AA)
    detail = veh
    if veh == "GREEN":
        left = controller.vehicle_green_remaining_s(now)
        detail += f" (min {left:.0f} s more)" if left > 0 else " (min time done)"
    elif veh == "RED" and st == DONT_WALK:
        detail = "ALL-RED"
    cv2.putText(panel, detail, (124, y), FONT, 0.5, white, 1, cv2.LINE_AA)

    if st == DONT_WALK:
        if controller.request_pending:
            wait = math.ceil(controller.walk_in_s(now))  # never shows "0 s" before WALK
            put(f"Request ({controller.request_source}): WALK in {wait} s", (0, 215, 255))
        else:
            put("Waiting for a crossing request", grey)

    # --- timing decision ----------------------------------------------------------
    put("CROSSING TIME" + (" (last crossing)" if st == DONT_WALK and d else ""),
        grey, 0.45, dy=30)
    if d:
        who = f"ID {d.slowest_id}" if d.slowest_id is not None else "none detected"
        assumed = " (assumed)" if not d.slowest_measured else ""
        put(f"Group size: {d.pedestrian_count}")
        put(f"Slowest: {d.slowest_speed_mps:.2f} m/s{assumed} [{who}]")
        put(f"WalkWise: {d.total_s:5.1f} s", (0, 230, 0), 0.6, 2, dy=28)
        put(f"Fixed:    {d.baseline_total_s:5.1f} s", grey, 0.6, 1, dy=24)
        extra = controller.predicted_count + controller.late_count
        if extra:
            ext = controller.extended_s
            put(f"Late arrivals counted: {extra}" + (f" (+{ext:.1f} s)" if ext > 0 else ""),
                (0, 215, 255))
        if d.capped:
            put("Capped at maximum time", red)
    else:
        put("No crossing yet", grey)

    # --- pedestrians ------------------------------------------------------------------
    put("PEDESTRIANS  walk speed  status", grey, 0.45, dy=30)
    slowest_id = d.slowest_id if (d and st != DONT_WALK) else None
    for t in sorted(tracks, key=lambda t: t.track_id):
        if y > height - 50 - 20 * len(notes or []):
            put("...", grey)
            break
        if t.walking_speed is not None:
            walk = f"{t.walking_speed:.2f} m/s"
        else:  # only "measuring" while they are actually moving
            walk = "measuring" if t.stationary_since is None else "-"
        status = _zone_status(t, now, walking_zone, waiting_zone, in_zone)
        if st != DONT_WALK and t.track_id in controller.group:
            status += " *"  # counted in the current crossing
        colour = red if t.track_id == slowest_id else _colour_for(t.track_id)
        put(f"ID {t.track_id:<3} {walk:<10} {status}", colour, 0.48)
    if st != DONT_WALK and tracks:
        put("* = counted in this crossing", grey, 0.42, dy=20)

    for i, note in enumerate(reversed(notes or [])):
        colour = (80, 80, 255) if ("OFFLINE" in note or "FIXED" in note) else (0, 215, 255)
        cv2.putText(panel, note, (12, height - 36 - 20 * i), FONT, 0.45, colour, 1,
                    cv2.LINE_AA)
    cv2.putText(panel, "C: request crossing (test)   Q: quit", (12, height - 12), FONT, 0.42,
                grey, 1, cv2.LINE_AA)
    return panel


def draw_trails(frame, tracker) -> None:
    """Draw recent foot-point paths (pixel space) for all live tracks."""
    for t in tracker.tracks.values():
        pts = list(t.trail_px)
        colour = _colour_for(t.track_id)
        for a, b in zip(pts, pts[1:]):
            cv2.line(frame, a, b, colour, 2)


def draw_hud(frame, count: int, total: int, fps: float) -> None:
    lines = [f"Pedestrians: {count}", f"Unique seen: {total}", f"FPS: {fps:.1f}"]
    for i, text in enumerate(lines):
        y = 28 + i * 26
        cv2.putText(frame, text, (10, y), FONT, 0.7, (0, 0, 0), 4)
        cv2.putText(frame, text, (10, y), FONT, 0.7, (255, 255, 255), 2)
