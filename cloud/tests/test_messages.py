import unittest

from app import messages
from app.messages import InvalidMessage

from .samples import DEVICE, EVENT, NOW, SIGNAL


class MessagesTest(unittest.TestCase):
    def test_topics(self):
        self.assertEqual(messages.parse_topic("walkwise/crossing1/device/status"),
                         ("crossing1", "device"))
        self.assertEqual(messages.parse_topic("walkwise/crossing2/event"),
                         ("crossing2", "event"))
        for topic in ("walkwise/crossing1/other", "walkwise/crossing1", "else/crossing1/event",
                      "walkwise//event"):
            self.assertIsNone(messages.parse_topic(topic), topic)

    def test_broken_json(self):
        for payload in (b"", b"hello", b"[1, 2]", b"\xff\xfe", b'{"ts": NaN}', b"[" * 5000,
                        b'{"a": "' + b"x" * 9000 + b'"}'):
            with self.subTest(payload[:12]), self.assertRaises(InvalidMessage):
                messages.parse_json(payload)

    def test_valid_messages_and_unknown_fields(self):
        messages.check_signal({**SIGNAL, "new_field": 1})
        messages.check_status({**DEVICE, "new_field": 1})
        messages.check_event({**EVENT, "new_field": 1}, NOW)
        self.assertFalse(messages.check_status({"online": False})["online"])

    def test_bad_events(self):
        for change in ({"ts": None}, {"ts": "today"}, {"ts": 5}, {"ts": NOW * 1000},
                       {"pedestrian_count": -1}, {"pedestrian_count": True},
                       {"total_s": float("inf")}, {"speeds_mps": "fast"},
                       {"speeds_mps": [1.0, "x"]}, {"slowest_measured": "yes"},
                       {"mode": ""}):
            with self.subTest(change), self.assertRaises(InvalidMessage):
                messages.check_event({**EVENT, **change}, NOW)

    def test_impossible_zero_and_negative_values(self):
        for name in ("slowest_speed_mps", "walk_s", "clearance_s", "total_s",
                     "baseline_total_s", "planned_total_s", "speeds_mps"):
            for value in (0, -1):
                change = {name: [1.0, value] if name == "speeds_mps" else value}
                with self.subTest(change), self.assertRaises(InvalidMessage):
                    messages.check_event({**EVENT, **change}, NOW)
        for name in ("wait_s", "extended_s", "late_arrivals"):
            messages.check_event({**EVENT, name: 0}, NOW)      # zero can really happen
            with self.subTest(name), self.assertRaises(InvalidMessage):
                messages.check_event({**EVENT, name: -1}, NOW)

    def test_impossible_crossings(self):
        for change in ({"pedestrian_count": 0, "speeds_mps": []},      # nobody, camera working
                       {"pedestrian_count": 5},                        # only 2 speeds
                       {"slowest_speed_mps": 1.5},                     # 0.7 is slower
                       {"speeds_mps": [50.0, 0.7]}, {"total_s": 99.0}, {"wait_s": 10_000.0},
                       {"total_s": 1000.0, "clearance_s": 996.0},
                       {"ts": NOW + 3600}, {"ts": NOW - 30 * 86_400}):
            with self.subTest(change), self.assertRaises(InvalidMessage):
                messages.check_event({**EVENT, **change}, NOW)

    def test_unusual_but_possible_crossings(self):
        for change in ({"mode": "fallback", "pedestrian_count": 0, "speeds_mps": [],
                        "slowest_speed_mps": 0.9},                     # the camera is off
                       {"speeds_mps": [1.3, None], "slowest_speed_mps": 0.9},  # one assumed
                       {"ts": NOW - 86_400}):                          # kept by the broker
            with self.subTest(change):
                messages.check_event({**EVENT, **change}, NOW)

    def test_bad_signals(self):
        for change in ({"state": "RUN"}, {"signal": "GREEN"}, {"vehicle": "BLUE"},
                       {"countdown_s": -1}, {"mode": None}):
            with self.subTest(change), self.assertRaises(InvalidMessage):
                messages.check_signal({**SIGNAL, **change})
