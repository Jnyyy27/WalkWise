"""MQTT link between the WalkWise controller (laptop) and the signal hardware (ESP32).

Topics (prefix walkwise/<crossing id>, see config.TOPIC_PREFIX):

    <prefix>/signal             laptop -> device   signal command, every SIGNAL_HEARTBEAT_S
                                                   and immediately on every change
    <prefix>/controller/status  laptop -> all      {"online": true/false}, retained; the broker
                                                   publishes "false" itself if the laptop dies
    <prefix>/device/status      device -> laptop   {"online": ..., "signal": ..., ...}, retained,
                                                   with a last-will of {"online": false}
    <prefix>/event              laptop -> cloud    one summary per crossing, sent when WALK
                                                   starts (group, speeds, times), for the
                                                   dashboard history

The signal message is deliberately *not* retained: a device that reconnects must never
act on an old "GREEN". The device treats a missing heartbeat as a lost link and goes to
its fail-safe (finish the current crossing on its own timer, then DON'T WALK).
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Optional

import config

try:
    import paho.mqtt.client as mqtt
except ImportError:  # optional: the rest of WalkWise works without MQTT
    mqtt = None


class SignalLink:
    def __init__(self, host: str = config.MQTT_HOST, port: int = config.MQTT_PORT,
                 prefix: str = config.TOPIC_PREFIX,
                 username: Optional[str] = config.MQTT_USERNAME,
                 password: Optional[str] = config.MQTT_PASSWORD,
                 heartbeat_s: float = config.SIGNAL_HEARTBEAT_S) -> None:
        if mqtt is None:
            raise RuntimeError("paho-mqtt is not installed (pip install paho-mqtt)")
        self.host, self.port = host, port
        self.heartbeat_s = heartbeat_s
        self.topic_signal = f"{prefix}/signal"
        self.topic_controller = f"{prefix}/controller/status"
        self.topic_device = f"{prefix}/device/status"
        self.topic_event = f"{prefix}/event"

        self.connected = False
        self._closing = False
        self.device: Optional[dict] = None    # last device status message
        self._last_key = None
        self._last_sent = 0.0
        self._seq = 0

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"walkwise-edge-{uuid.uuid4().hex[:8]}")
        if username:
            self.client.username_pw_set(username, password)
        # If this program crashes or loses its connection, the broker tells everyone.
        self.client.will_set(self.topic_controller, json.dumps({"online": False}),
                             qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=5)
        self.client.connect_async(host, port, keepalive=10)
        self.client.loop_start()  # network runs in a background thread, reconnects itself

    # --- publishing ------------------------------------------------------------------

    def publish_signal(self, controller, now: float, mode: str = "camera") -> bool:
        """Send the signal state if it changed or the heartbeat is due. Returns True if sent."""
        st = controller.status(now)
        key = (st["state"], st["vehicle"], st["request_pending"], mode)
        wall = time.monotonic()
        if key == self._last_key and wall - self._last_sent < self.heartbeat_s:
            return False
        self._seq += 1
        d = st["decision"] or {}
        payload = {
            "seq": self._seq,
            "state": st["state"],                    # DONT_WALK / WALK / CLEARANCE
            "signal": st["signal"],                  # RED / GREEN / GREEN_FLASHING
            "vehicle": st["vehicle"],                # GREEN / AMBER / RED (modelled)
            "remaining_s": st["remaining_s"],        # left in the current phase
            "countdown_s": st["countdown_s"],        # left until DON'T WALK (display)
            "clearance_s": d.get("clearance_s"),
            "request_pending": st["request_pending"],
            "walk_in_s": st["walk_in_s"],            # request pending: time until WALK
            "mode": mode,                            # "camera", "fallback" or "video"
        }
        self.client.publish(self.topic_signal, json.dumps(payload), qos=0)
        self._last_key, self._last_sent = key, wall
        return True

    def publish_crossing(self, crossing: dict, mode: str = "camera") -> None:
        """One summary per crossing (from CrossingController.pop_new_crossing)."""
        payload = {"ts": round(time.time(), 3), "mode": mode, **crossing}
        # qos 1: the dashboard history should not lose crossings; not retained (history,
        # not state).
        self.client.publish(self.topic_event, json.dumps(payload), qos=1)

    @property
    def device_online(self) -> bool:
        return bool(self.device and self.device.get("online"))

    def device_summary(self) -> str:
        """Short text for the side panel."""
        if not self.connected:
            return f"MQTT: connecting to {self.host}..."
        if self.device is None:
            return "Signal device: not seen yet"
        if not self.device_online:
            return "Signal device: OFFLINE"
        link = self.device.get("link", "?")
        return f"Signal device: online ({self.device.get('signal', '?')}, link {link})"

    def close(self) -> None:
        self._closing = True
        try:
            info = self.client.publish(self.topic_controller,
                                       json.dumps({"online": False}), qos=1, retain=True)
            info.wait_for_publish(timeout=2)
        except Exception:
            pass
        self.client.disconnect()
        self.client.loop_stop()

    # --- callbacks (run in paho's network thread) ------------------------------------

    def _on_connect(self, client, _userdata, _flags, reason_code, _props) -> None:
        if reason_code.is_failure:
            print(f"MQTT: connection refused by {self.host}: {reason_code}")
            return
        self.connected = True
        print(f"MQTT: connected to {self.host}:{self.port}")
        client.publish(self.topic_controller, json.dumps({"online": True}), qos=1, retain=True)
        client.subscribe(self.topic_device, qos=1)
        self._last_key = None  # resend the signal straight away

    def _on_disconnect(self, _client, _userdata, _flags, reason_code, _props) -> None:
        if self.connected and not self._closing:
            print(f"MQTT: disconnected ({reason_code}), retrying...")
        self.connected = False

    def _on_message(self, _client, _userdata, msg) -> None:
        if msg.topic != self.topic_device:
            return
        try:
            status = json.loads(msg.payload.decode())
        except ValueError:
            return
        was_online = self.device_online
        self.device = status
        if self.device_online != was_online:
            print(f"Signal device {'ONLINE' if self.device_online else 'OFFLINE'}")
