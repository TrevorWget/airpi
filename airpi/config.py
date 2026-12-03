"""TOML configuration.

The file is the source of truth. The web UI rewrites it, keeping the same keys
and a short comment on each section. Unknown keys are ignored so a newer file
still loads on this version.
"""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any


class ConfigError(Exception):
    def __init__(self, errors: list[dict[str, str]]):
        self.errors = errors
        super().__init__("; ".join(item["message"] for item in errors))


@dataclass(frozen=True)
class DeviceConfig:
    name: str = "AirPi"
    id: str = "desk"
    web_host: str = "0.0.0.0"
    web_port: int = 8741


@dataclass(frozen=True)
class DisplayConfig:
    rotation: int = 90
    brightness: float = 0.9
    spi_port: int = 0
    cs: int = 1
    dc: int = 9
    backlight_pin: int = 19
    spi_speed_hz: int = 40_000_000
    offset_left: int = 0
    offset_top: int = 0
    invert: bool = True


@dataclass(frozen=True)
class SensorConfig:
    i2c_bus: int = 1
    address: int = 0x62
    interval_s: float = 5.0
    temperature_offset_c: float = 0.0
    altitude_m: int = 0
    pressure_hpa: int = 0
    asc_enabled: bool = False


@dataclass(frozen=True)
class EncoderConfig:
    i2c_bus: int = 1
    address: int = 0x0F
    counts_per_step: int = 1
    invert: bool = False
    led_brightness: float = 0.45


@dataclass(frozen=True)
class UnitsConfig:
    temperature: str = "F"


@dataclass(frozen=True)
class BandsConfig:
    good_below_ppm: int = 800
    moderate_below_ppm: int = 1200


@dataclass(frozen=True)
class StorageConfig:
    path: str = "~/.local/share/airpi/readings.sqlite"
    raw_retention_days: int = 7
    rollup_retention_days: int = 365


@dataclass(frozen=True)
class NightConfig:
    enabled: bool = False
    start: str = "22:00"
    end: str = "07:00"
    fade_minutes: int = 15
    lcd_brightness: float = 0.06
    led_brightness: float = 0.04


@dataclass(frozen=True)
class MqttConfig:
    enabled: bool = False
    host: str = "localhost"
    port: int = 1883
    username: str = ""
    password: str = ""
    topic_prefix: str = "airpi"
    discovery_prefix: str = "homeassistant"


@dataclass(frozen=True)
class DiscordConfig:
    enabled: bool = False
    webhook_url: str = ""


@dataclass(frozen=True)
class NtfyConfig:
    enabled: bool = False
    server: str = "https://ntfy.sh"
    topic: str = ""
    token: str = ""


@dataclass(frozen=True)
class WebhookConfig:
    enabled: bool = False
    url: str = ""


@dataclass(frozen=True)
class AlertsConfig:
    enabled: bool = False
    threshold_ppm: int = 1200
    hysteresis_ppm: int = 100
    cooldown_s: int = 900
    notify_recovery: bool = True
    discord: DiscordConfig = field(default_factory=DiscordConfig)
    ntfy: NtfyConfig = field(default_factory=NtfyConfig)
    webhook: WebhookConfig = field(default_factory=WebhookConfig)


