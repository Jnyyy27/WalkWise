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
