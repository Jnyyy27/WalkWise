"""Checks that the cloud accepts what the laptop code in edge/ really sends.

If a change in edge/ breaks a message format, this test fails before deployment.
The laptop code needs OpenCV and NumPy. The VM does not have them, so the test is skipped
there: run it on a laptop with the laptop AI's Python environment.
"""
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from app.database import Database
from app.ingest import MessageHandler
from app.live_state import LiveState

EDGE = Path(__file__).resolve().parents[2] / "edge"


@unittest.skipUnless((EDGE / "signal_link.py").exists(), "edge/ is not available")
@unittest.skipUnless(find_spec("cv2") and find_spec("numpy"),
                     "needs the laptop AI's packages (OpenCV, NumPy)")
class EdgeContractTest(unittest.TestCase):
    def test_full_crossing(self):
        sys.path.insert(0, str(EDGE))
        self.addCleanup(sys.path.remove, str(EDGE))
        import signal_link
        from crossing_timing import CrossingController, Pedestrian

        db, live = Database(":memory:"), LiveState()
        self.addCleanup(db.close)
        handler = MessageHandler(db, live)
        with patch.object(signal_link.mqtt, "Client") as fake_client:
            link = signal_link.SignalLink()
            fake_client.return_value.publish.side_effect = (
                lambda topic, payload, **_: handler.handle(topic, payload.encode()))
            controller = CrossingController()
            group = [Pedestrian(1, 1.2), Pedestrian(2, None)]
            for tenth in range(600):  # one simulated minute
                now = tenth / 10
                controller.update(now, group, button=tenth == 10)
                link.publish_signal(controller, now)
                crossing = controller.pop_new_crossing()
                if crossing:
                    link.publish_crossing(crossing)

        events = db.query("SELECT * FROM crossing_events")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["pedestrian_count"], 2)
        self.assertEqual(events[0]["speeds_mps"], "[1.2, null]")
        lights = [r["signal"] for r in db.query("SELECT signal FROM signal_changes "
                                                "WHERE vehicle = 'RED' ORDER BY id")]
        self.assertEqual(lights, ["RED", "GREEN", "GREEN_FLASHING"])
