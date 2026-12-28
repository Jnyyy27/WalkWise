"""WalkWise: live pedestrian tracking, walking speed and adaptive crossing signal.

With a floor calibration (run calibrate.py first) speeds are in m/s and the adaptive
crossing controller runs: it sets the green time from the slowest waiting pedestrian.
Without calibration only tracking runs, with speeds in pixels/s.

Usage:
    python run_tracking.py                      # default webcam
    python run_tracking.py --source 1           # another webcam
    python run_tracking.py --source 192.168.1.20                  # phone (IP Webcam app)
    python run_tracking.py --source http://192.168.1.20:8080/video  # same, full URL
    python run_tracking.py --source walk.mp4    # test on a recorded video
    python run_tracking.py --save out.mp4       # also record the annotated output
    python run_tracking.py --no-show            # headless (e.g. Pi over SSH)
    python run_tracking.py --display 1600x900   # bigger preview window (display only)
    python run_tracking.py --no-calib           # ignore calibration, use pixels/s
    python run_tracking.py --mqtt-host 192.168.43.50   # MQTT broker for the signal device
    python run_tracking.py --no-mqtt            # run without the signal hardware

The signal state is published over MQTT to the Maker Feather S3 (firmware/), which drives
the LEDs, TM1637 countdown and buzzer. If the live camera stops sending frames, the
crossing falls back to a fixed-time cycle until the camera returns.

Keys in the video window:
    c   request a crossing (manual test trigger)
    q   quit
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np

import config
from calibration import Calibration
from camera import VideoSource
from crossing_timing import DONT_WALK, CrossingController, pedestrians_from_tracks
from display import PreviewWindow, parse_size
from overlay import (draw_floor, draw_hud, draw_tracks, draw_trails, draw_zones,
                     side_panel)
from pedestrian_tracker import PedestrianTracker
from signal_link import SignalLink


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="WalkWise pedestrian tracking")
    p.add_argument("--source", default=str(config.CAMERA_SOURCE),
                   help="webcam index (0, 1, ...), phone IP / stream URL, or video file")
    p.add_argument("--model", default=config.MODEL_PATH)
    p.add_argument("--imgsz", type=int, default=config.IMG_SIZE)
    p.add_argument("--conf", type=float, default=config.CONF_THRESHOLD)
    p.add_argument("--save", default=None, help="write annotated video to this path")
    p.add_argument("--no-show", action="store_true", help="do not open a display window")
    p.add_argument("--display", type=parse_size, default=config.DISPLAY_SIZE,
                   metavar="WxH", help="initial preview window size, e.g. 1280x720 "
                   "(display only; detection uses the original frame)")
    p.add_argument("--calib", default=config.CALIBRATION_FILE,
                   help="floor calibration file from calibrate.py")
    p.add_argument("--no-calib", action="store_true", help="ignore calibration (pixels/s)")
    p.add_argument("--mqtt-host", default=config.MQTT_HOST, help="MQTT broker address")
    p.add_argument("--no-mqtt", action="store_true", help="do not connect to the signal device")
    return p.parse_args()


def load_calibration(args: argparse.Namespace, w: int, h: int) -> Calibration | None:
    """Load the floor calibration if present, adapting it to this frame size."""
    if args.no_calib:
        print("Calibration disabled: speeds in px/s")
        return None
    if not Path(args.calib).exists():
        print(f"No calibration at {args.calib}: speeds in px/s "
              "(run calibrate.py to get m/s)")
        return None
    calib = Calibration.load(args.calib)
    if calib.image_size != (w, h):
        print(f"Note: calibrated at {calib.image_size[0]}x{calib.image_size[1]}, "
              f"camera gives {w}x{h}; rescaling (valid only if the camera has not moved)")
        calib = calib.adapted_to(w, h)
    print(f"Calibration loaded ({calib.rect_size_m[0]} m x {calib.rect_size_m[1]} m): "
          "speeds in m/s")
    return calib


def open_writer(path: str, frame, src: VideoSource, fps: float, frames: int):
    """Video writer matching the displayed frame (including the side panel).

    For live sources the file's frame rate must match how fast frames are actually
    processed, otherwise the recording plays too fast; so wait ~20 frames to measure it.
    """
    if src.is_live and frames < 20:
        return None
    fps_out = round(fps, 1) if src.is_live else src.fps
    h, w = frame.shape[:2]
    print(f"Recording to {path} at {fps_out} fps")
    return cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps_out, (w, h))


def open_link(args: argparse.Namespace) -> SignalLink | None:
    if args.no_mqtt or not config.MQTT_ENABLED:
        print("MQTT disabled: signal hardware will not be updated")
        return None
    try:
        link = SignalLink(host=args.mqtt_host)
    except RuntimeError as e:
        print(f"MQTT disabled: {e}")
        return None
    print(f"MQTT: connecting to {args.mqtt_host}:{config.MQTT_PORT} "
          f"(topics {config.TOPIC_PREFIX}/...)")
    return link


MAX_FINISH_S = 120.0  # safety limit when finishing a crossing after a video file ends


def crossing_busy(controller) -> bool:
    """True while a crossing is requested or in progress."""
    return controller is not None and (controller.request_pending
                                       or controller.state != DONT_WALK)


def offline_frame(w: int, h: int, fallback: bool) -> np.ndarray:
    frame = np.full((h, w, 3), 25, np.uint8)
    lines = ["CAMERA OFFLINE"] + (["Fixed-time fallback mode:",
                                   f"crossing after every {config.FALLBACK_DONT_WALK_S:.0f} s"
                                   " of red"]
                                  if fallback else ["Waiting for frames..."])
    for i, text in enumerate(lines):
        cv2.putText(frame, text, (30, h // 2 - 30 + 34 * i), cv2.FONT_HERSHEY_SIMPLEX,
                    0.9 if i == 0 else 0.7, (0, 0, 255) if i == 0 else (220, 220, 220), 2,
                    cv2.LINE_AA)
    return frame


def main() -> None:
    args = parse_args()
    try:
        src = VideoSource(args.source)
    except RuntimeError as e:
        raise SystemExit(str(e))
    w, h = src.width, src.height
    print(f"Video source: {src.source} ({w}x{h}, {'live' if src.is_live else 'file'})")

    calib = load_calibration(args, w, h)
    # Zones come from calibrate.py; a value in config.py overrides the saved one.
    walking_zone = config.WALKING_ZONE_M or (calib.walking_zone if calib else None)
    waiting_zone = config.WAITING_ZONE_M or (calib.waiting_zone if calib else None)
    if calib:
        print(f"Walking zone: {walking_zone or 'whole view'} | "
              f"waiting zone: {waiting_zone or 'whole view'}")
        if waiting_zone is None:
            print("  Tip: draw a waiting zone in calibrate.py (k), otherwise anyone standing"
                  " still anywhere in view requests a crossing")
    tracker = PedestrianTracker(model_path=args.model, img_size=args.imgsz, conf=args.conf,
                                to_world=calib.to_world if calib else None,
                                walking_zone=walking_zone)

    # Adaptive timing needs real-world speeds, so it only runs when calibrated.
    controller = CrossingController() if calib else None
    if controller is None:
        print("Adaptive crossing timing disabled (needs calibration)")

    link = open_link(args) if controller else None

    # Resizable preview: frames are scaled to fit (aspect ratio kept) for display only.
    preview = None if args.no_show else PreviewWindow("WalkWise - Pedestrian Tracking",
                                                      args.display)
    writer = None  # created on the first frame to save (see below)
    fps = 0.0
    frames = 0
    prev = time.perf_counter()
    button = False          # set by the "c" key, consumed on the next frame
    waiting = []            # last known waiting group
    tracks = []
    lost_since = None       # when the live camera stopped sending frames
    fallback = False        # fixed-time mode while the camera is down
    # Video files: if the clip ends during a crossing, finish it on the last frame
    # (see below). Test clips are often shorter than amber + WALK + flashing green.
    finishing = False
    last_view = None        # last annotated video frame (without the side panel)
    last_now = 0.0
    step = 1.0 / (src.fps or 30.0)
    try:
        while True:
            # "now" is the capture time (live) or the video's own clock (file), so
            # speeds and signal timings stay correct even if processing is slow.
            ok, frame, now = src.read(timeout_s=0.5 if src.is_live else 10.0)
            if ok:
                if fallback:
                    print(f"[{time.strftime('%H:%M:%S')}] Camera restored: adaptive mode")
                lost_since, fallback = None, False
                tracks = tracker.update(frame, timestamp=now)
                frames += 1
                last_now = now
            elif not src.is_live:
                # End of the video file. Stop, unless a crossing is under way: then keep
                # the signal running on the last frame (people frozen where they were)
                # until it is back to DON'T WALK, so the full cycle can be seen.
                # (one crossing only: the frozen people must not request another)
                if (last_view is None or not crossing_busy(controller)
                        or (finishing and (controller.cycles > finish_cycles
                                           or last_now - finish_start > MAX_FINISH_S))):
                    break
                if not finishing:
                    finishing, finish_start, finish_cycles = True, last_now, controller.cycles
                    print(f"[{time.strftime('%H:%M:%S')}] Video ended during a crossing: "
                          "finishing it on the last frame")
                last_now += step
                now = last_now
                frame = last_view.copy()
                if preview:
                    time.sleep(step)  # real time on screen; as fast as possible otherwise
            else:
                now = time.time()
                lost_since = lost_since or now
                if not fallback and now - lost_since >= config.CAMERA_FAIL_S:
                    fallback = True
                    tracks, waiting = [], []
                    print(f"[{time.strftime('%H:%M:%S')}] Camera lost: fixed-time fallback "
                          f"(crossing after every {config.FALLBACK_DONT_WALK_S:.0f} s of red)")
                frame = offline_frame(w, h, fallback)

            slowest_id = None
            if controller:
                if fallback:
                    # no camera: request a crossing after every FALLBACK_DONT_WALK_S of red
                    due = (controller.state == DONT_WALK and
                           controller.dont_walk_elapsed_s(now) >= config.FALLBACK_DONT_WALK_S)
                    events = controller.update(now, [], button=due or button,
                                               source="fixed-time" if due else "button")
                else:
                    if ok:
                        waiting = pedestrians_from_tracks(tracks, now, waiting_zone,
                                                          walking_zone)
                    events = controller.update(now, waiting, button=button)
                for event in events:
                    print(f"[{time.strftime('%H:%M:%S')}] {event}")
                if controller.state != DONT_WALK and controller.decision:
                    slowest_id = controller.decision.slowest_id
                crossing = controller.pop_new_crossing()
                if link:
                    # a recorded video is a test: the cloud must not count it as real people
                    mode = "fallback" if fallback else "camera" if src.is_live else "video"
                    link.publish_signal(controller, now, mode)
                    if crossing:
                        link.publish_crossing(crossing, mode)
            button = False

            if ok:
                tick = time.perf_counter()
                instant = 1.0 / max(tick - prev, 1e-6)
                fps = instant if fps == 0 else 0.9 * fps + 0.1 * instant  # smoothed
                prev = tick
                if calib:
                    draw_floor(frame, calib, config.GRID_STEP_M)
                    draw_zones(frame, calib, walking_zone, waiting_zone)
                draw_trails(frame, tracker)
                draw_tracks(frame, tracks, tracker.speed_unit, slowest_id)
                draw_hud(frame, len(tracks), tracker.total_unique, fps)
                last_view = frame.copy()
            if controller:
                notes = [link.device_summary()] if link else ["Signal device: MQTT off"]
                if fallback:
                    notes.append("MODE: FIXED-TIME (camera offline)")
                if finishing:
                    notes.append("VIDEO ENDED: finishing crossing")
                frame = np.hstack([frame, side_panel(frame.shape[0], controller, tracks, now,
                                                     walking_zone, waiting_zone, notes)])

            if args.save and (ok or finishing):
                writer = writer or open_writer(args.save, frame, src, fps, frames)
                if writer:
                    writer.write(frame)
            if preview:
                preview.show(frame)
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    break
                if key == ord("c"):
                    button = True
            elif ok and frames % 30 == 0:
                summary = ", ".join(
                    f"ID{t.track_id}={t.speed:.2f}" if t.speed is not None else f"ID{t.track_id}=?"
                    for t in tracks
                )
                print(f"[frame {frames}] {len(tracks)} pedestrians ({tracker.speed_unit}): {summary}")
    except KeyboardInterrupt:
        pass
    finally:
        src.release()
        if link:
            link.close()
        if writer:
            writer.release()
        cv2.destroyAllWindows()

    print(f"Done. Frames: {frames}, unique pedestrians seen: {tracker.total_unique}, "
          f"avg FPS: {fps:.1f}")
    if controller:
        print(f"Crossings completed: {controller.cycles}")


if __name__ == "__main__":
    main()
