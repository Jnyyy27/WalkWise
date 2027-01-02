# WalkWise: Adaptive Pedestrian Crossing

WalkWise is an IoT pedestrian crossing that gives each group of pedestrians **the green time
they actually need**. A camera and edge AI measure how fast every waiting pedestrian walks,
and the controller sets the flashing green from the **slowest** person in the group. Slow
walkers (elderly people, people with disabilities, parents with children) get more time to
cross. Fast groups don't hold up traffic longer than needed.

Built for **CPC357 IoT Architecture and Smart Applications** (Universiti Sains Malaysia).
Supports **UN SDG 11: Sustainable Cities and Communities**, target 11.2 (safe, accessible
transport for all, with special attention to people in vulnerable situations).

> **Demo video:** [YouTube link — https://youtu.be/Gss2qWUJZko]

---

## How it works

```
 Camera (phone, IP Webcam)
        │ video
        ▼
 Laptop: edge AI (edge/) ─────────── MQTT ───────────┐
  YOLO11n person detection                           │
  ByteTrack tracking                                 ▼
  floor calibration → speed in m/s       Mosquitto broker (GCP VM)
  adaptive timing + state machine          │                    │
                                           ▼                    ▼
                          Maker Feather AIoT S3        Cloud app (cloud/)
                          (firmware/)                  FastAPI + SQLite
                          red/green LEDs, countdown,   React dashboard
                          buzzer
```

1. **Detect and track.** YOLO11n finds people in each frame and ByteTrack gives each one an ID.
2. **Measure.** A one-time floor calibration (homography) turns each person's foot position
   into metres, so their walking speed is measured in m/s inside the *walking zone*.
3. **Request.** Standing in the *waiting zone* for 2 s requests a crossing. There is no push
   button, so the request is contactless.
4. **Decide the time.**

   ```
   Pedestrian green = WALK (steady, 4 s) + CLEARANCE (flashing)
   CLEARANCE        = crossing length / slowest walking speed + 1 s   (limited to 3–30 s)
   ```

   A conventional fixed-time crossing assumes 1.2 m/s for everyone. For our 4 m crossing
   that gives 8.3 s.
5. **Late-arrival protection.** People who will reach the kerb within the steady green, or who
   step into the waiting zone during it, are added to the group, and the clearance is
   extended if they are slower.
6. **Signal.** The laptop publishes the signal state over MQTT every second. The Maker Feather
   drives the LEDs, a TM1637 countdown and a buzzer for visually impaired pedestrians.
7. **Record.** One summary per crossing is sent to the cloud, stored in SQLite and shown on
   the dashboard (live status, analytics and crossing records).

Vehicles are modelled too. They always get at least 30 s of green between crossings, followed
by 3 s amber and 1 s all-red before WALK.

### Safety and fail-safes
- **Signal device loses the controller for 3 s:** it never starts a new WALK. It finishes a
  crossing already in progress on its own timer, then shows DON'T WALK and `OFF`.
- **Camera stops for 3 s:** the controller switches to a normal fixed-time cycle, so nobody
  is left waiting.
- **Maximum clearance of 30 s:** one misdetection cannot stop traffic forever.
- **Privacy:** video is processed on the laptop and **never leaves it**. Only numbers (speeds
  and times) are sent to the cloud.

## Results from the live demo

4 m crossing, recorded with real pedestrians:

| Scenario | Slowest speed | WalkWise green | Fixed-time green |
|---|---|---|---|
| Normal walker | 0.91 m/s | 9.4 s | 8.3 s |
| Slow walker | 0.42 m/s | 14.6 s | 8.3 s |
| Late arrival (slower person joins during WALK) | 0.75 → 0.36 m/s | 10.3 → 16.0 s (+5.7 s) | 8.3 s |

A fixed-time crossing would have left the slow walker in the road when the light turned red.

## Repository structure

| Folder | What it is | Runs on | Details |
|---|---|---|---|
| [edge/](edge/) | Detection, tracking, speed, timing and state machine, MQTT publisher | Laptop | this file |
| [firmware/](firmware/) | Arduino sketch for the signal device | Maker Feather AIoT S3 | [firmware/README.md](firmware/README.md) |
| [broker/](broker/) | Local Mosquitto setup for development, MQTT topics and message formats | Laptop | [broker/README.md](broker/README.md) |
| [cloud/](cloud/) | MQTT ingest, SQLite storage, API and web dashboard | GCP VM | [cloud/README.md](cloud/README.md) |

Main edge files:

| File | Job |
|---|---|
| `run_tracking.py` | Main program: camera → detection → tracking → timing → MQTT |
| `calibrate.py` | Click the 4 floor corners and draw the walking and waiting zones |
| `calibration.py` | Homography: pixels ↔ metres |
| `camera.py` | Camera or video reader (always uses the latest frame) |
| `pedestrian_tracker.py` | YOLO11n + ByteTrack, speed per person |
| `crossing_timing.py` | Adaptive timing, signal state machine, vehicle phase, late arrivals |
| `signal_link.py` | MQTT publisher (signal, status, crossing events) |
| `overlay.py`, `display.py` | On-screen boxes, zones, side panel and window |
| `simulate_signal.py` | Runs the real controller without a camera, for testing the hardware and cloud |
| `config.py` | All settings in one place |

## Hardware

| Part | Use |
|---|---|
| Laptop | Edge AI (runs YOLO at about 10–12 fps on the CPU) |
| Android phone with the *IP Webcam* app | Camera looking down at the crossing |
| Cytron Maker Feather AIoT S3 (ESP32-S3) | Signal device. Its buzzer and RGB status LED are on the board |
| Red LED and green LED, 2 × 220 Ω resistors | Pedestrian signal |
| TM1637 4-digit display | Countdown |
| Breadboard, jumper wires, Maker Port cable | Wiring |
| Google Cloud Compute Engine VM | Mosquitto broker and cloud app |

Pins: red LED on A0 (GPIO10), green LED on A1 (GPIO9), TM1637 CLK on A2 (GPIO6) and DIO on
A3 (GPIO5). See [firmware/README.md](firmware/README.md) for the full wiring and the Arduino
setup.

## Getting started

### 1. Edge AI (laptop, Windows PowerShell)

Needs Python 3.11 or newer.

```powershell
git clone https://github.com/Jnyyy27/WalkWise.git
cd WalkWise
python -m venv walkwise-env
walkwise-env\Scripts\Activate.ps1
pip install -r requirements.txt
```

The YOLO11n model (`yolo11n.pt`) downloads automatically the first time.

### 2. Calibrate the floor (once per camera position)

Tape a rectangle of known size on the floor and point the camera at it. Then, in the `edge`
folder:

```powershell
cd edge
python calibrate.py --width 1 --length 4 --source <phone IP>
```

1. Click corners A, B, C, D in order.
2. Press `w` and click two corners to draw the walking zone.
3. Press `k` and click two corners to draw the waiting zone.
4. Press `s` to save `calibration.json`.

### 3. Run WalkWise

Set the MQTT broker and the `edge` account (the values come from the cloud team; never commit
them):

```powershell
$env:WALKWISE_MQTT_HOST = "<broker IP>"
$env:WALKWISE_MQTT_USER = "edge"
$env:WALKWISE_MQTT_PASS = "<password>"
python run_tracking.py --source <phone IP>
```

Other options:

```powershell
python run_tracking.py --source videos\walk.mp4   # a recorded video instead of the camera
python run_tracking.py --save out.mp4             # also record the annotated output
python run_tracking.py --no-mqtt                  # without the signal device
```

Keys in the video window: `c` requests a crossing manually, `q` quits.

To test the signal device or the dashboard without a camera:

```powershell
python simulate_signal.py --speeds 1.2,0.5 --vehicle-green 10
```

Press Enter to request a crossing.

### 4. Signal device

Install the ESP32 board package and the libraries, then copy `secrets.example.h` to
`secrets.h` and add the Wi-Fi and MQTT details. Upload `walkwise_signal.ino`. Full steps are
in [firmware/README.md](firmware/README.md).

### 5. Cloud and dashboard

Set-up on the GCP VM, the systemd service and opening the dashboard through an SSH tunnel are
all in [cloud/README.md](cloud/README.md).

## Tests

No camera, hardware or broker needed.

```powershell
cd edge
python tests/run_tests.py          # calibration, timing, state machine, late arrivals, end-to-end

cd ..\cloud
.venv\Scripts\python.exe -m unittest   # message checks, ingest, database, dashboard API
                                       # (set up cloud\.venv first, see cloud/README.md)
```

## MQTT topics

All under `walkwise/crossing1/`:

| Topic | From → to | Content |
|---|---|---|
| `signal` | laptop → device, cloud | Signal state every 1 s and on every change (QoS 0) |
| `event` | laptop → cloud | One summary per crossing (QoS 1) |
| `controller/status` | laptop → all | Online or offline (retained, with Last Will) |
| `device/status` | device → laptop, cloud | Online, signal, link, Wi-Fi signal (retained, with Last Will) |

The message formats are in [broker/README.md](broker/README.md).

## Security

- Passwords are **never** in this repository. They live in `firmware/walkwise_signal/secrets.h`,
  `cloud/.env` and environment variables, all ignored by Git.
- The broker does not allow anonymous access. There is one account per part (`edge`,
  `feather`, `dashboard`), and an ACL limits what each account can publish and read. The
  dashboard account is read-only, so the cloud can never change the signal.
- The dashboard is not public. It is only reachable through an SSH tunnel.
- **Known limitation:** MQTT does not use TLS yet, so traffic is not encrypted on the network.

## Limitations and future work

- Tested on a 4 m crossing marked on a classroom floor, not on a real road.
- The camera must be calibrated again whenever it is moved.
- Crowded groups can cause occlusion and track ID switches. A person whose speed was not
  measured is treated as walking at 0.9 m/s.
- Future work: MQTT over TLS, HTTPS and a login for the dashboard, running the edge AI on a
  Raspberry Pi, and real vehicle lights.

## Acknowledgements

- [Ultralytics YOLO11](https://github.com/ultralytics/ultralytics) and ByteTrack for detection
  and tracking (Ultralytics is licensed under AGPL-3.0).
- [Eclipse Mosquitto](https://mosquitto.org/), [FastAPI](https://fastapi.tiangolo.com/),
  [Recharts](https://recharts.org/).
- Arduino libraries: PubSubClient, ArduinoJson, TM1637 (Avishay Orpaz).
