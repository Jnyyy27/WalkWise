"""Central settings for the WalkWise edge device (laptop or Raspberry Pi).

Switching from laptop to Raspberry Pi should only require changing values here.
"""
import os
from pathlib import Path

# --- Camera ---------------------------------------------------------------
# One of:
#   0, 1, ...                          USB / built-in webcam index
#   "192.168.1.20"                     phone running the IP Webcam app (shorthand)
#   "http://192.168.1.20:8080/video"   any network stream URL
#   "walk.mp4"                         recorded video file for testing
# Can be overridden with --source on the command line.
CAMERA_SOURCE = 0

# --- YOLO detection ---------------------------------------------------------
# Pretrained COCO model; downloads automatically on first run.
# On the Raspberry Pi, export to NCNN for speed and use "yolo11n_ncnn_model".
MODEL_PATH = str(Path(__file__).resolve().parent / "yolo11n.pt")
IMG_SIZE = 416          # inference resolution: lower = faster, higher = more accurate
CONF_THRESHOLD = 0.4    # ignore detections below this confidence

# --- Tracking ---------------------------------------------------------------
TRACKER_CFG = "bytetrack.yaml"   # built-in Ultralytics ByteTrack config
STALE_AFTER_S = 2.0              # forget a track not seen for this many seconds

# --- Floor calibration (stage 4) -----------------------------------------------
# Created by calibrate.py. If the file exists, run_tracking.py reports speeds in m/s;
# otherwise in px/s. Re-calibrate whenever the camera is moved.
CALIBRATION_FILE = str(Path(__file__).resolve().parent / "calibration.json")
GRID_STEP_M = 0.5        # spacing of the floor grid drawn over the video

# --- Display -------------------------------------------------------------------------
# Initial size of the preview window (width, height). The frame is scaled to fit,
# keeping its aspect ratio (black bars fill the rest), and follows the window if you
# resize or maximise it. Only the displayed copy is scaled: detection, tracking, speeds
# and recordings all use the original camera frame. Override with --display WxH.
DISPLAY_SIZE = (1280, 720)

# --- Speed estimation -------------------------------------------------------
SPEED_WINDOW_S = 1.0     # estimate speed over the most recent N seconds of movement
MIN_SPEED_SPAN_S = 0.3   # need at least this much history before reporting a speed

# Each person's *walking* speed is remembered from when they were moving, because
# people stop at the kerb before crossing and their current speed then drops to ~0.
MOVING_SPEED_MPS = 0.2   # below this a person counts as standing still
MIN_WALK_SAMPLES = 10    # moving speed samples needed before a walking speed is trusted

# --- Adaptive crossing timing (stage 5) --------------------------------------------
# Signal cycle:  DON'T WALK (red) -> WALK (green) -> CLEARANCE (flashing green) -> DON'T WALK
#   WALK      = WALK_START_S (time to notice the signal and step off the kerb)
#   CLEARANCE = CROSSING_LENGTH_M / slowest walking speed + CLEARANCE_BUFFER_S
CROSSING_LENGTH_M = 5.0     # kerb-to-kerb distance of the (simulated) crossing
WALK_START_S = 4.0
CLEARANCE_BUFFER_S = 1.0    # extra safety margin
MIN_CLEARANCE_S = 3.0       # never shorter than this, even for a fast group
MAX_CLEARANCE_S = 30.0      # cap, so one misdetection cannot stop traffic forever
UNKNOWN_SPEED_MPS = 0.9     # assumed (conservatively slow) if a speed was not measured
BASELINE_SPEED_MPS = 1.2    # design speed of a conventional fixed-time crossing,
                            # used only to show how WalkWise compares
MIN_DONT_WALK_S = 5.0       # minimum DON'T WALK time between crossings (vehicles' turn)

# A crossing is requested automatically when someone has been standing in the waiting
# zone for REQUEST_DWELL_S (contactless: no push button). The "c" key also requests one,
# for testing.
AUTO_REQUEST = True
REQUEST_DWELL_S = 2.0

# --- Floor zones ----------------------------------------------------------------------
#   WALKING ZONE: the approach path. Walking speed is measured only here.
#   WAITING ZONE: the kerb. Everyone here forms the group the crossing time is set for,
#                 and standing here for REQUEST_DWELL_S requests a crossing.
# Normally drawn with the mouse in calibrate.py and saved in calibration.json.
# Setting a value here overrides the saved one: (x_min, y_min, x_max, y_max) in metres.
WALKING_ZONE_M = None
WAITING_ZONE_M = None

# --- MQTT link to the signal hardware (stage 7) -------------------------------------
# The laptop publishes the signal state; the Maker Feather S3 subscribes and drives the
# LEDs, TM1637 countdown and buzzer. For development, run Mosquitto on this laptop
# (see broker/README.md); later point MQTT_HOST at the GCP broker.
# Credentials are read from environment variables so they never end up on GitHub.
MQTT_ENABLED = True
MQTT_HOST = os.environ.get("WALKWISE_MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("WALKWISE_MQTT_PORT", "1883"))
MQTT_USERNAME = os.environ.get("WALKWISE_MQTT_USER") or None
MQTT_PASSWORD = os.environ.get("WALKWISE_MQTT_PASS") or None
CROSSING_ID = "crossing1"
TOPIC_PREFIX = f"walkwise/{CROSSING_ID}"
SIGNAL_HEARTBEAT_S = 1.0     # resend the signal state this often (device fail-safe relies on it)

# --- Camera failure fallback ------------------------------------------------------------
# With no push button, the camera is the only way to request a crossing. If it stops
# sending frames, switch to a normal fixed-time cycle so pedestrians are never stranded.
CAMERA_FAIL_S = 3.0          # no frames for this long = camera down
FALLBACK_DONT_WALK_S = 30.0  # fixed-time mode: a WALK phase after every 30 s of DON'T WALK
