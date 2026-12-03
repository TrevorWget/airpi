"""Process-wide objects shared by the sensor loop, the panel, and the web UI."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path

from airpi.alerts import AlertCenter
from airpi.config import Config
from airpi.hardware.base import Reading
from airpi.mqtt_ha import MqttBridge
from airpi.nav import Navigator
from airpi.storage import Store


@dataclass
class Runtime:
    config: Config
    config_path: Path | None
    store: Store
    sensor: object
    display: object
    encoder: object
    nav: Navigator
    alerts: AlertCenter
    mqtt: MqttBridge
    simulate: bool
    started_mono: float
    lock: threading.Lock = field(default_factory=threading.Lock)
    latest: Reading | None = None
    last_error: str | None = None
    stop: threading.Event = field(default_factory=threading.Event)
    ip_cache: tuple[float, str] = (0.0, "")
