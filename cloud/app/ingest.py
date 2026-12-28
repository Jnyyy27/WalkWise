"""Receives WalkWise MQTT messages, checks them and stores them.

This program only listens. It never publishes, so it cannot change the crossing signal.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from typing import Any, Callable

import paho.mqtt.client as mqtt

from . import messages
from .config import Settings
from .database import Database
from .live_state import LiveState

log = logging.getLogger("walkwise.ingest")

DEVICE_SAMPLE_S = 60.0   # save an unchanged device status this often (Wi-Fi history)
SIGNAL_SAMPLE_S = 60.0   # save that the laptop is alive this often ("last seen")


class MessageHandler:
    """Decides what to do with each message. Knows nothing about the MQTT connection."""

    def __init__(self, db: Database, live: LiveState,
                 clock: Callable[[], float] = time.time) -> None:
        self.db, self.live, self.clock = db, live, clock
        self._last_signal: dict[str, tuple] = {}
        self._signal_saved: dict[str, float] = {}
        self._last_status: dict[tuple[str, str], tuple[tuple, float]] = {}

    def handle(self, topic: str, payload: bytes, retained: bool = False) -> None:
        """Raises InvalidMessage for a bad message, sqlite3.Error if saving failed."""
        target = messages.parse_topic(topic)
        if target is None:
            log.debug("Ignored topic %s", topic)
            return
        crossing_id, kind = target
        now = self.clock()
        if kind == "event":
            try:
                event = messages.check_event(messages.parse_json(payload), now)
            except messages.InvalidMessage as e:   # keep it apart, with the reason
                self.db.add_rejected(crossing_id, now, str(e), payload)
                raise
            self._event(crossing_id, event, payload, now)
            return
        data = messages.parse_json(payload)
        if kind == "signal":
            self._signal(crossing_id, messages.check_signal(data), now)
        else:
            self._status(crossing_id, kind, messages.check_status(data), now, retained)

    def _event(self, crossing_id: str, event: dict[str, Any], payload: bytes,
               now: float) -> None:
        if self.db.add_event(crossing_id, now, event, payload.decode("utf-8")):
            log.info("Saved crossing at %s: %d pedestrian(s), slowest %.2f m/s, %.1f s "
                     "(fixed timing: %.1f s) [%s]", crossing_id, event["pedestrian_count"],
                     event["slowest_speed_mps"], event["total_s"],
                     event["baseline_total_s"], event["mode"])
        else:
            log.info("Duplicate crossing event ignored (ts %s)", event["ts"])

    def _signal(self, crossing_id: str, signal: dict[str, Any], now: float) -> None:
        self.live.set_signal(crossing_id, signal, now)

        def key_of(row: dict[str, Any]) -> tuple:
            return row["state"], row["vehicle"], row["mode"]

        if crossing_id not in self._last_signal:  # first message since this program started
            previous = self.db.last_signal(crossing_id)
            if previous:
                self._last_signal[crossing_id] = key_of(previous)
        if self._last_signal.get(crossing_id) != key_of(signal):
            self.db.add_signal_change(crossing_id, now, signal)
            self._last_signal[crossing_id] = key_of(signal)
            self._signal_saved[crossing_id] = now
        elif crossing_id not in self._signal_saved:
            self._signal_saved[crossing_id] = self.db.last_seen(crossing_id, "controller") or 0.0
        if now - self._signal_saved[crossing_id] >= SIGNAL_SAMPLE_S:
            self.db.add_status(crossing_id, now, "controller", {
                "online": True, "link": None, "mode": signal["mode"], "rssi": None,
                "uptime_s": None})
            self._signal_saved[crossing_id] = now

    def _status(self, crossing_id: str, source: str, status: dict[str, Any], now: float,
                retained: bool) -> None:
        if source == "controller":
            self.live.set_controller(crossing_id, status, now)
        else:
            self.live.set_device(crossing_id, status, now, retained)

        def key_of(row: dict[str, Any]) -> tuple:
            return bool(row["online"]), row["link"], row["mode"]

        slot = (crossing_id, source)
        if slot not in self._last_status:
            previous = self.db.last_status(crossing_id, source)
            if previous:
                self._last_status[slot] = key_of(previous), previous["received_at"]
        last_key, last_saved = self._last_status.get(slot, (None, 0.0))
        changed = last_key != key_of(status)
        sample_due = (source == "device" and status["online"] and not retained
                      and now - last_saved >= DEVICE_SAMPLE_S)
        if changed or sample_due:
            self.db.add_status(crossing_id, now, source, status)
            self._last_status[slot] = key_of(status), now
        if last_key is None or last_key[0] != status["online"]:
            log.info("%s %s is %s", crossing_id, source,
                     "ONLINE" if status["online"] else "OFFLINE")


class Ingest:
    """The MQTT connection. Reconnects by itself."""

    def __init__(self, settings: Settings, handler: MessageHandler) -> None:
        self.settings, self.handler = settings, handler
        # clean_session=False: the broker keeps QoS 1 messages (crossing events) for us
        # during a short restart. manual_ack: a message is confirmed only after it has been
        # saved, so the broker sends it again if saving failed.
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=settings.mqtt_client_id,
                                  clean_session=False, manual_ack=True)
        if settings.mqtt_user:
            self.client.username_pw_set(settings.mqtt_user, settings.mqtt_pass)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_subscribe = self._on_subscribe
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)

    def start(self) -> None:
        s = self.settings
        log.info("Connecting to MQTT broker %s:%d as %s", s.mqtt_host, s.mqtt_port,
                 s.mqtt_user or "(no user)")
        self.client.connect_async(s.mqtt_host, s.mqtt_port, keepalive=30)
        self.client.loop_start()  # runs in a background thread

    def stop(self) -> None:
        self.client.disconnect()
        self.client.loop_stop()

    # --- callbacks (run in the MQTT thread) ----------------------------------------------

    def _on_connect(self, client, _userdata, _flags, reason_code, _props) -> None:
        if reason_code.is_failure:
            log.error("Broker refused the connection: %s (check CLOUD_MQTT_USER and "
                      "CLOUD_MQTT_PASS)", reason_code)
            return
        log.info("Connected. Subscribing to %s", self.settings.mqtt_topic)
        client.subscribe(self.settings.mqtt_topic, qos=1)

    def _on_subscribe(self, _client, _userdata, _mid, reason_codes, _props) -> None:
        if any(code.is_failure for code in reason_codes):
            log.error("Broker refused the subscription to %s", self.settings.mqtt_topic)

    def _on_disconnect(self, _client, _userdata, _flags, reason_code, _props) -> None:
        if reason_code.is_failure:
            log.warning("Disconnected from the broker (%s). Retrying...", reason_code)

    def _on_message(self, client, _userdata, msg) -> None:
        # An error here must never stop the MQTT thread.
        try:
            self.handler.handle(msg.topic, msg.payload, msg.retain)
        except messages.InvalidMessage as e:
            log.warning("Skipped a bad message on %s: %s", msg.topic, e)
        except sqlite3.Error:
            log.exception("Could not save a message from %s", msg.topic)
            return  # not confirmed: the broker sends QoS 1 messages again on reconnect
        except Exception:
            log.exception("Unexpected error for a message on %s", msg.topic)
        if msg.qos > 0:
            client.ack(msg.mid, msg.qos)
