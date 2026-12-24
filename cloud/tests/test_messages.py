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

    def test_bad_signals(self):
        for change in ({"state": "RUN"}, {"signal": "GREEN"}, {"vehicle": "BLUE"},
                       {"countdown_s": -1}, {"mode": None}):
            with self.subTest(change), self.assertRaises(InvalidMessage):
                messages.check_signal({**SIGNAL, **change})
