import unittest
from datetime import date, datetime

from app.api import get_live
from app.database import Database
from app.history import MALAYSIA, get_history, period_dates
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

    def history(self, period="day", day=date(2026, 12, 25), include_test=False):
        return get_history(self.db, "crossing1", period, day, include_test, self.now)

    def alerts(self):
        return {a["kind"]: a for a in get_live(self.db, self.live, self.now)["alerts"]}

    # --- history ---

    def test_day_starts_at_midnight_in_malaysia(self):
        self.event(MIDNIGHT - 1)
        self.event(MIDNIGHT)
        self.event(NOW)
        day, week = self.history(), self.history("week")
        self.assertEqual(day["summary"]["crossings"], 2)
        self.assertEqual([i for i, b in enumerate(day["over_time"]) if b["crossings"]], [0, 10])
        self.assertEqual([b["crossings"] for b in week["over_time"]], [0, 0, 0, 1, 2, 0, 0])

    def test_period_dates(self):
        for period, day, expected in (
                ("day", date(2026, 3, 1), ("2026-03-01", "2026-03-02", "2026-02-22", "2026-02-23")),
                ("week", date(2027, 1, 3), ("2026-12-28", "2027-01-04", "2026-12-21", "2026-12-28")),
                ("month", date(2026, 1, 31), ("2026-01-01", "2026-02-01", "2025-12-01", "2026-01-01")),
                ("month", date(2026, 12, 5), ("2026-12-01", "2027-01-01", "2026-11-01", "2026-12-01")),
                ("year", date(2026, 7, 1), ("2026-01-01", "2027-01-01", "2025-01-01", "2026-01-01"))):
            with self.subTest(period=period, day=day):
                self.assertEqual(tuple(map(str, period_dates(period, day))), expected)

    def test_buckets_of_month_and_year(self):
        for month, day in ((1, 1), (2, 28), (12, 25)):
            self.event(datetime(2026, month, day, 9, tzinfo=MALAYSIA).timestamp())
        year, feb = self.history("year"), self.history("month", date(2026, 2, 3))
        self.assertEqual([b["crossings"] for b in year["over_time"]], [1, 1] + [0] * 9 + [1])
        self.assertEqual([b["crossings"] for b in feb["over_time"]], [0] * 27 + [1])
        self.assertEqual(len(feb["previous_over_time"]), 31)

    def test_unfinished_period_is_compared_with_the_same_part(self):
        week_ago = NOW - 7 * 86_400                    # 10:30 on the same weekday
        for ts in (week_ago - 7200, week_ago - 1, week_ago + 1, week_ago + 7200, NOW - 1):
            self.event(ts)
        h = self.history()
        self.assertEqual((h["summary"]["crossings"], h["previous"]["crossings"]), (1, 2))
        self.assertEqual(sum(b["crossings"] for b in h["previous_over_time"]), 4)
        self.now = MIDNIGHT + 86_400                   # the day is over: compare all of it
        self.assertEqual(self.history()["previous"]["crossings"], 4)

    def test_peak_hour_is_an_average_of_the_days_in_use(self):
        thursday = MIDNIGHT - 86_400
        self.event(thursday + 8 * 3600, pedestrian_count=9)
        self.event(thursday + 17 * 3600, pedestrian_count=10)
        self.event(MIDNIGHT + 8 * 3600, pedestrian_count=3)
        h = self.history("week")
        # 08:00 has had two days, 17:00 only one: today's 17:00 is still to come
        self.assertEqual(h["summary"]["peak_hour"], {"hour": 17, "people_per_day": 10.0})
        self.assertEqual(h["typical_day"][8]["people_per_day"], 6.0)
        self.assertEqual((h["weekdays"][3][8], h["weekdays"][4][8]), (9.0, 3.0))
        self.assertIsNone(h["weekdays"][4][17])        # not yet
        self.assertIsNone(h["weekdays"][0][8])         # no records on Monday

    def test_test_data_is_hidden_by_default(self):
        self.event(NOW - 1)
        self.event(NOW, mode="simulator")
        self.assertEqual(self.history()["summary"]["crossings"], 1)
        self.assertEqual(self.history(include_test=True)["summary"]["crossings"], 2)

    def test_averages_leave_out_the_time_without_camera(self):
        self.event(NOW - 3, total_s=16.0, baseline_total_s=8.0, wait_s=20.0)
        self.event(NOW - 2, total_s=8.0, baseline_total_s=8.0, wait_s=None)
        self.event(NOW - 1, mode="fallback", pedestrian_count=0, total_s=9.0, wait_s=4.0)
        s = self.history()["summary"]
        self.assertEqual((s["crossings"], s["camera_offline"], s["avg_extra_s"], s["avg_wait_s"],
                          s["avg_pedestrians"], s["longer_share"]), (3, 1, 4.0, 20.0, 2.0, 0.5))

    def test_averages_leave_out_crossings_with_nobody_counted(self):
        self.event(NOW - 2, total_s=16.0, baseline_total_s=8.0, wait_s=10.0)
        # saved before the checks existed: today it would go to rejected_events
        old = crossing(ts=NOW - 1, pedestrian_count=0, total_s=9.0, baseline_total_s=8.0,
                       wait_s=30.0)
        self.db.add_event("crossing1", NOW, {**old, "speeds_mps": "[]"}, "{}")
        self.event(NOW, mode="fallback", pedestrian_count=0)
        s = self.history()["summary"]
        self.assertEqual((s["crossings"], s["nobody_counted"], s["camera_offline"],
                          s["avg_extra_s"], s["avg_wait_s"], s["longer_share"]),
                         (3, 1, 1, 8.0, 10.0, 1.0))

    def test_speeds_are_counted_in_steps(self):
        for i, (speed, measured) in enumerate(((0.7, True), (0.79, True), (1.2, True),
                                               (3.0, True), (0.9, False))):
            self.event(NOW - i, slowest_speed_mps=speed, slowest_measured=measured,
                       total_s=9.0 if speed < 1.2 else 8.0, baseline_total_s=8.33)
        self.assertEqual([(s["step"], s["crossings"], s["longer"])
                          for s in self.history()["speeds"]], [(7, 2, 2), (12, 1, 0), (20, 1, 0)])

    def test_empty_history(self):
        h = self.history()
        self.assertEqual((h["events"], h["speeds"], h["summary"]["avg_extra_s"],
                          h["summary"]["peak_hour"], len(h["over_time"])), ([], [], None, None, 24))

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
