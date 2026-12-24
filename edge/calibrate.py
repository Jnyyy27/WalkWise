"""WalkWise stage 4: calibrate the camera to the floor so speeds can be in m/s.

Setup:
    1. Fix the camera where it will stay for the demo (high up, looking down at the
       crossing area). Moving the camera afterwards means calibrating again.
    2. Tape a rectangle of known size on the floor, e.g. 3 m wide x 2 m long, ideally
       covering the area where people will walk.
    3. Run this tool and click the four corners in this order, going round the rectangle:

           D ------------ C
           |              |        A = origin (0, 0)
           |              |        A -> B is the width  (X axis)
           A ------------ B        A -> D is the length (Y axis)

Usage:
    python calibrate.py --width 3 --length 2                  # default webcam
    python calibrate.py --width 3 --length 2 --source 1       # another webcam
    python calibrate.py --width 3 --length 2 --source 192.168.1.20   # phone (IP Webcam)
    python calibrate.py --width 3 --length 2 --source walk.mp4
    python calibrate.py --width 3 --length 2 --image floor.jpg

    4. Draw the two zones (each by clicking two opposite corners on the floor):
           w  WALKING ZONE - the approach path; walking speed is measured here
           k  WAITING ZONE - the kerb; people standing here are waiting to cross
       Suggested layout (people walk towards the crossing):

           [ WALKING ZONE  ->  ->  -> ][ WAITING ZONE ][ CROSSING (road) ]

Controls (in the video window):
    left-click    place the next corner (A, B, C, D) or zone corner; the first click
                  freezes the frame
    right-click   measuring tape: click two floor points to see the distance between them
    w / k         draw the WALKING zone / WAITING (kerb) zone (after calibrating)
    space         freeze / unfreeze the video
    u             undo the last click
    r             reset everything
    s             save the calibration and zones (needs all four corners)
    q / Esc       quit
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import cv2

import config
from camera import VideoSource
from display import PreviewWindow, parse_size
from calibration import (CORNER_LABELS, Calibration, make_zone, points_look_valid,
                         rect_world_points)
from overlay import WAITING_ZONE_COLOUR, WALKING_ZONE_COLOUR, draw_floor, draw_zones

WINDOW = "WalkWise - Floor Calibration"
FONT = cv2.FONT_HERSHEY_SIMPLEX
YELLOW, RED, GREEN, CYAN, WHITE = (0, 215, 255), (0, 0, 255), (0, 200, 0), (255, 255, 0), (255, 255, 255)

ZONE_NAMES = {"walking": "WALKING ZONE", "waiting": "WAITING ZONE"}
ZONE_COLOURS = {"walking": WALKING_ZONE_COLOUR, "waiting": WAITING_ZONE_COLOUR}


class ClickState:
    def __init__(self) -> None:
        self.corners: list[tuple[int, int]] = []
        self.measure: list[tuple[int, int]] = []
        self.mouse: tuple[int, int] | None = None
        self.frozen = False
        self.mode = "corners"                       # or "walking" / "waiting"
        self.zone_clicks: list[tuple[int, int]] = []
        self.zones: dict[str, tuple | None] = {"walking": None, "waiting": None}


def on_mouse(event, x, y, _flags, st: ClickState) -> None:
    if event == cv2.EVENT_MOUSEMOVE:
        st.mouse = (x, y)
    elif event == cv2.EVENT_LBUTTONDOWN:
        if st.mode == "corners" and len(st.corners) < 4:
            st.corners.append((x, y))
        elif st.mode in ZONE_NAMES and len(st.zone_clicks) < 2:
            st.zone_clicks.append((x, y))
        st.frozen = True  # keep the image still while points are being placed
    elif event == cv2.EVENT_RBUTTONDOWN:
        if len(st.measure) >= 2:
            st.measure = []
        st.measure.append((x, y))


def text(img, msg: str, org: tuple[int, int], colour=WHITE, scale: float = 0.55) -> None:
    """Text with a dark outline so it stays readable on any background."""
    cv2.putText(img, msg, org, FONT, scale, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(img, msg, org, FONT, scale, colour, 1, cv2.LINE_AA)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="WalkWise floor calibration")
    p.add_argument("--width", type=float, required=True,
                   help="real length of side A-B of the taped rectangle, in metres")
    p.add_argument("--length", type=float, required=True,
                   help="real length of side A-D of the taped rectangle, in metres")
    p.add_argument("--source", default=str(config.CAMERA_SOURCE),
                   help="webcam index (0, 1, ...), phone IP / stream URL, or video file")
    p.add_argument("--image", default=None, help="calibrate from a still image instead")
    p.add_argument("--out", default=config.CALIBRATION_FILE, help="where to save the JSON")
    p.add_argument("--display", type=parse_size, default=config.DISPLAY_SIZE,
                   metavar="WxH", help="initial preview window size, e.g. 1280x720")
    args = p.parse_args()
    if args.width <= 0 or args.length <= 0:
        p.error("--width and --length must be positive")
    return args


def main() -> None:
    args = parse_args()
    world = rect_world_points(args.width, args.length)

    cap = None
    still = None
    if args.image:
        still = cv2.imread(args.image)
        if still is None:
            raise SystemExit(f"Could not read image: {args.image}")
    else:
        try:
            cap = VideoSource(args.source)
        except RuntimeError as e:
            raise SystemExit(str(e))

    st = ClickState()
    # Scaled-to-fit preview; the mouse callback receives original frame pixels, so the
    # saved calibration is independent of the window size.
    preview = PreviewWindow(WINDOW, args.display)
    preview.set_mouse_callback(on_mouse, st)

    frame = None
    saved = False
    try:
        while True:
            if still is not None:
                frame = still
            elif frame is None or not st.frozen:
                ok, f, _ = cap.read()
                if not ok:
                    if cap.is_live:
                        raise SystemExit("Camera stopped sending frames")
                    cap.rewind()  # loop video files
                    continue
                frame = f

            h, w = frame.shape[:2]
            view = frame.copy()

            calib = None
            valid = True
            if len(st.corners) == 4:
                valid = points_look_valid(st.corners)
                if valid:
                    calib = Calibration.from_points(st.corners, args.width, args.length, (w, h))
                    draw_floor(view, calib, config.GRID_STEP_M)

            # zones: two clicks = two opposite corners on the floor
            if calib and st.mode in ZONE_NAMES:
                if len(st.zone_clicks) == 2:
                    a, b = (calib.to_world(*c) for c in st.zone_clicks)
                    st.zones[st.mode] = make_zone(a, b)
                    print(f"{ZONE_NAMES[st.mode]}: {st.zones[st.mode]} m")
                    st.mode, st.zone_clicks, saved = "corners", [], False
                elif len(st.zone_clicks) == 1 and st.mouse:  # live preview while choosing
                    a, b = calib.to_world(*st.zone_clicks[0]), calib.to_world(*st.mouse)
                    tmp = {"walking": None, "waiting": None, st.mode: make_zone(a, b)}
                    draw_zones(view, calib, tmp["walking"], tmp["waiting"])
            if calib:
                draw_zones(view, calib, st.zones["walking"], st.zones["waiting"])
            for c in st.zone_clicks:
                cv2.circle(view, c, 5, ZONE_COLOURS.get(st.mode, CYAN), -1)

            # clicked corners and the edges between them
            for a, b in zip(st.corners, st.corners[1:]):
                cv2.line(view, a, b, YELLOW, 1, cv2.LINE_AA)
            for i, p in enumerate(st.corners):
                cv2.circle(view, p, 6, YELLOW, -1)
                text(view, CORNER_LABELS[i], (p[0] + 8, p[1] - 8), YELLOW, 0.7)

            # status line
            if len(st.corners) < 4:
                i = len(st.corners)
                x_m, y_m = world[i]
                text(view, f"Click corner {CORNER_LABELS[i]}  (X={x_m:.2f} m, Y={y_m:.2f} m)",
                     (10, 25), YELLOW, 0.65)
            elif not valid:
                text(view, "Corners cross over - click A, B, C, D in order round the "
                           "rectangle. Press r to reset.", (10, 25), RED, 0.55)
            elif st.mode in ZONE_NAMES:
                n = len(st.zone_clicks) + 1
                text(view, f"{ZONE_NAMES[st.mode]}: click corner {n} of 2 (opposite corners)",
                     (10, 25), ZONE_COLOURS[st.mode], 0.6)
            else:
                missing = [ZONE_NAMES[z] for z, v in st.zones.items() if v is None]
                msg = ("Calibrated. Draw zones: w = walking, k = waiting. Then s to save."
                       if missing else "Calibrated with both zones. Press s to save.")
                text(view, msg, (10, 25), GREEN, 0.55)
            if saved:
                text(view, f"Saved to {Path(args.out).name}", (10, 50), GREEN, 0.6)

            # live floor coordinates under the mouse
            if calib and st.mouse:
                x_m, y_m = calib.to_world(*st.mouse)
                text(view, f"X={x_m:.2f} m  Y={y_m:.2f} m",
                     (st.mouse[0] + 12, st.mouse[1] + 20), CYAN, 0.5)

            # measuring tape (right-clicks)
            for p in st.measure:
                cv2.circle(view, p, 5, CYAN, -1)
            if len(st.measure) == 2:
                p, q = st.measure
                cv2.line(view, p, q, CYAN, 2, cv2.LINE_AA)
                if calib:
                    (x0, y0), (x1, y1) = calib.to_world(*p), calib.to_world(*q)
                    dist = math.hypot(x1 - x0, y1 - y0)
                    mid = ((p[0] + q[0]) // 2 + 8, (p[1] + q[1]) // 2 - 8)
                    text(view, f"{dist:.2f} m", mid, CYAN, 0.7)

            frozen = "FROZEN" if (st.frozen or still is not None) else "LIVE"
            text(view, f"[{frozen}] L-click: point  R-click: measure  w/k: zones  "
                       "space: freeze  u: undo  r: reset  s: save  q: quit", (10, h - 12),
                 WHITE, 0.42)

            preview.show(view)
            key = cv2.waitKey(15) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord(" "):
                st.frozen = not st.frozen
            elif key in (ord("w"), ord("k")):
                if calib is None:
                    print("Place the four calibration corners before drawing zones.")
                else:
                    st.mode = "walking" if key == ord("w") else "waiting"
                    st.zone_clicks = []
            elif key == ord("u"):
                if st.zone_clicks:
                    st.zone_clicks.pop()
                elif st.mode in ZONE_NAMES:
                    st.mode = "corners"
                elif st.corners:
                    st.corners.pop()
                saved = False
            elif key == ord("r"):
                st.__init__()
                saved = False
            elif key == ord("s"):
                if calib is None:
                    print("Place all four corners (in order) before saving.")
                    continue
                calib.walking_zone = st.zones["walking"]
                calib.waiting_zone = st.zones["waiting"]
                for z, v in st.zones.items():
                    if v is None:
                        print(f"Note: no {ZONE_NAMES[z]} drawn - it will cover the whole view")
                calib.save(args.out)
                snapshot = Path(args.out).with_suffix(".png")  # not "preview": that is the window
                cv2.imwrite(str(snapshot), view)
                saved = True
                print(f"Saved calibration to {args.out}")
                print(f"Saved preview image to {snapshot}")
                print(f"Frame size {w}x{h}, rectangle {args.width} m x {args.length} m")
    finally:
        if cap is not None:
            cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
