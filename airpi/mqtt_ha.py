"""Home Assistant MQTT discovery.

Publishing runs on paho's network thread. Sensor reads and the display never
wait on the broker. A dead broker reconnects in the background; queued
messages are capped so a long outage cannot grow without bound.
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Any, Callable

from airpi.config import Config
from airpi.units import temperature_in_unit

log = logging.getLogger(__name__)

ClientFactory = Callable[[str], Any]


def device_slug(config: Config) -> str:
    return config.device.id


def base_topic(config: Config) -> str:
    return f"{config.mqtt.topic_prefix.strip('/')}/{device_slug(config)}"


def availability_topic(config: Config) -> str:
    return f"{base_topic(config)}/availability"


def state_topic(config: Config) -> str:
    return f"{base_topic(config)}/state"


def _device(config: Config) -> dict[str, Any]:
    slug = device_slug(config)
    return {
        "identifiers": [f"airpi_{slug}"],
        "name": config.device.name,
        "model": "AirPi on Raspberry Pi Zero 2 W",
        "manufacturer": "AirPi",
        "suggested_area": "Desk",
    }


def discovery_payloads(config: Config) -> list[tuple[str, dict[str, Any]]]:
    """``(topic, payload)`` for the four Home Assistant sensors."""
    slug = device_slug(config)
    prefix = config.mqtt.discovery_prefix.strip("/")
    avail = availability_topic(config)
    state = state_topic(config)
    device = _device(config)
    unit = "°F" if config.units.temperature.upper() == "F" else "°C"
    common = {
        "state_topic": state,
        "availability_topic": avail,
        "payload_available": "online",
        "payload_not_available": "offline",
        "device": device,
    }
    sensors = [
        (
            "co2",
            "CO₂",
            {
                "device_class": "carbon_dioxide",
                "state_class": "measurement",
                "unit_of_measurement": "ppm",
                "value_template": "{{ value_json.co2 }}",
                "suggested_display_precision": 0,
            },
        ),
        (
            "temperature",
            "Temperature",
            {
                "device_class": "temperature",
                "state_class": "measurement",
                "unit_of_measurement": unit,
                "value_template": "{{ value_json.temperature }}",
                "suggested_display_precision": 1,
            },
        ),
        (
            "humidity",
            "Humidity",
            {
                "device_class": "humidity",
                "state_class": "measurement",
                "unit_of_measurement": "%",
                "value_template": "{{ value_json.humidity }}",
                "suggested_display_precision": 1,
            },
        ),
        (
            "air_quality",
            "Air quality",
            {
                "icon": "mdi:air-filter",
                "value_template": "{{ value_json.air_quality }}",
            },
        ),
    ]
    messages: list[tuple[str, dict[str, Any]]] = []
    for object_id, name, extra in sensors:
        payload = {
            "name": name,
            "unique_id": f"airpi_{slug}_{object_id}",
            "object_id": f"airpi_{slug}_{object_id}",
            **common,
            **extra,
        }
        topic = f"{prefix}/sensor/{slug}/{object_id}/config"
        messages.append((topic, payload))
    return messages


def state_payload(
    *,
    co2_ppm: int,
    temp_c: float,
    humidity_pct: float,
    status: str,
    unit: str,
) -> dict[str, Any]:
    temp = temperature_in_unit(temp_c, unit)
    return {
        "co2": int(co2_ppm),
        "temperature": round(temp, 2),
        "humidity": round(humidity_pct, 1),
        "air_quality": status,
        "temperature_c": round(temp_c, 2),
        "temperature_f": round(temperature_in_unit(temp_c, "F"), 2),
    }


class MqttBridge:
    def __init__(self, config: Config, client_factory: ClientFactory | None = None):
        self.config = config
        self._factory = client_factory or _paho_client
        self._client: Any = None
        self._connected = False
        self._lock = threading.Lock()
        self._api = 1

    def apply_config(self, config: Config) -> None:
        with self._lock:
            previous = self.config
            self.config = config
            restart = (
                previous.mqtt.enabled != config.mqtt.enabled
                or previous.mqtt.host != config.mqtt.host
                or previous.mqtt.port != config.mqtt.port
                or previous.mqtt.username != config.mqtt.username
                or previous.mqtt.password != config.mqtt.password
                or previous.device.id != config.device.id
                or previous.units.temperature != config.units.temperature
            )
        if restart:
            self.stop()
            self.start()
        elif config.mqtt.enabled and self._connected:
            self._announce()

    def start(self) -> None:
        with self._lock:
            if not self.config.mqtt.enabled:
                return
            if self._client is not None:
                return
            client_id = f"airpi-{device_slug(self.config)}"
            client, api = self._factory(client_id)
            self._api = api
            self._client = client
        client.will_set(availability_topic(self.config), "offline", qos=1, retain=True)
        username = self.config.mqtt.username.strip()
        if username:
            client.username_pw_set(username, self.config.mqtt.password)
        if hasattr(client, "reconnect_delay_set"):
            client.reconnect_delay_set(min_delay=1, max_delay=60)
        if hasattr(client, "max_queued_messages_set"):
            client.max_queued_messages_set(32)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        try:
            client.connect_async(self.config.mqtt.host, int(self.config.mqtt.port), keepalive=30)
            client.loop_start()
        except Exception:
            log.exception("MQTT start failed")
            self._client = None

    def stop(self) -> None:
        client = self._client
        self._connected = False
        if client is None:
            return
        try:
            client.publish(availability_topic(self.config), "offline", qos=1, retain=True)
        except Exception:
            log.debug("MQTT offline publish failed", exc_info=True)
        try:
            client.loop_stop()
        except Exception:
            pass
        try:
            client.disconnect()
        except Exception:
            pass
        self._client = None

    def publish_reading(
        self,
        *,
        co2_ppm: int,
        temp_c: float,
        humidity_pct: float,
        status: str,
    ) -> None:
        if not self._connected or not self.config.mqtt.enabled or self._client is None:
            return
        payload = state_payload(
            co2_ppm=co2_ppm,
            temp_c=temp_c,
            humidity_pct=humidity_pct,
            status=status,
            unit=self.config.units.temperature,
        )
        try:
            self._client.publish(state_topic(self.config), json.dumps(payload), qos=0, retain=True)
        except Exception:
            log.debug("MQTT state publish failed", exc_info=True)

    def _announce(self) -> None:
        client = self._client
        if client is None:
            return
        try:
            client.publish(availability_topic(self.config), "online", qos=1, retain=True)
            for topic, payload in discovery_payloads(self.config):
                client.publish(topic, json.dumps(payload), qos=1, retain=True)
        except Exception:
            log.debug("MQTT discovery publish failed", exc_info=True)

    def _on_connect(self, client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        code = getattr(reason_code, "value", reason_code)
        try:
            ok = int(code) == 0
        except (TypeError, ValueError):
            ok = str(code) in {"0", "Success"}
        self._connected = ok
        if ok:
            log.info("MQTT connected to %s", self.config.mqtt.host)
            self._announce()
        else:
            log.warning("MQTT connection refused (%s)", reason_code)

    def _on_disconnect(self, client: Any, userdata: Any, *args: Any) -> None:
        self._connected = False
        log.info("MQTT disconnected")


def _paho_client(client_id: str) -> tuple[Any, int]:
    import paho.mqtt.client as mqtt

    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
        )
        return client, 2
    client = mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv311)
    return client, 1
