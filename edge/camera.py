"""Video input for WalkWise: USB webcam, phone IP camera (IP Webcam app) or video file.

Source strings:
    "0", "1", ...                       USB / built-in webcam index
    "http://192.168.1.20:8080/video"    network stream (IP Webcam app, RTSP, ...)
    "192.168.1.20" or "192.168.1.20:8080"
                                        shorthand for the IP Webcam app's video URL
    "walk.mp4"                          recorded video file

Live sources (webcam / network) are read in a background thread that keeps only the
newest frame. Without this, OpenCV queues frames whenever YOLO is slower than the
camera, and the picture drifts further and further behind real time. Each live frame is
timestamped when it is captured, so walking speeds stay accurate. Network streams are
reconnected automatically if the Wi-Fi drops.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Optional

import cv2
import numpy as np

STREAM_PREFIXES = ("http://", "https://", "rtsp://", "rtmp://")
IP_WEBCAM_PORT = 8080           # IP Webcam app default
IP_WEBCAM_PATH = "/video"       # MJPEG stream path in the IP Webcam app
_BARE_IP = re.compile(r"^\d{1,3}(\.\d{1,3}){3}(:\d+)?$")


def resolve_source(source: str) -> int | str:
    """Turn a --source string into what cv2.VideoCapture expects."""
    source = str(source).strip()
    if source.isdigit():
        return int(source)
    if _BARE_IP.match(source):
        host = source if ":" in source else f"{source}:{IP_WEBCAM_PORT}"
        return f"http://{host}{IP_WEBCAM_PATH}"
    return source


class VideoSource:
    """Uniform frame reader: ``ok, frame, timestamp = src.read()``."""

    def __init__(self, source: str, open_timeout_s: float = 10.0) -> None:
        self.source = resolve_source(source)
        self.is_stream = isinstance(self.source, str) and self.source.startswith(STREAM_PREFIXES)
        self.is_live = self.is_stream or isinstance(self.source, int)

        self._cap = cv2.VideoCapture(self.source)
        if not self._cap.isOpened():
            hint = (" - check the phone and this computer are on the same Wi-Fi/hotspot "
                    "and the IP Webcam server is started" if self.is_stream else "")
            raise RuntimeError(f"Could not open video source: {self.source}{hint}")

        self._lock = threading.Condition()
        self._frame: Optional[np.ndarray] = None
        self._ts = 0.0
        self._seq = 0           # increases with every captured frame
        self._last_read = 0     # seq of the frame last returned by read()
        self._stopped = False
        self._thread: Optional[threading.Thread] = None

        if self.is_live:
            self._thread = threading.Thread(target=self._reader, daemon=True)
            self._thread.start()
            with self._lock:  # wait for the first frame so the size is known
                self._lock.wait_for(lambda: self._seq > 0 or self._stopped, open_timeout_s)
            if self._seq == 0:
                self.release()
                raise RuntimeError(f"No frames received from {self.source}")
            self.height, self.width = self._frame.shape[:2]
        else:
            self.width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            self.height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    @property
    def fps(self) -> float:
        return self._cap.get(cv2.CAP_PROP_FPS) or 15.0

    def read(self, timeout_s: float = 10.0) -> tuple[bool, Optional[np.ndarray], float]:
        """Next frame and its capture time in seconds.

        Live: waits for a frame newer than the last one returned (dropping any in
        between). Video file: the next frame, timestamped with the video's own clock.
        """
        if not self.is_live:
            ok, frame = self._cap.read()
            return ok, frame, self._cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0

        with self._lock:
            got = self._lock.wait_for(lambda: self._seq > self._last_read or self._stopped,
                                      timeout_s)
            if not got or self._stopped:
                return False, None, 0.0
            self._last_read = self._seq
            return True, self._frame, self._ts

    def rewind(self) -> bool:
        """Restart a video file from the beginning (no-op for live sources)."""
        if self.is_live:
            return False
        return self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    def release(self) -> None:
        with self._lock:
            self._stopped = True
            self._lock.notify_all()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._cap.release()

    # --- background reader for live sources ------------------------------------------

    def _reader(self) -> None:
        failures = 0
        while not self._stopped:
            ok, frame = self._cap.read()
            ts = time.time()
            if ok:
                failures = 0
                with self._lock:
                    self._frame, self._ts = frame, ts
                    self._seq += 1
                    self._lock.notify_all()
                continue

            failures += 1
            if not self.is_stream and failures > 50:
                print("Camera stopped sending frames")
                break
            if self.is_stream:
                print(f"Stream lost, reconnecting to {self.source} ...")
                self._cap.release()
                time.sleep(1.0)
                if self._stopped:
                    break
                self._cap = cv2.VideoCapture(self.source)
            else:
                time.sleep(0.02)
        with self._lock:
            self._stopped = True
            self._lock.notify_all()
