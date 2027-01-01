"""Web API and dashboard page. Read only: nothing here can change the crossing signal."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, AsyncIterator, Callable

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from .database import Database
from .insights import MALAYSIA, get_insights, get_records, get_today
from .live_state import LiveState

CROSSING_ID = "crossing1"
Day = Annotated[date, Query(ge=date(2020, 1, 1), le=date(2100, 1, 1))]
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"   # built from dashboard/
STREAM_CHECK_S = 0.25          # how often to look for a change
STREAM_EVERY_S = 1.0           # send at least this often


def get_live(db: Database, live: LiveState, now: float) -> dict[str, Any]:
    """Everything the live page shows."""
    state = live.snapshot(CROSSING_ID, now)
    today = get_today(db, CROSSING_ID, datetime.fromtimestamp(now, MALAYSIA).date())
    last_event_id = db.last_event_id(CROSSING_ID)
    # the last heartbeat of each part, also from before this program started
    last_seen = {part: at or db.last_seen(CROSSING_ID, part)
                 for part, at in live.last_seen(CROSSING_ID).items()}

    laptop = state["controller_online"]
    mode = state["signal"]["mode"] if state["signal"] else None
    online = {"controller": laptop,
              # the laptop reports the camera, so without the laptop there is no video
              "camera": laptop and mode == "camera",
              "device": state["device_online"]}
    # Was the part ever there? If not, it is not "offline": there is just no data.
    known = {"controller": last_event_id or db.last_status(CROSSING_ID, "controller"),
             "camera": today["last"] or mode == "fallback",
             "device": state["device"] or db.last_status(CROSSING_ID, "device")}
    status = {part: "online" if online[part]
              else "offline" if last_seen[part] or known[part] else "no_data"
              for part in online}
    return {**state, "now": now, "status": status, "last_seen": last_seen, "today": today,
            # the other pages load again when this number changes
            "last_event_id": last_event_id}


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
        """Signal, countdown, equipment and today's crossings."""
        return get_live(db, live, time.time())

    @app.get("/api/stream")
    async def stream(request: Request) -> StreamingResponse:
        """The same data as /api/live, pushed to the browser (Server-Sent Events)."""

        async def messages() -> AsyncIterator[str]:
            sent_at, sent = 0.0, None
            while not stopping() and not await request.is_disconnected():
                state = await run_in_threadpool(live_now)
                key = (state["signal"], state["status"], state["last_event_id"])
                if key != sent or time.monotonic() - sent_at >= STREAM_EVERY_S:
                    sent_at, sent = time.monotonic(), key
                    yield f"data: {json.dumps(state)}\n\n"
                await asyncio.sleep(STREAM_CHECK_S)

        return StreamingResponse(messages(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    def check_dates(start: date, end: date) -> None:
        if not timedelta(0) <= end - start <= timedelta(days=366):
            raise HTTPException(422, "end must be 0 to 366 days after start")

    @app.get("/api/insights")
    def insights(start: Day, end: Day) -> dict[str, Any]:
        """Cards and charts, from 'start' to 'end' (both included)."""
        check_dates(start, end)
        return get_insights(db, CROSSING_ID, start, end)

    @app.get("/api/records")
    def records(start: Day, end: Day) -> list[dict[str, Any]]:
        """Single crossings, newest first."""
        check_dates(start, end)
        return get_records(db, CROSSING_ID, start, end)

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True))
    return app
