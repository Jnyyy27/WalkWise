import unittest

from app.api import get_live
from app.database import Database
from app.history import get_history
from app.ingest import MessageHandler
from app.live_state import LiveState

from .samples import DEVICE, SIGNAL, TOPIC, crossing, encode

MIDNIGHT = 1_798_128_000.0                 # 25 Dec 2026, 00:00 in Malaysia
NOW = MIDNIGHT + 10.5 * 3600               # 10:30


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.db, self.live = Database(":memory:"), LiveState()
        self.addCleanup(self.db.close)
        self.handler = MessageHandler(self.db, self.live, clock=lambda: self.now)

    def send(self, topic, payload, retained=False):
        self.handler.handle(TOPIC + topic, payload, retained)

    def event(self, ts, **changes):
        now, self.now = self.now, ts           # received when it happened
        self.send("event", encode(crossing(ts=ts, **changes)))
        self.now = now

    def history(self, period="today", include_test=False):
        return get_history(self.db, "crossing1", period, include_test, NOW)

    def alerts(self):
        return {a["kind"]: a for a in get_live(self.db, self.live, self.now)["alerts"]}

    # --- history ---

    def test_day_starts_at_midnight_in_malaysia(self):
        self.event(MIDNIGHT - 1)
        self.event(MIDNIGHT)
        self.event(NOW)
        today, week = self.history(), self.history("7d")
        self.assertEqual(today["summary"]["crossings"], 2)
        self.assertEqual([i for i, c in enumerate(today["counts"]) if c["crossings"]], [0, 10])
        self.assertEqual([c["crossings"] for c in week["counts"]], [0, 0, 0, 0, 0, 1, 2])

    def test_test_data_is_hidden_by_default(self):
        self.event(NOW - 1)
        self.event(NOW, mode="simulator")
        self.assertEqual(self.history()["summary"]["crossings"], 1)
        self.assertEqual(self.history(include_test=True)["summary"]["crossings"], 2)

    def test_averages(self):
        self.event(NOW - 3, total_s=16.0, baseline_total_s=8.0, slowest_speed_mps=0.4)
        self.event(NOW - 2, total_s=10.0, baseline_total_s=8.0, slowest_speed_mps=0.3,
                   slowest_measured=False)    # an assumed speed is not a measurement
        self.event(NOW - 1, mode="fallback", pedestrian_count=0, total_s=9.0)
        s = self.history()["summary"]
        self.assertEqual((s["crossings"], s["avg_extra_s"], s["slowest_speed_mps"],
                          s["avg_pedestrians"]), (3, 5.0, 0.4, 2.0))

    def test_empty_history(self):
        h = self.history()
        self.assertEqual((h["events"], h["summary"]["avg_extra_s"], len(h["counts"])),
                         ([], None, 24))

    # --- alerts ---

    def test_nothing_ever_connected(self):
        self.assertEqual({k: a["since"] for k, a in self.alerts().items()},
                         {"controller_offline": None, "device_offline": None})

    def test_no_alerts_when_everything_works(self):
        self.send("signal", encode(SIGNAL))
        self.send("device/status", encode(DEVICE))
        self.assertEqual(self.alerts(), {})

    def test_offline_since_last_message(self):
        self.send("signal", encode(SIGNAL))
        self.send("device/status", encode(DEVICE))
        self.now += 60
        self.assertEqual({a["since"] for a in self.alerts().values()}, {NOW})

    def test_offline_time_survives_a_restart(self):
        self.send("device/status", b'{"online": false}')
        self.live = LiveState()
        self.now += 60
        self.assertEqual(self.alerts()["device_offline"]["since"], NOW)

    def test_camera_fallback(self):
        self.send("signal", encode(SIGNAL, mode="fallback"))
        self.assertIn("camera_fallback", self.alerts())
