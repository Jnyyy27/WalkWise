import json
import unittest
from datetime import date

from app.api import get_sites
from app.database import Database
from app.history import midnight
from app.ingest import MessageHandler
from app.insights import get_insights, get_records
from app.live_state import LiveState
from app.messages import check_event, check_signal, check_status
from app.sites import RECORDS_DAY, SimulatedSite, Site, simulated_records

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

    def test_camera_offline_and_tests(self):
        self.event(START + 1)
        self.event(START + 2, mode="fallback", pedestrian_count=0, total_s=99.0)
        self.event(START + 3, mode="simulator")
        self.event(START + 4, mode="video")
        s = self.insights()["summary"]
        self.assertEqual((s["crossings"], s["camera_offline"], s["measured"]), (2, 1, 1))
        self.assertEqual(s["avg_total_s"], 10.71)
        found = {kind: len(get_records(self.db, "crossing1", DAY, DAY, kind))
                 for kind in ("real", "camera", "offline", "test", "all")}
        self.assertEqual(found, {"real": 2, "camera": 1, "offline": 1, "test": 2, "all": 4})

    def test_empty(self):
        s = self.insights()["summary"]
        self.assertEqual((s["crossings"], s["peak_hour"], s["avg_speed_mps"]), (0, None, None))

    def test_times_of_a_record(self):
        self.event(START + 100, wait_s=6.0)
        record = get_records(self.db, "crossing1", DAY, DAY, "real")[0]
        self.assertEqual((record["request_at"], record["walk_at"]), (START + 90, START + 96))


class SitesTest(unittest.TestCase):
    def setUp(self):
        self.db, self.live = Database(":memory:"), LiveState()
        self.second = SimulatedSite("crossing2", "Crossing 2")
        self.addCleanup(self.db.close)
        self.addCleanup(self.second.db.close)

    def test_ten_simulated_records_like_real_ones(self):
        events = simulated_records()
        self.assertEqual(len(events), 10)
        for event in events:
            check_event(json.loads(json.dumps(event)), event["ts"])
        s = get_insights(self.second.db, "crossing2", RECORDS_DAY, RECORDS_DAY)["summary"]
        self.assertEqual((s["crossings"], s["peak_hour"]["hour"]), (10, 17))

    def test_live_demo_is_valid_and_mostly_quiet(self):
        states, quiet, longest = set(), 0, 0
        for second in range(9 * 3600, 10 * 3600):
            state = self.second.snapshot(START + second + 0.5)
            signal = state["signal"]
            check_signal(signal)
            check_status(state["device"])
            states.add(signal["state"])
            quiet = 0 if signal["request_pending"] else quiet + 1
            longest = max(longest, quiet)
        self.assertEqual(states, {"DONT_WALK", "WALK", "CLEARANCE"})
        self.assertTrue(90 <= longest <= 181, longest)

    def test_live_demo_totals_and_last_crossing(self):
        for hour in (0, 9, 23):
            now = START + hour * 3600
            activity = self.second.activity(now)
            self.assertEqual((activity["crossings"], activity["people"]), (20, 68))
            self.assertLess(now - activity["last"]["ts"], 1000)     # also just after midnight
            self.assertLessEqual(activity["last"]["ts"], now)

    def test_live_page(self):
        now = START + 3600
        handler = MessageHandler(self.db, self.live, clock=lambda: now)
        handler.handle(TOPIC + "signal", encode(SIGNAL))
        handler.handle(TOPIC + "event", encode(crossing(ts=now)))
        first, second = get_sites([Site("crossing1", "Crossing 1", self.db, self.live),
                                   self.second], now)["sites"]
        self.assertEqual(first["alerts"], ["device"])
        self.assertEqual(first["last_seen"], {"controller": now, "camera": now, "device": None})
        self.assertEqual((first["activity"]["crossings"], first["activity"]["people"]), (1, 2))
        self.assertEqual((second["simulated"], second["alerts"]), (True, []))
        # the demo is not recorded: the other pages keep the ten records
        self.assertEqual(second["today"]["crossings"], 0)
        self.assertEqual(self.second.db.query("SELECT COUNT(*) AS n FROM crossing_events")[0]["n"],
                         10)
        self.assertEqual(self.db.query("SELECT COUNT(*) AS n FROM crossing_events "
                                       "WHERE crossing_id = 'crossing2'")[0]["n"], 0)

    def test_offline_and_last_seen(self):
        now = START + 3600
        handler = MessageHandler(self.db, self.live, clock=lambda: now)
        site = Site("crossing1", "Crossing 1", self.db, self.live)
        handler.handle(TOPIC + "device/status", encode(DEVICE))
        handler.handle(TOPIC + "signal", encode(SIGNAL))
        handler.handle(TOPIC + "signal", encode(SIGNAL, mode="fallback"))
        self.assertEqual(get_sites([site], now)["sites"][0]["alerts"], ["camera"])
        # silence: everything times out, and a restart does not lose the times
        for live in (self.live, LiveState()):
            site = Site("crossing1", "Crossing 1", self.db, live)
            state = get_sites([site], now + 60)["sites"][0]
            self.assertEqual(state["alerts"], ["controller", "camera", "device"])
            self.assertEqual(state["last_seen"], dict.fromkeys(
                ("controller", "camera", "device"), now))
