"""Starts the WalkWise cloud application. Run from the cloud/ folder:

    python -m app.main

One program does everything: it receives MQTT messages, stores them, and serves the API and
the dashboard.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import sys
import time
from contextlib import asynccontextmanager

import uvicorn

from .api import create_app
from .config import Settings, load_settings
from .database import Database
from .ingest import Ingest, MessageHandler
from .live_state import LiveState

log = logging.getLogger("walkwise")

CLEANUP_EVERY_S = 3600


async def clean_up(db: Database, settings: Settings) -> None:
    while True:
        try:
            deleted = db.delete_old(time.time(), settings.retention_days)
            log.debug("Deleted %d old signal/status rows", deleted)
        except sqlite3.Error:
            log.exception("Cleanup failed; trying again later")
        await asyncio.sleep(CLEANUP_EVERY_S)


def main() -> None:
    try:
        settings = load_settings()
    except ValueError as e:
        sys.exit(f"Bad setting: {e}")
    logging.basicConfig(level=settings.log_level,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    db, live = Database(settings.db_path), LiveState()
    log.info("Database: %s", settings.db_path)

    @asynccontextmanager
    async def lifespan(_app):  # runs around the web server
        ingest = Ingest(settings, MessageHandler(db, live))
        ingest.start()
        cleanup = asyncio.create_task(clean_up(db, settings))
        log.info("Dashboard: http://%s:%d", settings.http_host, settings.http_port)
        yield
        cleanup.cancel()
        ingest.stop()
        db.close()
        log.info("Stopped")

    # Ctrl+C and "systemctl stop" are handled by uvicorn, which then sets should_exit.
    app = create_app(db, live, lifespan, stopping=lambda: server.should_exit)
    server = uvicorn.Server(uvicorn.Config(
        app, host=settings.http_host, port=settings.http_port, log_config=None,
        access_log=False, timeout_graceful_shutdown=3))
    server.run()


if __name__ == "__main__":
    main()
