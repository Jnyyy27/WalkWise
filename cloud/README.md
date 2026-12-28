# WalkWise cloud application

Runs on the GCP VM. It listens to the crossing's MQTT messages, stores them in a SQLite
database and shows them on a web dashboard.

**Status**

| Part | State |
|---|---|
| MQTT ingest, message checks, SQLite storage | Implemented |
| API and web dashboard | First version; reachable only through an SSH tunnel |
| Automatic start on the VM (`systemd`) | Implemented |
| Public address with HTTPS and login, database backup | Planned |

## Architecture

```
Laptop (edge/) ─────┐                    ┌─────────────── GCP VM ───────────────┐
                    ├─ MQTT ► Mosquitto ─┼► ingest ─┬► SQLite ─────┬► API ► page │
Feather (firmware/) ┘                    │          └► live state ─┘            │
                                         └──────────────────────────────────────┘
```

This program is **read only**: it never publishes MQTT messages, so it cannot change the
crossing signal. Video never leaves the laptop.

| File | Job |
|---|---|
| `app/main.py` | Starts and stops everything |
| `app/config.py` | Reads the settings |
| `app/ingest.py` | MQTT connection; decides what to save |
| `app/messages.py` | Checks every message before it is used |
| `app/database.py`, `app/schema.sql` | SQLite storage |
| `app/live_state.py` | Latest signal, and whether the laptop and Feather are online |
| `app/history.py` | Peak hours, averages and counts for the dashboard |
| `app/demo.py` | Simulated crossings; Crossing 2 uses its timing rules |
| `app/insights.py` | Cards, charts and records of one crossing between two dates |
| `app/sites.py` | The crossings on the dashboard: Crossing 1 (real), Crossing 2 (simulated) |
| `app/api.py` | Web API; also serves the dashboard page |
| `dashboard/` | Dashboard source code (React, Recharts) |
| `static/` | The built dashboard. Generated: do not edit by hand |
| `deploy/mosquitto/` | Broker configuration and permissions used on the VM |
| `deploy/walkwise-cloud@.service` | Starts the application automatically on the VM |

## Run it on a laptop (Windows PowerShell)

Needs Python 3.12 and an MQTT broker (see `../broker/README.md` for a local one).

```powershell
cd cloud
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env      # then fill in .env
.venv\Scripts\python.exe -m app.main
```

