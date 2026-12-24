"""Settings, read from environment variables or cloud/.env (see .env.example).

On the VM, systemd supplies the variables. On a laptop they come from cloud/.env.
Real environment variables win over the file. The names start with CLOUD_ so they never
mix with the laptop controller's WALKWISE_MQTT_... variables.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

CLOUD_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_user: str = ""
    mqtt_pass: str = field(default="", repr=False)  # never shown when settings are printed
    mqtt_client_id: str = "walkwise-cloud-dev"
    mqtt_topic: str = "walkwise/crossing1/#"
    db_path: Path = CLOUD_DIR / "data" / "walkwise.db"
    retention_days: int = 30
    http_host: str = "127.0.0.1"   # only this machine; see README before changing it
    http_port: int = 8000
    log_level: str = "INFO"


def read_env_file(path: Path) -> dict[str, str]:
    """Parse simple KEY=value lines. Blank lines and lines starting with # are skipped."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def load_settings(env: Optional[Mapping[str, str]] = None,
                  env_file: Path = CLOUD_DIR / ".env") -> Settings:
    values = {**read_env_file(env_file), **(os.environ if env is None else env)}
    default = Settings()

    def text(name: str, fallback: str) -> str:
        return values.get(name) or fallback

    def positive_int(name: str, fallback: int) -> int:
        raw = text(name, str(fallback))
        try:
            number = int(raw)
        except ValueError:
            number = 0
        if number <= 0:
            raise ValueError(f"{name} must be a positive whole number, not {raw!r}")
        return number

    log_level = text("CLOUD_LOG_LEVEL", default.log_level).upper()
    if log_level not in ("DEBUG", "INFO", "WARNING", "ERROR"):
        raise ValueError(f"CLOUD_LOG_LEVEL must be DEBUG, INFO, WARNING or ERROR, "
                         f"not {log_level!r}")
    return Settings(
        mqtt_host=text("CLOUD_MQTT_HOST", default.mqtt_host),
        mqtt_port=positive_int("CLOUD_MQTT_PORT", default.mqtt_port),
        mqtt_user=text("CLOUD_MQTT_USER", ""),
        mqtt_pass=text("CLOUD_MQTT_PASS", ""),
        mqtt_client_id=text("CLOUD_MQTT_CLIENT_ID", default.mqtt_client_id),
        mqtt_topic=text("CLOUD_MQTT_TOPIC", default.mqtt_topic),
        # joining with an absolute path simply gives that absolute path
        db_path=CLOUD_DIR / text("CLOUD_DB_PATH", str(default.db_path)),
        retention_days=positive_int("CLOUD_RETENTION_DAYS", default.retention_days),
        http_host=text("CLOUD_HTTP_HOST", default.http_host),
        http_port=positive_int("CLOUD_HTTP_PORT", default.http_port),
        log_level=log_level,
    )
