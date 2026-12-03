"""High-CO2 alerts.

The state machine fires once when CO2 reaches the threshold, stays quiet while
it remains high, and optionally sends a recovery note once the reading falls
to ``threshold - hysteresis`` (or just below the threshold when hysteresis is
0). A new high alert cannot fire until the cooldown has elapsed. Delivery is
separate so the sensor loop never waits on the network.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from airpi.config import AlertsConfig
from airpi.units import c_to_f

log = logging.getLogger(__name__)

HIGH = "high"
RECOVERED = "recovered"
TEST = "test"

PostFn = Callable[[str, bytes, dict[str, str]], None]


@dataclass(frozen=True)
class AlertEvent:
    kind: str
    co2_ppm: int | None
    temp_c: float | None
    humidity_pct: float | None
    status: str
    threshold_ppm: int
    timestamp: float
    unit: str

    @property
    def temp_f(self) -> float | None:
        if self.temp_c is None:
            return None
        return c_to_f(self.temp_c)

    def temperature_text(self) -> str:
        if self.temp_c is None:
            return "—"
        if self.unit.upper() == "F":
            return f"{self.temp_f:.1f}°F"
        return f"{self.temp_c:.1f}°C"

    def humidity_text(self) -> str:
        if self.humidity_pct is None:
            return "—"
        return f"{self.humidity_pct:.0f}%"

    def co2_text(self) -> str:
        if self.co2_ppm is None:
            return "—"
        return f"{self.co2_ppm} ppm"

    def summary(self) -> str:
        if self.kind == TEST:
            base = "Test alert from AirPi."
        elif self.kind == RECOVERED:
            base = f"CO₂ is back down to {self.co2_text()} ({self.status})."
        else:
            base = f"CO₂ is {self.co2_text()} ({self.status}). Threshold {self.threshold_ppm} ppm."
        return f"{base} Temperature {self.temperature_text()}, humidity {self.humidity_text()}."

    def iso_timestamp(self) -> str:
        return datetime.fromtimestamp(self.timestamp, timezone.utc).isoformat(timespec="seconds")


class AlertMachine:
    def __init__(self) -> None:
        self.threshold = 1200
        self.hysteresis = 100
        self.cooldown_s = 900
        self.notify_recovery = True
        self.enabled = False
        self.state = "clear"
        self.last_alert_ts: float | None = None

    def configure(self, alerts: AlertsConfig) -> None:
        self.threshold = int(alerts.threshold_ppm)
        self.hysteresis = int(alerts.hysteresis_ppm)
        self.cooldown_s = int(alerts.cooldown_s)
        self.notify_recovery = bool(alerts.notify_recovery)
        self.enabled = bool(alerts.enabled)

    def feed(self, ppm: float, timestamp: float) -> list[str]:
        if not self.enabled:
            return []
        if self.state == "clear":
            if ppm >= self.threshold and self._cooled(timestamp):
                self.state = "active"
                self.last_alert_ts = timestamp
                return [HIGH]
            return []
        if self._recovered(ppm):
            self.state = "clear"
            if self.notify_recovery:
                return [RECOVERED]
        return []

    def _cooled(self, timestamp: float) -> bool:
        if self.last_alert_ts is None:
            return True
        return (timestamp - self.last_alert_ts) >= self.cooldown_s

    def _recovered(self, ppm: float) -> bool:
        if self.hysteresis <= 0:
            return ppm < self.threshold
        return ppm <= (self.threshold - self.hysteresis)


def discord_payload(event: AlertEvent) -> dict:
    color = {"high": 0xF87171, "recovered": 0x34D399, "test": 0x60A5FA}.get(event.kind, 0x94A3B8)
    title = {"high": "CO₂ is high", "recovered": "CO₂ recovered", "test": "AirPi test alert"}.get(
        event.kind, "AirPi"
    )
    return {
        "username": "AirPi",
        "embeds": [
            {
                "title": title,
                "description": event.summary(),
                "color": color,
                "fields": [
                    {"name": "CO₂", "value": event.co2_text(), "inline": True},
                    {"name": "Temperature", "value": event.temperature_text(), "inline": True},
                    {"name": "Humidity", "value": event.humidity_text(), "inline": True},
                    {"name": "Status", "value": event.status, "inline": True},
                ],
                "timestamp": event.iso_timestamp(),
            }
        ],
    }


def ntfy_payload(event: AlertEvent, topic: str) -> dict:
    priority = 4 if event.kind == HIGH else 3
    tags = {"high": ["warning"], "recovered": ["white_check_mark"], "test": ["bell"]}.get(event.kind, ["bell"])
    title = {"high": "AirPi · CO₂ high", "recovered": "AirPi · CO₂ recovered", "test": "AirPi · test"}.get(
        event.kind, "AirPi"
    )
    return {
        "topic": topic,
        "title": title,
        "message": event.summary(),
        "priority": priority,
        "tags": tags,
    }


def webhook_payload(event: AlertEvent) -> dict:
    names = {HIGH: "co2_high", RECOVERED: "co2_recovered", TEST: "test"}
    return {
        "event": names.get(event.kind, event.kind),
        "co2_ppm": event.co2_ppm,
        "temp_c": None if event.temp_c is None else round(event.temp_c, 2),
        "temp_f": None if event.temp_f is None else round(event.temp_f, 2),
        "humidity_pct": None if event.humidity_pct is None else round(event.humidity_pct, 1),
        "status": event.status,
        "threshold_ppm": event.threshold_ppm,
        "timestamp": event.iso_timestamp(),
    }


def deliver(event: AlertEvent, alerts: AlertsConfig, post: PostFn | None = None) -> list[dict]:
    """Send ``event`` to every enabled channel. Returns one result per channel."""
    sender = post or _post
    results: list[dict] = []
    if alerts.discord.enabled:
        results.append(_send_json(sender, "discord", alerts.discord.webhook_url, discord_payload(event), {}))
    if alerts.ntfy.enabled:
        headers = {}
        token = alerts.ntfy.token.strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        url = alerts.ntfy.server.rstrip("/") + "/"
        results.append(_send_json(sender, "ntfy", url, ntfy_payload(event, alerts.ntfy.topic.strip()), headers))
    if alerts.webhook.enabled:
        results.append(_send_json(sender, "webhook", alerts.webhook.url, webhook_payload(event), {}))
    if not results:
        results.append({"channel": "none", "ok": False, "error": "No alert channel is enabled."})
    return results


def _send_json(post: PostFn, channel: str, url: str, payload: dict, headers: dict[str, str]) -> dict:
    target = url.strip()
    if not target:
        return {"channel": channel, "ok": False, "error": f"{channel} URL is empty."}
    body = json.dumps(payload).encode("utf-8")
    request_headers = {"Content-Type": "application/json", "User-Agent": "airpi/1.0", **headers}
    try:
        post(target, body, request_headers)
    except Exception as exc:  # network errors stay per-channel
        log.warning("Alert delivery to %s failed: %s", channel, exc.__class__.__name__)
        return {"channel": channel, "ok": False, "error": str(exc)}
    return {"channel": channel, "ok": True}


def _post(url: str, body: bytes, headers: dict[str, str]) -> None:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5.0) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:180]
        raise RuntimeError(f"HTTP {exc.code} {detail}".strip()) from exc


class AlertCenter:
    """Wires the state machine to delivery without blocking the caller."""

    def __init__(self, alerts: AlertsConfig, post: PostFn | None = None):
        self.alerts = alerts
        self.machine = AlertMachine()
        self.machine.configure(alerts)
        self._post = post
        self._unit = "F"
        self._lock = threading.Lock()

    def configure(self, alerts: AlertsConfig, unit: str) -> None:
        with self._lock:
            self.alerts = alerts
            self._unit = unit.upper()
            self.machine.configure(alerts)

    def on_reading(
        self,
        *,
        co2_ppm: int,
        temp_c: float,
        humidity_pct: float,
        status: str,
        timestamp: float,
    ) -> list[str]:
        with self._lock:
            kinds = self.machine.feed(co2_ppm, timestamp)
            alerts = self.alerts
            unit = self._unit
        for kind in kinds:
            event = AlertEvent(kind, co2_ppm, temp_c, humidity_pct, status, alerts.threshold_ppm, timestamp, unit)
            self._deliver_async(event, alerts)
        return kinds

    def send_test(
        self,
        *,
        co2_ppm: int | None,
        temp_c: float | None,
        humidity_pct: float | None,
        status: str,
        timestamp: float,
    ) -> list[dict]:
        with self._lock:
            alerts = self.alerts
            unit = self._unit
        event = AlertEvent(TEST, co2_ppm, temp_c, humidity_pct, status, alerts.threshold_ppm, timestamp, unit)
        return deliver(event, alerts, self._post)

    def _deliver_async(self, event: AlertEvent, alerts: AlertsConfig) -> None:
        def run() -> None:
            deliver(event, alerts, self._post)

        threading.Thread(target=run, name="airpi-alert", daemon=True).start()
