import importlib.util
import json
import unittest
from datetime import date
from pathlib import Path

from app import demo
from app.demo import DemoData, crossings_of
from app.history import midnight
from app.messages import check_event

EDGE_CONFIG = Path(__file__).resolve().parents[2] / "edge" / "config.py"
DAY = date(2026, 12, 21)                       # a Monday
NOON = midnight(DAY) + 12 * 3600


class DemoTest(unittest.TestCase):
    def count(self, db):
        return db.query("SELECT COUNT(*) AS n, MIN(ts) AS first, MAX(ts) AS last "
                        "FROM crossing_events")[0]

    def test_crossings_look_like_real_messages(self):
        events = list(crossings_of(DAY))
        self.assertGreater(len(events), 50)
        for event in events:
            message = json.loads(json.dumps(event))
            self.assertEqual(set(check_event(message, event["ts"])), set(event))

    def test_signal_rules_are_followed(self):
        for month in range(1, 13):
            events = list(crossings_of(date(2026, month, 3)))
            for before, after in zip(events, events[1:]):
                # flashing green, 30 s for vehicles, amber and all-red, steady green
                self.assertGreaterEqual(after["ts"] - before["ts"],
                                        before["clearance_s"] + 30 + 4 + 4 - 0.01)

    def test_a_date_always_gives_the_same_crossings(self):
        self.assertEqual(list(crossings_of(DAY)), list(crossings_of(DAY)))

    def test_database_grows_with_time_and_with_the_period(self):
        data = DemoData("crossing1")
        self.addCleanup(lambda: data.database(DAY, NOON).close())
        morning = self.count(data.database(DAY, NOON))
        self.assertLessEqual(morning["last"], NOON)
        whole_day = sum(1 for _ in crossings_of(DAY))
        next_day = midnight(date(2026, 12, 22))
        self.assertEqual(self.count(data.database(DAY, next_day))["n"], whole_day)
        longer = self.count(data.database(date(2026, 12, 19), next_day))
        self.assertGreater(longer["n"], whole_day)
        self.assertLess(longer["first"], midnight(date(2026, 12, 20)))

    @unittest.skipUnless(EDGE_CONFIG.exists(), "edge/ is not available")
    def test_same_timing_values_as_the_laptop(self):
        spec = importlib.util.spec_from_file_location("edge_config", EDGE_CONFIG)
        config = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(config)
        for name in ("CROSSING_LENGTH_M", "WALK_START_S", "CLEARANCE_BUFFER_S",
                     "MIN_CLEARANCE_S", "MAX_CLEARANCE_S", "UNKNOWN_SPEED_MPS",
                     "BASELINE_SPEED_MPS", "MIN_VEHICLE_GREEN_S", "FALLBACK_DONT_WALK_S"):
            self.assertEqual(getattr(demo, name), getattr(config, name), name)
        self.assertEqual(demo.VEHICLE_STOP_S, config.VEHICLE_AMBER_S + config.ALL_RED_S)
