"""Resizable preview window that shows frames scaled to fit, without distortion.

Only the displayed copy is resized. The caller keeps working on the original frame,
so detection, tracking, speeds and calibration all stay in original camera pixels.

How it works: the window is created resizable (WINDOW_NORMAL), and every frame is
letterboxed into a canvas exactly the size of the window's current drawing area.
Because the canvas already matches the window, OpenCV does not stretch it, and the
image keeps its aspect ratio whatever size the window is.

Mouse positions reported by OpenCV are in canvas pixels; to_frame() converts them back
to original frame pixels, so click-based tools (calibrate.py) keep working.
"""
from __future__ import annotations

import cv2
import numpy as np

BAR_COLOUR = (0, 0, 0)  # letterbox bars


def parse_size(text: str) -> tuple[int, int]:
    """'1280x720' -> (1280, 720). For argparse."""
    try:
        w, h = (int(v) for v in text.lower().split("x"))
        if w > 0 and h > 0:
            return w, h
    except ValueError:
        pass
    raise ValueError(f"expected WIDTHxHEIGHT, e.g. 1280x720, got {text!r}")


def fit_size(w: int, h: int, max_w: int, max_h: int) -> tuple[int, int]:
    """Largest size with the aspect ratio of w x h that fits inside max_w x max_h."""
    scale = min(max_w / w, max_h / h)
    return max(1, round(w * scale)), max(1, round(h * scale))


class PreviewWindow:
    def __init__(self, name: str, size: tuple[int, int] = (1280, 720)) -> None:
        self.name = name
        self.max_size = size
        self._sized = False
        # mapping of the last frame shown: frame px = (canvas px - offset) / scale
        self.scale = 1.0
        self.offset = (0, 0)
        self.frame_size = (0, 0)
        cv2.namedWindow(name, cv2.WINDOW_NORMAL)

    def _canvas_size(self, w: int, h: int) -> tuple[int, int]:
        if not self._sized:
            # first frame: open the window at the frame's shape, fitted to max_size
            cw, ch = fit_size(w, h, *self.max_size)
            cv2.resizeWindow(self.name, cw, ch)
            self._sized = True
            return cw, ch
        try:
            _, _, cw, ch = cv2.getWindowImageRect(self.name)
        except cv2.error:
            cw = ch = -1
        if cw < 2 or ch < 2:  # minimised or not available on this backend
            cw, ch = fit_size(w, h, *self.max_size)
        return cw, ch

    def show(self, frame: np.ndarray) -> None:
        h, w = frame.shape[:2]
        cw, ch = self._canvas_size(w, h)
        nw, nh = fit_size(w, h, cw, ch)
        x0, y0 = (cw - nw) // 2, (ch - nh) // 2
        self.scale = nw / w
        self.offset = (x0, y0)
        self.frame_size = (w, h)

        if (nw, nh) == (w, h):
            resized = frame
        else:
            interp = cv2.INTER_AREA if nw < w else cv2.INTER_LINEAR
            resized = cv2.resize(frame, (nw, nh), interpolation=interp)
        if (nw, nh) == (cw, ch):
            canvas = resized
        else:
            canvas = np.full((ch, cw, 3), BAR_COLOUR, np.uint8)
            canvas[y0:y0 + nh, x0:x0 + nw] = resized
        cv2.imshow(self.name, canvas)

    def to_frame(self, x: int, y: int) -> tuple[int, int] | None:
        """Window (canvas) pixel -> original frame pixel, or None if on the bars."""
        w, h = self.frame_size
        if w == 0:
            return None
        fx = (x - self.offset[0]) / self.scale
        fy = (y - self.offset[1]) / self.scale
        if not (0 <= fx < w and 0 <= fy < h):
            return None
        return int(fx), int(fy)

    def set_mouse_callback(self, callback, param=None) -> None:
        """Like cv2.setMouseCallback, but x, y are given in original frame pixels.

        Events over the letterbox bars are not passed on.
        """
        def handler(event, x, y, flags, p):
            pt = self.to_frame(x, y)
            if pt is not None:
                callback(event, pt[0], pt[1], flags, p)
        cv2.setMouseCallback(self.name, handler, param)
