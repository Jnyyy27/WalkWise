"""Web API and dashboard page. Read only: nothing here can change the crossing signal."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from .database import Database
from .history import Period, get_history
from .live_state import LiveState

CROSSING_ID = "crossing1"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"   # built from dashboard/
STREAM_CHECK_S = 0.25          # how often to look for a change
STREAM_EVERY_S = 1.0           # send at least this often


def get_alerts(live: dict[str, Any], db: Database) -> list[dict[str, Any]]:
    """Problems happening now. 'since' is when the part was last heard (None = never)."""
    alerts = []
    for source, seen in (("controller", live["signal_at"]), ("device", live["device_at"])):
        if live[f"{source}_online"]:
            continue
        if seen is None:   # nothing since this program started: look in the database
            last = db.last_status(CROSSING_ID, source)
            seen = last["received_at"] if last else None
        alerts.append({"kind": f"{source}_offline", "level": "critical", "since": seen})
    if live["controller_online"] and live["signal"]["mode"] == "fallback":
        alerts.append({"kind": "camera_fallback", "level": "warning", "since": None})
    return alerts


def get_live(db: Database, live: LiveState, now: float) -> dict[str, Any]:
    state = live.snapshot(CROSSING_ID, now)
    return {**state, "now": now, "alerts": get_alerts(state, db),
            # the page reloads its history when this number changes
            "last_event_id": db.last_event_id(CROSSING_ID)}


def create_app(db: Database, live: LiveState, lifespan: Callable | None = None,
               stopping: Callable[[], bool] = lambda: False) -> FastAPI:
    """stopping: tells open dashboard streams to end, so the program can exit."""
    app = FastAPI(title="WalkWise cloud API", lifespan=lifespan)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        db.query("SELECT 1")
        return {"status": "ok"}

    @app.get("/api/live")
    def live_now() -> dict[str, Any]:
        """Signal, countdown, who is online, and current alerts."""
        return get_live(db, live, time.time())

    @app.get("/api/history")
    def history(period: Period = "today", include_test: bool = False) -> dict[str, Any]:
        """Crossings, averages and counts per hour or day."""
        return get_history(db, CROSSING_ID, period, include_test, time.time())

    @app.get("/api/stream")
    async def stream(request: Request) -> StreamingResponse:
        """The same data as /api/live, pushed to the browser (Server-Sent Events)."""

        async def messages() -> AsyncIterator[str]:
            sent_at, sent = 0.0, None
            while not stopping() and not await request.is_disconnected():
                state = await run_in_threadpool(get_live, db, live, time.time())
                key = (state["signal"], state["controller_online"], state["device_online"],
                       state["last_event_id"])
                if key != sent or time.monotonic() - sent_at >= STREAM_EVERY_S:
                    sent_at, sent = time.monotonic(), key
                    yield f"data: {json.dumps(state)}\n\n"
                await asyncio.sleep(STREAM_CHECK_S)

        return StreamingResponse(messages(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True))
    return app
