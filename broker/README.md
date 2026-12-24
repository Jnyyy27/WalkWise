# MQTT broker (development)

During development the MQTT broker runs on the laptop. The WalkWise controller
(`edge/run_tracking.py`) and the signal device (Maker Feather S3) both connect to it.
In stage 8 this will be replaced by the broker on GCP. Only the broker address changes.

## 1. Install Mosquitto (Windows)
1. Download the Windows installer from https://mosquitto.org/download/ and install it.
2. The installer also adds a Windows service that only listens on `localhost`. Stop it so
   it doesn't block port 1883. In an **administrator** terminal, run `net stop mosquitto`.

## 2. Run the broker
From the `walkwise` folder:
```
"C:\Program Files\mosquitto\mosquitto.exe" -c broker\mosquitto.conf -v
```
`-v` prints every connection. You should see the laptop and the ESP32 connect.
When Windows Firewall asks, **allow access**. If you're on a phone hotspot, Windows may
call it a *Public* network. Either set the network to *Private* or allow Mosquitto on
public networks too.

## 3. Find the laptop's IP address (for the ESP32)
```
ipconfig
```
Use the "IPv4 Address" of the Wi-Fi adapter, e.g. `192.168.43.50`. Put it in
`firmware/walkwise_signal/secrets.h` as `MQTT_HOST`.

## 4. Watch the messages (optional, useful for debugging)
```
"C:\Program Files\mosquitto\mosquitto_sub.exe" -h localhost -t "walkwise/#" -v
```

## Topics

| Topic | Direction | Content |
|---|---|---|
| `walkwise/crossing1/signal` | laptop → device | signal command every 1 s and on every change (not retained) |
| `walkwise/crossing1/controller/status` | laptop → all | `{"online": true/false}`, retained, with a last will |
| `walkwise/crossing1/device/status` | device → laptop | `{"online", "signal", "link", "rssi", ...}`, retained, with a last will |
| `walkwise/crossing1/event` | laptop → cloud | one summary per crossing, sent when the flashing green starts and the group is final (QoS 1, not retained) |

Example `signal` message:
```json
{"seq": 42, "state": "DONT_WALK", "signal": "RED", "vehicle": "AMBER", "remaining_s": null,
 "countdown_s": null, "clearance_s": 6.71, "request_pending": true, "walk_in_s": 3.0,
 "mode": "camera"}
```
- `signal` (pedestrian light): `RED`, `GREEN` or `GREEN_FLASHING`. `state`: `DONT_WALK`, `WALK` or `CLEARANCE`.
- `vehicle` (modelled; no vehicle lights in the hardware): `GREEN` (at least 30 s between
  crossings), `AMBER` (3 s), then `RED` (1 s all-red, then for the whole pedestrian crossing).
- `walk_in_s`: when a crossing is requested, the seconds until WALK; otherwise `null`.

Example `event` message:
```json
{"ts": 1767000000.0, "mode": "camera", "crossing": 1, "request_source": "auto", "wait_s": 31.0,
 "pedestrian_count": 2, "unmeasured_count": 0, "speeds_mps": [1.2, 0.7],
 "slowest_speed_mps": 0.7, "slowest_id": 2, "slowest_measured": true, "walk_s": 4.0,
 "clearance_s": 6.71, "total_s": 10.71, "baseline_total_s": 8.33, "capped": false,
 "predicted_arrivals": 0, "late_arrivals": 1, "extended_s": 2.38, "planned_total_s": 8.33}
```
- `wait_s`: how long the pedestrians waited from the request to WALK.
- `baseline_total_s`: what a normal fixed-time crossing would give (for the comparison chart).
- `speeds_mps`: each pedestrian's walking speed (`null` = not measured, assumed 0.9 m/s).
- Late-arrival protection: `predicted_arrivals` = people still walking towards the kerb who
  were counted when WALK started; `late_arrivals` = people who stepped into the waiting zone
  during the steady green; `extended_s` = how much they lengthened the crossing beyond the
  `planned_total_s` decided when WALK started.
