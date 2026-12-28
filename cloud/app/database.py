"""SQLite storage. The table definitions are in schema.sql."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Optional

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
DAY_S = 86_400
MAX_REJECTED_BYTES = 8192


class Database:
    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # MQTT messages arrive on another thread, so one lock protects the connection.
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=5)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")  # reading does not block writing
        self._db.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _insert(self, table: str, row: dict[str, Any], on_conflict: str = "") -> bool:
        # table and column names come from this program, never from a message
        columns, marks = ", ".join(row), ", ".join("?" * len(row))
        with self._lock, self._db:
            cursor = self._db.execute(
                f"INSERT INTO {table} ({columns}) VALUES ({marks}) {on_conflict}",
                tuple(row.values()))
            return cursor.rowcount == 1

    def add_event(self, crossing_id: str, received_at: float, event: dict[str, Any],
                  raw_json: str) -> bool:
        """Save a crossing. Returns False if it was already saved (a duplicate)."""
        row = {"crossing_id": crossing_id, "received_at": received_at, **event,
               "raw_json": raw_json}
        return self._insert("crossing_events", row,
                            "ON CONFLICT (crossing_id, ts) DO NOTHING")

    def add_demo_events(self, crossing_id: str, events: list[dict[str, Any]]) -> None:
        """Save many simulated crossings at once (see demo.py)."""
        if not events:
            return
        columns = ("crossing_id", "received_at", "raw_json", *events[0])
        rows = [(crossing_id, e["ts"], "{}",
                 *(json.dumps(v) if isinstance(v, list) else v for v in e.values()))
                for e in events]
        with self._lock, self._db:
            self._db.executemany(
                f"INSERT INTO crossing_events ({', '.join(columns)}) "
                f"VALUES ({', '.join('?' * len(columns))})", rows)

    def add_rejected(self, crossing_id: str, received_at: float, reason: str,
                     payload: bytes) -> None:
        """Note a crossing that did not pass the checks. It is never part of any statistic."""
        self._insert("rejected_events", {
            "crossing_id": crossing_id, "received_at": received_at, "reason": reason,
            "payload": payload[:MAX_REJECTED_BYTES].decode("utf-8", errors="replace")})

    def add_signal_change(self, crossing_id: str, received_at: float,
                          signal: dict[str, Any]) -> None:
        self._insert("signal_changes", {
            "crossing_id": crossing_id, "received_at": received_at,
            **{k: signal[k] for k in ("state", "signal", "vehicle", "mode")}})

    def add_status(self, crossing_id: str, received_at: float, source: str,
                   status: dict[str, Any]) -> None:
        self._insert("status_log", {
            "crossing_id": crossing_id, "received_at": received_at, "source": source,
            **{k: status[k] for k in ("online", "link", "mode", "rssi", "uptime_s")}})

    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, params)]

    def last_signal(self, crossing_id: str) -> Optional[dict[str, Any]]:
        rows = self.query("SELECT * FROM signal_changes WHERE crossing_id = ? "
                          "ORDER BY id DESC LIMIT 1", (crossing_id,))
        return rows[0] if rows else None

    def last_status(self, crossing_id: str, source: str) -> Optional[dict[str, Any]]:
        rows = self.query("SELECT * FROM status_log WHERE crossing_id = ? AND source = ? "
                          "ORDER BY id DESC LIMIT 1", (crossing_id, source))
        return rows[0] if rows else None

    def last_seen(self, crossing_id: str, part: str) -> Optional[float]:
        """The last saved heartbeat of the 'controller', 'camera' or 'device'. An offline
        message is not a heartbeat: the broker can send it long after the part went silent."""
        if part == "device":
            sql = ("SELECT MAX(received_at) AS at FROM status_log "
                   "WHERE crossing_id = ? AND source = 'device' AND online = 1")
            return self.query(sql, (crossing_id,))[0]["at"]
        camera = "AND mode = 'camera'" if part == "camera" else ""
        sql = ("SELECT MAX(received_at) AS at FROM ("
               f"SELECT received_at FROM signal_changes WHERE crossing_id = ? {camera} "
               "UNION ALL SELECT received_at FROM status_log WHERE crossing_id = ? "
               f"AND source = 'controller' AND online = 1 AND mode IS NOT NULL {camera})")
        return self.query(sql, (crossing_id, crossing_id))[0]["at"]

    def last_event_id(self, crossing_id: str) -> Optional[int]:
        return self.query("SELECT MAX(id) AS id FROM crossing_events WHERE crossing_id = ?",
                          (crossing_id,))[0]["id"]

    def delete_old(self, now: float, days: int) -> int:
        """Remove old signal, status and rejected rows. Crossing events are never deleted."""
        limit = now - days * DAY_S
        with self._lock, self._db:
            return sum(self._db.execute(f"DELETE FROM {table} WHERE received_at < ?",
                                        (limit,)).rowcount
                       for table in ("signal_changes", "status_log", "rejected_events"))
