"""Starts the WalkWise cloud application. Run from the cloud/ folder:

    python -m app.main
"""
from __future__ import annotations

import logging
import signal
import sqlite3
import sys
import threading
import time

from .config import load_settings
from .database import Database
from .ingest import Ingest, MessageHandler
from .live_state import LiveState

CLEANUP_EVERY_S = 3600


def main() -> None:
    try:
        settings = load_settings()
    except ValueError as e:
        sys.exit(f"Bad setting: {e}")
    logging.basicConfig(level=settings.log_level,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("walkwise")

    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):  # Ctrl+C, or "systemctl stop"
        signal.signal(name, lambda *_: stop.set())

    db = Database(settings.db_path)
    log.info("Database: %s", settings.db_path)
    ingest = Ingest(settings, MessageHandler(db, LiveState()))
    ingest.start()
    try:
        next_cleanup = 0.0
        while not stop.wait(0.5):  # short waits so Ctrl+C also works on Windows
            if time.monotonic() >= next_cleanup:
                next_cleanup = time.monotonic() + CLEANUP_EVERY_S
                try:
                    deleted = db.delete_old(time.time(), settings.retention_days)
                    log.debug("Deleted %d old signal/status rows", deleted)
                except sqlite3.Error:
                    log.exception("Cleanup failed; trying again later")
    finally:
        ingest.stop()
        db.close()
        log.info("Stopped")


if __name__ == "__main__":
    main()
