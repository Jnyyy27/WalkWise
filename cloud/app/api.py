"""Web API and dashboard page. Read only: nothing here can change the crossing signal."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, AsyncIterator, Callable, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from .database import Database
from .demo import DemoData
from .insights import get_insights, get_records, get_today
from .history import MALAYSIA, Period, get_history, period_dates
from .live_state import LiveState
from .sites import SimulatedSite, Site

CROSSING_ID = "crossing1"
SiteId = Literal["crossing1", "crossing2"]
Day = Annotated[date, Query(ge=date(2020, 1, 1), le=date(2100, 1, 1))]
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"   # built from dashboard/
STREAM_CHECK_S = 0.25          # how often to look for a change
STREAM_EVERY_S = 1.0           # send at least this often


def get_alerts(live: dict[str, Any], db: Database,
               crossing_id: str = CROSSING_ID) -> list[dict[str, Any]]:
    """Problems happening now. 'since' is when the part was last heard (None = never)."""
    alerts = []
    for source, seen in (("controller", live["signal_at"]), ("device", live["device_at"])):
        if live[f"{source}_online"]:
            continue
        if seen is None:   # nothing since this program started: look in the database
            last = db.last_status(crossing_id, source)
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


def get_sites(sites: list[Site], now: float) -> dict[str, Any]:
    """Everything on the live page, for every crossing."""
    today = datetime.fromtimestamp(now, MALAYSIA).date()
    result = []
    for site in sites:
        state = site.snapshot(now)
        laptop = state["controller_online"]
        online = {"controller": laptop,
                  # the laptop reports the camera, so without the laptop there is no video
                  "camera": laptop and state["signal"]["mode"] == "camera",
                  "device": state["device_online"]}
        result.append({**state, "id": site.id, "name": site.name, "simulated": site.simulated,
                       "online": online, "last_seen": site.last_seen(now),
                       "alerts": [part for part, ok in online.items() if not ok],
                       "activity": site.activity(now),
                       "last_event_id": site.db.last_event_id(site.id),
                       "today": get_today(site.db, site.id, today)})
    return {"now": now, "sites": result}


def create_app(db: Database, live: LiveState, lifespan: Callable | None = None,
               stopping: Callable[[], bool] = lambda: False) -> FastAPI:
    """stopping: tells open dashboard streams to end, so the program can exit."""
    app = FastAPI(title="WalkWise cloud API", lifespan=lifespan)
    demo = DemoData(CROSSING_ID)
    sites = {site.id: site for site in (Site(CROSSING_ID, "Crossing 1", db, live),
                                        SimulatedSite("crossing2", "Crossing 2"))}

    @app.get("/api/health")
    def health() -> dict[str, str]:
        db.query("SELECT 1")
        return {"status": "ok"}

    @app.get("/api/live")
    def live_now() -> dict[str, Any]:
        """Signal, countdown, who is online, and current alerts."""
        return get_live(db, live, time.time())

    @app.get("/api/history")
    def history(period: Period = "week",
                day: Annotated[date | None, Query(alias="date", ge=date(2020, 1, 1),
                                                  le=date(2100, 1, 1))] = None,
                data: Literal["real", "test", "demo"] = "real") -> dict[str, Any]:
        """Totals, averages and charts for the day, week, month or year containing 'date'
        (default: today). data: real crossings, real + test crossings, or the demo."""
        now = time.time()
        day = day or datetime.fromtimestamp(now, MALAYSIA).date()
        source = db
        if data == "demo":     # from the start of the period it is compared with
            source = demo.database(period_dates(period, day)[2], now)
        return {"data": data, **get_history(source, CROSSING_ID, period, day,
                                            data == "test", now)}

    def push(request: Request, read: Callable[[], Any], key_of: Callable[[Any], Any]
             ) -> StreamingResponse:
        """Sends read() to the browser when key_of() changes, and at least every second."""

        async def messages() -> AsyncIterator[str]:
            sent_at, sent = 0.0, None
            while not stopping() and not await request.is_disconnected():
                state = await run_in_threadpool(read)
                key = key_of(state)
                if key != sent or time.monotonic() - sent_at >= STREAM_EVERY_S:
                    sent_at, sent = time.monotonic(), key
                    yield f"data: {json.dumps(state)}\n\n"
                await asyncio.sleep(STREAM_CHECK_S)

        return StreamingResponse(messages(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    def key_of(state: dict[str, Any]) -> tuple:
        return (state["signal"], state["controller_online"], state["device_online"],
                state["last_event_id"])

    @app.get("/api/stream")
    async def stream(request: Request) -> StreamingResponse:
        """The same data as /api/live, pushed to the browser (Server-Sent Events)."""
        return push(request, lambda: get_live(db, live, time.time()), key_of)

    @app.get("/api/sites/stream")
    async def sites_stream(request: Request) -> StreamingResponse:
        """The live state of every crossing, pushed to the browser."""
        return push(request, lambda: get_sites(list(sites.values()), time.time()),
                    lambda state: [(site["alerts"], key_of(site))
                                   for site in state["sites"]])

    def check_dates(start: date, end: date) -> None:
        if not timedelta(0) <= end - start <= timedelta(days=366):
            raise HTTPException(422, "end must be 0 to 366 days after start")

    @app.get("/api/insights")
    def insights(site: SiteId, start: Day, end: Day) -> dict[str, Any]:
        """Cards and charts of one crossing, from 'start' to 'end' (both included)."""
        check_dates(start, end)
        return get_insights(sites[site].db, site, start, end)

    @app.get("/api/records")
    def records(start: Day, end: Day, site: Literal["all", "crossing1", "crossing2"] = "all",
                kind: Literal["real", "camera", "offline", "test", "all"] = "real"
                ) -> list[dict[str, Any]]:
        """Single crossings, newest first."""
        check_dates(start, end)
        chosen = sites.values() if site == "all" else [sites[site]]
        found = [r for s in chosen for r in get_records(s.db, s.id, start, end, kind)]
        return sorted(found, key=lambda r: r["ts"], reverse=True)

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True))
    return app
