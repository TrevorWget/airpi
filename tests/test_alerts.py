import json

from airpi.alerts import (
    HIGH,
    RECOVERED,
    TEST,
    AlertCenter,
    AlertEvent,
    AlertMachine,
    deliver,
    discord_payload,
    ntfy_payload,
    webhook_payload,
)
from airpi.config import AlertsConfig, DiscordConfig, NtfyConfig, WebhookConfig


def machine(**kwargs) -> AlertMachine:
    alerts = AlertsConfig(enabled=True, threshold_ppm=1200, hysteresis_ppm=100, cooldown_s=600, notify_recovery=True)
    for key, value in kwargs.items():
        alerts = _replace_alerts(alerts, key, value)
    engine = AlertMachine()
    engine.configure(alerts)
    return engine


def _replace_alerts(alerts: AlertsConfig, key: str, value):
    from dataclasses import replace

    return replace(alerts, **{key: value})


def test_threshold_hysteresis_and_cooldown():
    engine = machine()
    assert engine.feed(1100, 0) == []
    assert engine.feed(1200, 10) == [HIGH]
    assert engine.feed(1800, 20) == []
    assert engine.feed(1101, 30) == []
    assert engine.feed(1100, 40) == [RECOVERED]
    assert engine.feed(1400, 50) == []
    assert engine.feed(1400, 700) == [HIGH]


def test_zero_hysteresis_recovers_below_the_threshold():
    engine = machine(hysteresis_ppm=0, cooldown_s=100)
    assert engine.feed(1200, 0) == [HIGH]
    assert engine.feed(1200, 10) == []
    assert engine.feed(1199, 20) == [RECOVERED]
    assert engine.feed(1300, 30) == []
    assert engine.feed(1300, 200) == [HIGH]


def test_disabled_machine_stays_quiet():
    engine = machine(enabled=False)
    assert engine.feed(2000, 0) == []
    assert engine.state == "clear"


def test_payloads_for_each_channel():
    event = AlertEvent(HIGH, 1480, 23.4, 41.2, "poor", 1200, 1_700_000_000, "F")
    discord = discord_payload(event)
    assert discord["embeds"][0]["color"] == 0xF87171
    assert "1480 ppm" in discord["embeds"][0]["description"]
    assert discord["embeds"][0]["fields"][1]["value"].endswith("°F")

    ntfy = ntfy_payload(event, "desk")
    assert ntfy["topic"] == "desk"
    assert ntfy["priority"] == 4
    assert "warning" in ntfy["tags"]

    hook = webhook_payload(event)
    assert hook["event"] == "co2_high"
    assert hook["co2_ppm"] == 1480
    assert hook["temp_c"] == 23.4
    assert hook["status"] == "poor"
    assert hook["threshold_ppm"] == 1200
    assert hook["timestamp"].endswith("+00:00")

    recovered = discord_payload(AlertEvent(RECOVERED, 1000, 22.0, 40.0, "moderate", 1200, 10, "C"))
    assert recovered["embeds"][0]["color"] == 0x34D399
    test = ntfy_payload(AlertEvent(TEST, None, None, None, "unknown", 1200, 10, "F"), "desk")
    assert test["priority"] == 3


def test_deliver_posts_enabled_channels_only():
    sent = []

    def post(url, body, headers):
        sent.append((url, json.loads(body), headers))

    alerts = AlertsConfig(
        discord=DiscordConfig(enabled=True, webhook_url="https://discord.example/hook"),
        ntfy=NtfyConfig(enabled=True, server="https://ntfy.example", topic="desk", token="secret"),
        webhook=WebhookConfig(enabled=False, url="https://unused.example"),
    )
    event = AlertEvent(TEST, 900, 21.0, 40.0, "moderate", 1200, 20, "F")
    results = deliver(event, alerts, post)
    assert [item["channel"] for item in results] == ["discord", "ntfy"]
    assert all(item["ok"] for item in results)
    assert sent[0][0] == "https://discord.example/hook"
    assert sent[0][1]["embeds"][0]["title"] == "AirPi test alert"
    assert sent[1][0] == "https://ntfy.example/"
    assert sent[1][1]["topic"] == "desk"
    assert sent[1][2]["Authorization"] == "Bearer secret"


def test_no_channel_is_a_clear_failure():
    results = deliver(
        AlertEvent(TEST, None, None, None, "unknown", 1200, 1, "F"),
        AlertsConfig(),
        lambda *_args: None,
    )
    assert results[0]["ok"] is False
    assert results[0]["channel"] == "none"


def test_center_uses_the_configured_unit():
    center = AlertCenter(AlertsConfig(enabled=True, threshold_ppm=1000, hysteresis_ppm=50, cooldown_s=0))
    center.configure(center.alerts, "C")
    kinds = center.on_reading(co2_ppm=1100, temp_c=20, humidity_pct=30, status="poor", timestamp=5)
    assert kinds == [HIGH]