Press Ctrl+C to stop. To send test messages without a camera, run the simulator in another
terminal (it needs the laptop AI's Python environment):

```powershell
cd edge
python simulate_signal.py --mqtt-host 127.0.0.1
```

Press Enter in the simulator to request a crossing. The cloud application logs
`Saved crossing at crossing1 ...` when the flashing green starts. To see the saved data:

```powershell
.venv\Scripts\python.exe -m sqlite3 data\walkwise.db "SELECT ts, mode, pedestrian_count, total_s FROM crossing_events"
```

## Run it on the GCP VM

The code on the VM comes from GitHub. Change code on a laptop and push it; never edit it on
the VM. Mosquitto must already be set up with the files in `deploy/mosquitto/`.

First time (add `-b <branch>` to `git clone` to test a branch):

```bash
sudo apt install -y git python3-venv
cd ~ && git clone https://github.com/Jnyyy27/WalkWise.git
cd WalkWise/cloud
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env && chmod 600 .env     # then fill in .env
sudo cp deploy/walkwise-cloud@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now walkwise-cloud@$USER
```

Update to the newest code:

```bash
cd ~/WalkWise && git pull --ff-only
cloud/.venv/bin/pip install -r cloud/requirements.txt
sudo systemctl restart walkwise-cloud@$USER
```

Check it:

```bash
systemctl status walkwise-cloud@$USER --no-pager
journalctl -u walkwise-cloud@$USER -n 30 --no-pager     # last log lines
```

Run only one copy at a time: stop the service before starting the application by hand.

## Connect the laptop without opening port 1883

An SSH tunnel encrypts the connection. Leave this running on the laptop:

```powershell
ssh -N -L 18830:127.0.0.1:1883 <user>@<VM IP>
```

Then set `WALKWISE_MQTT_USER`, `WALKWISE_MQTT_PASS` and `WALKWISE_MQTT_PORT=18830`, and run
the laptop program with `--mqtt-host 127.0.0.1`. The Feather cannot use a tunnel.

## Dashboard

The dashboard has no login yet, so it is only reachable from the VM itself. To open it on a
laptop, keep this running and go to <http://localhost:8000>:

```powershell
ssh -N -L 8000:127.0.0.1:8000 <user>@<VM IP>
```

**Do not open port 8000 in the firewall.** A public address needs HTTPS and a login first.

| Address | Content |
|---|---|
| `/api/live` | Signal, countdown, who is online, current alerts |
| `/api/stream` | The same, pushed to the browser (Server-Sent Events) |
| `/api/history?period=week&date=2026-12-25` | Totals and averages of Crossing 1, for the `day`, `week`, `month` or `year` that contains `date` (default: today). `data`: `real`, `test` (real + simulator) or `demo` |
| `/api/sites/stream` | Live state of every crossing |
| `/api/insights?site=crossing1&start=2026-12-01&end=2026-12-31` | Numbers for the Analytics page |
| `/api/records?start=2026-12-01&end=2026-12-31` | Single crossings. Optional: `site`, `kind` (`real`, `camera`, `offline`, `test`, `all`) |
| `/api/health` | Is the application working? |
| `/docs` | Automatic API documentation |

| Page | Content |
|---|---|
| Live Status | Current signal, countdown, equipment and today's crossings. A part is "Offline" when no heartbeat arrived in time. If this program cannot reach the MQTT broker, every part of Crossing 1 becomes "Offline"; its log must show "Connected" |
| Analytics | Cards and charts of one crossing, or both compared, for a day, week, month or chosen dates |
| Crossing Records | Every crossing with its times and slowest speed |

**Crossing 2 is simulated**: 10 invented records (Analytics, Crossing Records) and, separately, an
invented day for Live Status with 1 to 3 minutes between crossings (`quiet_time`) and
fixed totals (`DEMO_TODAY`). Both are in
`app/sites.py` and are never written to the SQLite file. The pages do not mark them as
simulated, so say so when you show them. `app/sites.py` explains how to connect a real second crossing.

Averages leave out `fallback` crossings: nobody is measured while the camera is offline. Test
crossings (any mode except `camera` and `fallback`) are not shown on any page; use
`/api/records` with `kind=test` to see them.

To change the page you need Node.js 22 on a laptop. The VM does not need it: the built page
in `static/` is committed.

```powershell
cd cloud\dashboard
npm install
npm run dev        # live preview; needs the Python app running on this laptop
npm run build      # updates ../static - commit it together with your change
```

## Settings

Copy `.env.example` to `.env`. Real environment variables win over the file.

| Name | Meaning |
|---|---|
| `CLOUD_MQTT_HOST`, `CLOUD_MQTT_PORT` | Broker address |
| `CLOUD_MQTT_USER`, `CLOUD_MQTT_PASS` | The read-only `dashboard` account |
| `CLOUD_MQTT_CLIENT_ID` | Must be different for every running copy |
| `CLOUD_MQTT_TOPIC` | What to subscribe to |
| `CLOUD_DB_PATH` | SQLite file |
| `CLOUD_RETENTION_DAYS` | How long signal and status rows are kept |
| `CLOUD_HTTP_HOST`, `CLOUD_HTTP_PORT` | Where the dashboard listens. Keep `127.0.0.1` |
| `CLOUD_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |

## MQTT messages

The message formats belong to `edge/` and `firmware/`; see `../broker/README.md`.

| Topic (`walkwise/crossing1/...`) | What is stored |
|---|---|
| `event` | Every crossing, once |
| `signal` | When the lights or the mode change; otherwise once per minute that the laptop is online |
| `controller/status` | Every change |
| `device/status` | Every change, plus one sample per minute |

- A crossing is checked **before** it is saved. If it is broken or impossible it goes to
  `rejected_events` with the reason, never to `crossing_events`. Rejected are: missing or wrong
  fields; negative numbers; a speed or green time of 0; speeds above 5 m/s; a wait above 300 s or
  a crossing above 120 s; a time more than 5 minutes ahead or 7 days old; nobody counted while
  the camera works; numbers that contradict each other (total, number of speeds, slowest speed).
- Nobody counted is normal in `fallback` mode, because the camera is off: those are saved.
- Other broken messages are logged and skipped.
- A crossing is confirmed to the broker only after it is saved. If this program restarts,
  the broker keeps new crossings and delivers them afterwards.
- `{"online": true}` is a stored message and can be old. The laptop therefore counts as
  online only if a signal arrived in the last 5 s, and the Feather only if a status arrived
  in the last 15 s. The laptop reports the camera, so the camera is also offline when the laptop is.

## Database

| Table | Content | Kept |
|---|---|---|
| `crossing_events` | One row per crossing | Forever |
| `signal_changes` | Light changes | `CLOUD_RETENTION_DAYS` |
| `status_log` | Laptop and Feather status | `CLOUD_RETENTION_DAYS` |
| `rejected_events` | Crossings that failed the checks, and why | `CLOUD_RETENTION_DAYS` |

- Times are UTC. Malaysia time is UTC+8.
- `crossing` restarts at 1 whenever the laptop program restarts, so duplicates are found by
  `crossing_id` + `ts`.
- `mode = 'simulator'` and `mode = 'video'` (a recorded video) mark test data. Leave them out of
  real statistics.

## Tests

No broker or hardware needed:

```powershell
cd cloud
.venv\Scripts\python.exe -m unittest
```

`tests/test_edge_contract.py` runs the real laptop code and checks that the cloud accepts
its messages. It needs OpenCV and NumPy, so it is skipped on the VM (`OK (skipped=1)`). To
run it, use a laptop with the laptop AI's environment:

```powershell
cd cloud
..\walkwise-env\Scripts\python.exe -m unittest tests.test_edge_contract
```

## Security

- Passwords belong only in `.env`, which Git ignores. This repository is public: if a
  password is ever pushed, change it immediately.
- MQTT does not use TLS yet, so messages and MQTT passwords from the laptop and the Feather
  are not encrypted on the network. This is a known limitation of the demonstration.