@dataclass(frozen=True)
class Config:
    device: DeviceConfig = field(default_factory=DeviceConfig)
    display: DisplayConfig = field(default_factory=DisplayConfig)
    sensor: SensorConfig = field(default_factory=SensorConfig)
    encoder: EncoderConfig = field(default_factory=EncoderConfig)
    units: UnitsConfig = field(default_factory=UnitsConfig)
    bands: BandsConfig = field(default_factory=BandsConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    night: NightConfig = field(default_factory=NightConfig)
    mqtt: MqttConfig = field(default_factory=MqttConfig)
    alerts: AlertsConfig = field(default_factory=AlertsConfig)


_SECTION_COMMENTS: dict[str, str] = {
    "device": "Name shown on the panel and in Home Assistant.",
    "display": "1.54\" ST7789 on the Breakout Garden Mini SPI slot (cs 1 = BCM 7, dc 9, backlight 19). Rotation is applied by the panel driver; restart to change it.",
    "sensor": "SCD41 on I2C. Address 98 is 0x62. pressure_hpa 0 means compensate from altitude_m instead.",
    "encoder": "RGB Encoder Breakout, rotate only. Address 15 is 0x0F. One detent is one screen when counts_per_step is 1.",
    "units": "Display unit. Readings are always stored in Celsius.",
    "bands": "Good is below good_below_ppm. Moderate includes moderate_below_ppm. Above that is Poor.",
    "storage": "SQLite path. Raw rows older than raw_retention_days collapse into hourly rollups.",
    "night": "Local time. Overnight ranges such as 22:00 to 07:00 are supported. Brightness eases across fade_minutes at each end.",
    "mqtt": "Home Assistant MQTT discovery. Leave enabled false until the broker is set.",
    "alerts": "High-CO2 notifications. Threshold is the level that fires; recovery waits until threshold minus hysteresis.",
}

_KEY_COMMENTS: dict[tuple[str, str], str] = {
    ("sensor", "temperature_offset_c"): "Degrees C subtracted by the sensor. Positive if the Pi/LCD makes it read high.",
    ("sensor", "asc_enabled"): "Automatic self-calibration. Leave false unless the room regularly returns to outdoor air.",
    ("sensor", "pressure_hpa"): "Ambient pressure override. 0 uses altitude.",
    ("night", "lcd_brightness"): "Backlight during full night, 0 (off) to 1.",
    ("night", "led_brightness"): "Encoder LED during full night, 0 (off) to 1.",
    ("display", "brightness"): "Daytime backlight, 0 to 1.",
    ("encoder", "led_brightness"): "Daytime encoder LED, 0 to 1.",
    ("alerts", "cooldown_s"): "Minimum seconds between high-CO2 alerts.",
}


def default_config() -> Config:
    return Config()


def storage_file(config: Config) -> Path:
    raw = (config.storage.path or "").strip() or StorageConfig().path
    return Path(raw).expanduser()


def config_to_dict(config: Config) -> dict[str, Any]:
    return asdict(config)


def config_from_dict(data: dict[str, Any]) -> Config:
    merged = config_to_dict(default_config())
    _merge(merged, data or {}, "")
    return _build(merged)


def merge_config(base: Config, patch: dict[str, Any]) -> Config:
    merged = config_to_dict(base)
    _merge(merged, patch or {}, "")
    return _build(merged)


def _merge(dst: dict[str, Any], src: Any, path: str) -> None:
    if not isinstance(src, dict):
        raise ConfigError([{"field": path or "config", "message": "Settings must be an object."}])
    errors: list[dict[str, str]] = []
    for key, value in src.items():
        field_path = f"{path}.{key}" if path else key
        if key not in dst:
            continue
        current = dst[key]
        if isinstance(current, dict):
            if not isinstance(value, dict):
                errors.append({"field": field_path, "message": "Expected a group of settings."})
                continue
            try:
                _merge(current, value, field_path)
            except ConfigError as exc:
                errors.extend(exc.errors)
            continue
        try:
            dst[key] = _coerce(value, current, field_path)
        except ConfigError as exc:
            errors.extend(exc.errors)
    if errors and path == "":
        raise ConfigError(errors)
    if errors:
        raise ConfigError(errors)


def _coerce(value: Any, example: Any, path: str) -> Any:
    if isinstance(example, bool):
        if isinstance(value, bool):
            return value
        raise ConfigError([{"field": path, "message": "Expected true or false."}])
    if isinstance(example, int):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError([{"field": path, "message": "Expected an integer."}])
        if isinstance(value, float) and not value.is_integer():
            raise ConfigError([{"field": path, "message": "Expected an integer."}])
        return int(value)
    if isinstance(example, float):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError([{"field": path, "message": "Expected a number."}])
        return float(value)
    if isinstance(example, str):
        if not isinstance(value, str):
            raise ConfigError([{"field": path, "message": "Expected text."}])
        return value
    raise ConfigError([{"field": path, "message": "Unsupported value."}])


def _build(data: dict[str, Any]) -> Config:
    alerts = data["alerts"]
    return Config(
        device=DeviceConfig(**data["device"]),
        display=DisplayConfig(**data["display"]),
        sensor=SensorConfig(**data["sensor"]),
        encoder=EncoderConfig(**data["encoder"]),
        units=UnitsConfig(**data["units"]),
        bands=BandsConfig(**data["bands"]),
        storage=StorageConfig(**data["storage"]),
        night=NightConfig(**data["night"]),
        mqtt=MqttConfig(**data["mqtt"]),
        alerts=AlertsConfig(
            enabled=alerts["enabled"],
            threshold_ppm=alerts["threshold_ppm"],
            hysteresis_ppm=alerts["hysteresis_ppm"],
            cooldown_s=alerts["cooldown_s"],
            notify_recovery=alerts["notify_recovery"],
            discord=DiscordConfig(**alerts["discord"]),
            ntfy=NtfyConfig(**alerts["ntfy"]),
            webhook=WebhookConfig(**alerts["webhook"]),
        ),
    )


def validate(config: Config) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []

    def err(field_name: str, message: str) -> None:
        errors.append({"field": field_name, "message": message})

    if not config.device.name.strip():
        err("device.name", "Give the monitor a name.")
    elif len(config.device.name.strip()) > 40:
        err("device.name", "Name must be 40 characters or fewer.")
    slug = sanitize_id(config.device.id)
    if not slug or len(slug) > 32:
        err("device.id", "Use 1–32 letters, numbers, dashes, or underscores.")
    if not config.device.web_host.strip():
        err("device.web_host", "Web host is required.")
    if not 1 <= config.device.web_port <= 65535:
        err("device.web_port", "Web port must be between 1 and 65535.")

    if config.display.rotation not in (0, 90, 180, 270):
        err("display.rotation", "Rotation must be 0, 90, 180, or 270.")
    if not 0.0 <= config.display.brightness <= 1.0:
        err("display.brightness", "Backlight must be between 0 and 1.")
    if not 1_000_000 <= config.display.spi_speed_hz <= 80_000_000:
        err("display.spi_speed_hz", "SPI speed must be between 1 and 80 MHz.")
    if config.display.cs not in (0, 1):
        err("display.cs", "Chip select must be 0 or 1.")
    if not 0 <= config.display.offset_left <= 80 or not 0 <= config.display.offset_top <= 160:
        err("display.offset_top", "Display offsets are out of range.")

    if not 5.0 <= config.sensor.interval_s <= 300.0:
        err("sensor.interval_s", "Sensor interval must be between 5 and 300 seconds.")
    if not -20.0 <= config.sensor.temperature_offset_c <= 20.0:
        err("sensor.temperature_offset_c", "Temperature offset must be between -20 and 20 °C.")
    if not -500 <= config.sensor.altitude_m <= 8000:
        err("sensor.altitude_m", "Altitude must be between -500 and 8000 metres.")
    if config.sensor.pressure_hpa != 0 and not 700 <= config.sensor.pressure_hpa <= 1200:
        err("sensor.pressure_hpa", "Pressure must be 0 or between 700 and 1200 hPa.")
    if not 1 <= config.sensor.address <= 127:
        err("sensor.address", "Sensor address must be a 7-bit I2C address.")

    if not 1 <= config.encoder.counts_per_step <= 16:
        err("encoder.counts_per_step", "Counts per step must be between 1 and 16.")
    if not 0.0 <= config.encoder.led_brightness <= 1.0:
        err("encoder.led_brightness", "LED brightness must be between 0 and 1.")
    if not 1 <= config.encoder.address <= 127:
        err("encoder.address", "Encoder address must be a 7-bit I2C address.")

    unit = config.units.temperature.upper()
    if unit not in ("F", "C"):
        err("units.temperature", "Temperature unit must be F or C.")

    good = config.bands.good_below_ppm
    moderate = config.bands.moderate_below_ppm
    if not 350 <= good < moderate <= 5000:
        err("bands.good_below_ppm", "Good threshold must be below the moderate threshold, between 350 and 5000 ppm.")

    if config.storage.raw_retention_days < 1 or config.storage.rollup_retention_days < config.storage.raw_retention_days:
        err("storage.raw_retention_days", "Keep at least 1 day of raw readings, and keep rollups at least that long.")
    if config.storage.rollup_retention_days > 3650:
        err("storage.rollup_retention_days", "Rollup retention must be 3650 days or fewer.")

    from airpi.night import parse_hhmm

    try:
        start = parse_hhmm(config.night.start)
        end = parse_hhmm(config.night.end)
    except ValueError:
        err("night.start", "Night times must be HH:MM, 24-hour.")
        start = end = None
    if start is not None and end is not None and start == end:
        err("night.end", "Night start and end must differ.")
    if not 0 <= config.night.fade_minutes <= 120:
        err("night.fade_minutes", "Fade must be between 0 and 120 minutes.")
    if not 0.0 <= config.night.lcd_brightness <= 1.0:
        err("night.lcd_brightness", "Night backlight must be between 0 and 1.")
    if not 0.0 <= config.night.led_brightness <= 1.0:
        err("night.led_brightness", "Night LED brightness must be between 0 and 1.")

    if config.mqtt.enabled:
        if not config.mqtt.host.strip():
            err("mqtt.host", "MQTT host is required when MQTT is enabled.")
        if not 1 <= config.mqtt.port <= 65535:
            err("mqtt.port", "MQTT port must be between 1 and 65535.")
    if not config.mqtt.topic_prefix.strip() or not config.mqtt.discovery_prefix.strip():
        err("mqtt.topic_prefix", "MQTT topic prefixes cannot be empty.")

    threshold = config.alerts.threshold_ppm
    if not 400 <= threshold <= 5000:
        err("alerts.threshold_ppm", "Alert threshold must be between 400 and 5000 ppm.")
    if not 0 <= config.alerts.hysteresis_ppm < max(threshold, 1):
        err("alerts.hysteresis_ppm", "Hysteresis must be zero or more and lower than the threshold.")
    if not 0 <= config.alerts.cooldown_s <= 86_400:
        err("alerts.cooldown_s", "Cooldown must be between 0 and 86400 seconds.")

    if config.alerts.discord.enabled and not _http_url(config.alerts.discord.webhook_url):
        err("alerts.discord.webhook_url", "Discord webhook must be an http(s) URL.")
    if config.alerts.ntfy.enabled:
        if not _http_url(config.alerts.ntfy.server):
            err("alerts.ntfy.server", "ntfy server must be an http(s) URL.")
        if not config.alerts.ntfy.topic.strip():
            err("alerts.ntfy.topic", "ntfy topic is required.")
    if config.alerts.webhook.enabled and not _http_url(config.alerts.webhook.url):
        err("alerts.webhook.url", "Webhook must be an http(s) URL.")
    return errors


def ensure_valid(config: Config) -> Config:
    errors = validate(config)
    if errors:
        raise ConfigError(errors)
    # Normalise the device id and temperature unit so the rest of the app
    # can treat them as canonical.
    from dataclasses import replace

    return replace(
        config,
        device=replace(config.device, name=config.device.name.strip(), id=sanitize_id(config.device.id)),
        units=replace(config.units, temperature=config.units.temperature.upper()),
    )


def sanitize_id(value: str) -> str:
    import re

    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", value.strip().lower()).strip("_")
    return cleaned


def _http_url(value: str) -> bool:
    text = value.strip().lower()
    return text.startswith("http://") or text.startswith("https://")


def load_config(path: Path) -> Config:
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    return ensure_valid(config_from_dict(data))


def save_config(path: Path, config: Config) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = render_toml(config)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def render_toml(config: Config) -> str:
    lines = [
        "# AirPi configuration.",
        "# The web UI rewrites this file. Values here are what the monitor is using.",
        "",
    ]
    data = config_to_dict(config)
    for section, values in data.items():
        comment = _SECTION_COMMENTS.get(section)
        if comment:
            lines.append(f"# {comment}")
        lines.append(f"[{section}]")
        _emit_table(lines, section, values, prefix="")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _emit_table(lines: list[str], section: str, values: dict[str, Any], prefix: str) -> None:
    scalars: list[tuple[str, Any]] = []
    tables: list[tuple[str, dict[str, Any]]] = []
    for key, value in values.items():
        if isinstance(value, dict):
            tables.append((key, value))
        else:
            scalars.append((key, value))
    for key, value in scalars:
        note = None if prefix else _KEY_COMMENTS.get((section, key))
        if note:
            lines.append(f"# {note}")
        lines.append(f"{key} = {_toml_value(value)}")
    for key, value in tables:
        lines.append("")
        lines.append(f"[{section}.{key}]" if not prefix else f"[{prefix}.{key}]")
        _emit_table(lines, section, value, prefix=f"{section}.{key}")


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        text = f"{value:.4f}".rstrip("0").rstrip(".")
        if "." not in text:
            text += ".0"
        return text
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    raise TypeError(f"Cannot write {value!r} to TOML")


def public_config(config: Config) -> dict[str, Any]:
    """Config for the settings API. Secrets stay so the form can round-trip,
    which is acceptable on an unauthenticated LAN device. Callers that log
    this should still drop passwords themselves.
    """
    return config_to_dict(config)


def dataclass_field_names() -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for item in fields(Config):
        mapping[item.name] = [sub.name for sub in fields(item.type)]  # type: ignore[arg-type]
    return mapping
