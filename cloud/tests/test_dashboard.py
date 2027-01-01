import unittest
from datetime import date

from app.api import get_live
from app.database import Database
from app.ingest import MessageHandler
from app.insights import get_insights, get_records, midnight
from app.live_state import LiveState

from .samples import DEVICE, SIGNAL, TOPIC, crossing, encode

DAY = date(2026, 12, 25)
START = midnight(DAY)


class InsightsTest(unittest.TestCase):
    def setUp(self):
        self.db, self.live = Database(":memory:"), LiveState()
        self.addCleanup(self.db.close)

    def event(self, ts, speeds=None, **changes):
        event = crossing(ts=ts, **changes)
        if speeds:
            event.update(speeds_mps=speeds, pedestrian_count=len(speeds),
                         slowest_speed_mps=min(s for s in speeds if s))
        MessageHandler(self.db, self.live, clock=lambda: ts).handle(TOPIC + "event",
                                                                    encode(event))

    def insights(self, start=DAY, end=DAY):
        return get_insights(self.db, "crossing1", start, end)

    def records(self):
        return get_records(self.db, "crossing1", DAY, DAY)

    def test_dates_are_malaysian_and_both_included(self):
        for ts in (START - 1, START, START + 86_399, START + 86_400):
            self.event(ts)
        self.assertEqual(self.insights()["summary"]["crossings"], 2)
        days = self.insights(date(2026, 12, 24), date(2026, 12, 26))
        self.assertEqual([b["crossings"] for b in days["over_time"]], [1, 2, 1])
        self.assertEqual((self.insights()["bucket"], days["bucket"]), ("hour", "day"))

    def test_speeds_of_everyone(self):
        self.event(START + 9 * 3600, speeds=[0.8, None, 1.2])
        self.event(START + 9.5 * 3600, speeds=[1.0], total_s=8.0, baseline_total_s=8.0)
        result = self.insights()
        s = result["summary"]
        self.assertEqual((s["people"], s["speeds"], s["avg_speed_mps"], s["slow_walkers"]),
                         (4, 3, 1.0, 2))
        self.assertEqual(result["speeds"], [0, 0, 0, 0, 1, 1, 1, 0, 0, 0])
        self.assertEqual((s["fixed_too_short"], s["measured"]), (1, 2))
        self.assertEqual(s["peak_hour"], {"hour": 9, "people": 4})

    def test_people_by_weekday_and_hour(self):
        friday, monday = START + 9 * 3600, START + (3 * 24 + 17) * 3600
        for ts in (friday, friday + 60, monday):
            self.event(ts)
        weekdays = self.insights(DAY, date(2026, 12, 28))["weekdays"]
        self.assertEqual((weekdays[4][9], weekdays[0][17], weekdays[5][9]), (4, 2, 0))
        self.assertIsNone(weekdays[1])              # there is no Tuesday in these dates

    def test_camera_offline_is_not_measured_and_tests_are_left_out(self):
        self.event(START + 1, total_s=16.0, baseline_total_s=8.0)
        self.event(START + 2, mode="fallback", pedestrian_count=0, total_s=99.0)
        self.event(START + 3, mode="simulator")
        self.event(START + 4, mode="video")
        s = self.insights()["summary"]
        self.assertEqual((s["crossings"], s["camera_offline"], s["measured"]), (2, 1, 1))
        self.assertEqual(s["avg_extra_s"], 8.0)
        self.assertEqual([r["mode"] for r in self.records()], ["fallback", "camera"])

    def test_empty(self):
        s = self.insights()["summary"]
        self.assertEqual((s["crossings"], s["peak_hour"], s["avg_speed_mps"]), (0, None, None))
        self.assertEqual(self.records(), [])

    def test_times_of_a_record(self):
        self.event(START + 100, wait_s=6.0)
        record = self.records()[0]
        self.assertEqual((record["request_at"], record["walk_at"]), (START + 90, START + 96))


class LiveTest(unittest.TestCase):
    def setUp(self):
        self.now = START + 3600
        self.db, self.live = Database(":memory:"), LiveState()
        self.addCleanup(self.db.close)

    def send(self, topic, payload, retained=False):
        MessageHandler(self.db, self.live, clock=lambda: self.now).handle(
            TOPIC + topic, payload, retained)

    def state(self, live=None):
        return get_live(self.db, live or self.live, self.now)

    def test_nothing_is_shown_without_messages(self):
        state = self.state()
        self.assertEqual(set(state["status"].values()), {"no_data"})
        self.assertEqual(set(state["last_seen"].values()), {None})
        self.assertEqual(state["today"], {"people": 0, "crossings": 0, "last": None})
        self.assertEqual((state["signal"], state["device"], state["last_event_id"]), (None,) * 3)

    def test_online_and_today(self):
        self.send("signal", encode(SIGNAL))
        self.send("event", encode(crossing(ts=self.now)))
        state = self.state()
        self.assertEqual(state["status"],
                         {"controller": "online", "camera": "online", "device": "no_data"})
        self.assertEqual(state["last_seen"],
                         {"controller": self.now, "camera": self.now, "device": None})
        self.assertEqual((state["today"]["crossings"], state["today"]["people"]), (1, 2))

    def test_offline_and_last_seen(self):
        self.send("device/status", encode(DEVICE))
        self.send("signal", encode(SIGNAL))
        self.send("signal", encode(SIGNAL, mode="fallback"))
        self.assertEqual(self.state()["status"],
                         {"controller": "online", "camera": "offline", "device": "online"})
        # silence: everything times out, and a restart does not lose the times
        heard, self.now = self.now, self.now + 60
        for live in (self.live, LiveState()):
            state = self.state(live)
            self.assertEqual(set(state["status"].values()), {"offline"})
            self.assertEqual(set(state["last_seen"].values()), {heard})

    def test_offline_message_alone_means_offline(self):
        self.send("device/status", encode({"online": False}), retained=True)
        state = self.state()
        self.assertEqual((state["status"]["device"], state["last_seen"]["device"]),
                         ("offline", None))
