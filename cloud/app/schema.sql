-- WalkWise cloud database (SQLite).
-- All times are UTC, in seconds since 1970. The dashboard converts them to local time.

-- One row per crossing, from walkwise/<crossing_id>/event. Kept forever.
CREATE TABLE IF NOT EXISTS crossing_events (
    id                 INTEGER PRIMARY KEY,
    crossing_id        TEXT    NOT NULL,   -- from the topic, e.g. crossing1
    ts                 REAL    NOT NULL,   -- when the laptop sent the event
    received_at        REAL    NOT NULL,   -- when this server received it
    mode               TEXT    NOT NULL,   -- camera, fallback, video or simulator
    request_source     TEXT,               -- auto, button or fixed-time
    crossing           INTEGER,            -- counter; restarts at 1 with the laptop program
    wait_s             REAL,
    pedestrian_count   INTEGER NOT NULL,
    unmeasured_count   INTEGER,
    speeds_mps         TEXT,               -- JSON list; null = speed not measured
    slowest_speed_mps  REAL    NOT NULL,
    slowest_id         INTEGER,
    slowest_measured   INTEGER,            -- 1 = measured, 0 = assumed speed
    walk_s             REAL    NOT NULL,
    clearance_s        REAL    NOT NULL,
    total_s            REAL    NOT NULL,   -- adaptive crossing time
    baseline_total_s   REAL    NOT NULL,   -- what a fixed-time crossing would give
    capped             INTEGER,
    predicted_arrivals INTEGER,
    late_arrivals      INTEGER,
    extended_s         REAL,
    planned_total_s    REAL,
    raw_json           TEXT    NOT NULL,   -- the original message
    UNIQUE (crossing_id, ts)               -- MQTT may deliver the same event twice
);

-- Crossings that did not pass the checks in messages.py, and why. Not used in statistics.
CREATE TABLE IF NOT EXISTS rejected_events (
    id          INTEGER PRIMARY KEY,
    crossing_id TEXT NOT NULL,
    received_at REAL NOT NULL,
    reason      TEXT NOT NULL,
    payload     TEXT NOT NULL              -- the original message
);

-- One row each time the lights change (not one per second), from .../signal.
CREATE TABLE IF NOT EXISTS signal_changes (
    id          INTEGER PRIMARY KEY,
    crossing_id TEXT NOT NULL,
    received_at REAL NOT NULL,
    state       TEXT NOT NULL,
    signal      TEXT NOT NULL,
    vehicle     TEXT,
    mode        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_signal_changes_time ON signal_changes (received_at);

-- Controller and device status: every change, plus one device sample per minute.
CREATE TABLE IF NOT EXISTS status_log (
    id          INTEGER PRIMARY KEY,
    crossing_id TEXT    NOT NULL,
    received_at REAL    NOT NULL,
    source      TEXT    NOT NULL CHECK (source IN ('controller', 'device')),
    online      INTEGER NOT NULL,
    link        TEXT,                      -- the rest is only sent by the device
    mode        TEXT,
    rssi        INTEGER,                   -- Wi-Fi strength in dBm
    uptime_s    INTEGER
);
CREATE INDEX IF NOT EXISTS idx_status_log_source_time ON status_log (source, received_at);
