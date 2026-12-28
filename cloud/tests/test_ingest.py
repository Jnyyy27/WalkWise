import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from app.config import Settings
from app.database import Database
from app.ingest import Ingest, MessageHandler
from app.live_state import LiveState
from app.messages import InvalidMessage

from .samples import DEVICE, EVENT, NOW, SIGNAL, TOPIC, encode

OFFLINE = b'{"online": false}'
ONLINE = b'{"online": true}'


class HandlerTest(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.db = Database(":memory:")
        self.addCleanup(self.db.close)
        self.restart()

    def restart(self):
        """A new program using the same database."""
        self.live = LiveState()
        self.handler = MessageHandler(self.db, self.live, clock=lambda: self.now)

    def send(self, topic, payload, retained=False):
        self.handler.handle(TOPIC + topic, payload, retained)

    def rows(self, table):
        return self.db.query(f"SELECT * FROM {table} ORDER BY id")

    def snapshot(self):
        return self.live.snapshot("crossing1", self.now)

    # --- crossing events ---

    def test_event_is_saved_with_all_fields(self):
        self.send("event", encode(EVENT))
        row = self.rows("crossing_events")[0]
        for name, value in EVENT.items():
            saved = json.loads(row[name]) if name == "speeds_mps" else row[name]
            self.assertEqual(saved, value, name)
        self.assertEqual((row["crossing_id"], row["received_at"]), ("crossing1", NOW))
        self.assertEqual(json.loads(row["raw_json"]), EVENT)

    def test_duplicate_event_is_saved_once(self):
        self.send("event", encode(EVENT))
        self.send("event", encode(EVENT))
        self.assertEqual(len(self.rows("crossing_events")), 1)

    def test_crossing_counter_restart_is_not_a_duplicate(self):
        self.send("event", encode(EVENT))
        self.send("event", encode(EVENT, ts=EVENT["ts"] + 60))  # "crossing" is 1 again
        self.assertEqual(len(self.rows("crossing_events")), 2)

    def test_bad_event_is_not_saved(self):
        with self.assertRaises(InvalidMessage):
            self.send("event", b"{broken")
        with self.assertRaises(InvalidMessage):
            self.send("event", encode(EVENT, pedestrian_count=0, speeds_mps=[]))
        self.assertEqual(self.rows("crossing_events"), [])
        rejected = self.rows("rejected_events")
        self.assertEqual([r["payload"][:7] for r in rejected], ["{broken", '{"ts": '])
        self.assertIn("nobody was counted", rejected[1]["reason"])

    # --- signal ---

    def test_only_signal_changes_are_saved(self):
        for second in range(5):
            self.now = NOW + second
            self.send("signal", encode(SIGNAL, seq=second))
        self.send("signal", encode(SIGNAL, state="WALK", signal="GREEN", vehicle="RED"))
        self.assertEqual([r["signal"] for r in self.rows("signal_changes")], ["RED", "GREEN"])

    def test_unchanged_signal_is_sampled_for_last_seen(self):
        for second in range(0, 151):
            self.now = NOW + second
            self.send("signal", encode(SIGNAL, mode="camera" if second < 90 else "fallback"))
        self.now += 15
        self.send("controller/status", OFFLINE)     # the last will is not a heartbeat
        self.send("device/status", OFFLINE)
        self.assertEqual(len(self.rows("signal_changes")), 2)
        self.assertEqual([self.db.last_seen("crossing1", part) for part in
                          ("controller", "camera", "device")], [NOW + 150, NOW + 60, None])

    def test_restart_does_not_repeat_the_last_rows(self):
        self.send("signal", encode(SIGNAL))
        self.send("device/status", encode(DEVICE))
        self.restart()
        self.send("signal", encode(SIGNAL))
        self.send("device/status", encode(DEVICE), retained=True)
        self.assertEqual(len(self.rows("signal_changes")), 1)
        self.assertEqual(len(self.rows("status_log")), 1)

    # --- status ---

    def test_device_status_is_sampled_once_a_minute(self):
        for second in range(0, 121, 5):
            self.now = NOW + second
            self.send("device/status", encode(DEVICE, uptime_s=second))
        self.assertEqual([r["uptime_s"] for r in self.rows("status_log")], [0, 60, 120])

    def test_last_will_is_saved(self):
        self.send("device/status", encode(DEVICE))
        self.send("device/status", OFFLINE)
        self.assertEqual([r["online"] for r in self.rows("status_log")], [1, 0])
        self.assertFalse(self.snapshot()["device_online"])

    def test_silent_device_becomes_offline(self):
        self.send("device/status", encode(DEVICE))
        self.assertTrue(self.snapshot()["device_online"])
        self.now += 16
        self.assertFalse(self.snapshot()["device_online"])

    def test_retained_status_does_not_prove_device_is_alive(self):
        self.send("device/status", encode(DEVICE), retained=True)
        self.assertFalse(self.snapshot()["device_online"])

    def test_controller_online_needs_signal_messages(self):
        self.send("controller/status", ONLINE, retained=True)
        self.assertFalse(self.snapshot()["controller_online"])
        self.send("signal", encode(SIGNAL))
        self.assertTrue(self.snapshot()["controller_online"])
        self.now += 6
        self.assertFalse(self.snapshot()["controller_online"])

    def test_controller_goodbye_and_late_last_will(self):
        self.send("signal", encode(SIGNAL))
        self.send("controller/status", OFFLINE)
        self.assertFalse(self.snapshot()["controller_online"])
        self.now += 1
        self.send("signal", encode(SIGNAL))  # still sending, so the "offline" was old news
        self.assertTrue(self.snapshot()["controller_online"])

    # --- cleanup ---

    def test_cleanup_keeps_crossing_events(self):
        self.send("event", encode(EVENT))
        self.send("signal", encode(SIGNAL))
        self.send("device/status", encode(DEVICE))
        self.assertEqual(self.db.delete_old(NOW + 31 * 86_400, days=30), 2)
        self.assertEqual(len(self.rows("crossing_events")), 1)


class StorageTest(unittest.TestCase):
    def test_data_survives_a_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "new" / "walkwise.db"
            for _ in range(2):  # the second start sends the same event again
                db = Database(path)
                MessageHandler(db, LiveState(), lambda: NOW).handle(TOPIC + "event",
                                                                    encode(EVENT))
                count = len(db.query("SELECT id FROM crossing_events"))
                db.close()
                self.assertEqual(count, 1)


class ConfirmTest(unittest.TestCase):
    """A QoS 1 message is confirmed to the broker only when it needs no second try."""

    def confirmed(self, error):
        ingest = Ingest(Settings(), Mock(handle=Mock(side_effect=error)))
        client = MagicMock()
        with self.assertLogs("walkwise.ingest") if error else self.assertNoLogs():
            ingest._on_message(client, None, SimpleNamespace(
                topic=TOPIC + "event", payload=b"{}", retain=False, qos=1, mid=7))
        return client.ack.called

    def test_confirmation(self):
        self.assertTrue(self.confirmed(None))
        self.assertTrue(self.confirmed(InvalidMessage("bad")))     # would fail again
        self.assertFalse(self.confirmed(sqlite3.OperationalError("disk full")))
        self.assertTrue(self.confirmed(RuntimeError("bug")))
