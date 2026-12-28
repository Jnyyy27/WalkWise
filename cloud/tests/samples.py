"""Example messages, in the formats sent by edge/ and firmware/."""
import json

TOPIC = "walkwise/crossing1/"
NOW = 1_767_000_100.0

SIGNAL = {"seq": 42, "state": "DONT_WALK", "signal": "RED", "vehicle": "AMBER",
          "remaining_s": None, "countdown_s": None, "clearance_s": 6.71,
          "request_pending": True, "walk_in_s": 3.0, "mode": "camera"}

DEVICE = {"online": True, "signal": "RED", "link": "ok", "mode": "camera", "rssi": -58,
          "uptime_s": 1234, "ip": "192.168.43.77"}

EVENT = {"ts": 1_767_000_000.0, "mode": "camera", "crossing": 1, "request_source": "auto",
         "wait_s": 31.0, "pedestrian_count": 2, "unmeasured_count": 1,
         "speeds_mps": [0.7, None], "slowest_speed_mps": 0.7, "slowest_id": 2,
         "slowest_measured": True, "walk_s": 4.0, "clearance_s": 6.71, "total_s": 10.71,
         "baseline_total_s": 8.33, "capped": False, "predicted_arrivals": 0,
         "late_arrivals": 1, "extended_s": 2.38, "planned_total_s": 8.33}


def crossing(**changes) -> dict:
    """EVENT with changes; the values that depend on them are adjusted too."""
    event = {**EVENT, **changes}
    people = event["pedestrian_count"]
    event["speeds_mps"] = [event["slowest_speed_mps"]] * people
    event["clearance_s"] = event["total_s"] - event["walk_s"]
    return event


def encode(message: dict, **changes) -> bytes:
    return json.dumps({**message, **changes}).encode()
