"""WalkWise signal simulator: run the real crossing controller without a camera.

Sends exactly the same MQTT messages as run_tracking.py, so you can test the signal
hardware (Maker Feather S3) or the cloud dashboard without the AI part:

    python simulate_signal.py --mqtt-host 192.168.43.50
    python simulate_signal.py --speeds 1.2,0.5           # a slow walker in the group
    python simulate_signal.py --auto 20                  # request a crossing every 20 s

Press Enter to request a crossing (like someone waiting at the kerb), q + Enter to quit.
"""
from __future__ import annotations

import argparse
import queue
import threading
import time

import config
from crossing_timing import DONT_WALK, CrossingController, Pedestrian, TimingParams
from signal_link import SignalLink


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mqtt-host", default=config.MQTT_HOST, help="MQTT broker address")
    p.add_argument("--speeds", default="1.2,0.7",
                   help="walking speeds (m/s) of the simulated waiting group, e.g. 1.2,0.5")
    p.add_argument("--auto", type=float, default=0,
                   help="also request a crossing automatically every N seconds of red")
    p.add_argument("--vehicle-green", type=float, default=config.MIN_VEHICLE_GREEN_S,
                   help="minimum vehicle green between crossings (s), e.g. 10 for quick tests")
    return p.parse_args()


def read_keys(q: queue.Queue) -> None:
    """Console input in a background thread (input() blocks)."""
    while True:
        try:
            q.put(input().strip().lower())
        except EOFError:
            q.put("q")
            return


def main() -> None:
    args = parse_args()
    group = [Pedestrian(i + 1, float(v)) for i, v in enumerate(args.speeds.split(","))]
    controller = CrossingController(TimingParams(min_vehicle_green_s=args.vehicle_green))
    link = SignalLink(host=args.mqtt_host)
    print(f"MQTT: connecting to {args.mqtt_host}:{config.MQTT_PORT} "
          f"(topics {config.TOPIC_PREFIX}/...)")
    print(f"Simulated group: {', '.join(f'{p.walking_speed} m/s' for p in group)} | "
          f"crossing {config.CROSSING_LENGTH_M} m | vehicle green >= {args.vehicle_green:.0f} s")
    print("Press Enter to request a crossing, q + Enter to quit.\n")

    keys: queue.Queue = queue.Queue()
    threading.Thread(target=read_keys, args=(keys,), daemon=True).start()
    last_line = 0.0
    try:
        while True:
            now = time.monotonic()
            button, source = False, "button"
            while not keys.empty():
                if keys.get() == "q":
                    return
                button = True
            if (args.auto and controller.state == DONT_WALK
                    and controller.dont_walk_elapsed_s(now) >= args.auto):
                button, source = True, "auto"

            for event in controller.update(now, group, button=button, source=source):
                print(f"[{time.strftime('%H:%M:%S')}] {event}")
            link.publish_signal(controller, now, "simulator")
            crossing = controller.pop_new_crossing()
            if crossing:
                link.publish_crossing(crossing, "simulator")

            if now - last_line >= 1.0:  # one status line per second
                last_line = now
                st = controller.status(now)
                info = ""
                if st["countdown_s"] is not None:
                    info = f"countdown {st['countdown_s']:.0f} s"
                elif st["walk_in_s"] is not None:
                    info = f"requested: WALK in {st['walk_in_s']:.0f} s"
                print(f"    pedestrians {st['signal']:<14} vehicles {st['vehicle']:<6} "
                      f"{info:<26} | {link.device_summary()}")
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        link.close()
        print("Stopped.")


if __name__ == "__main__":
    main()
