# AirPi

A desk CO₂ monitor for a Raspberry Pi Zero 2 W and a [Pimoroni Breakout Garden Mini](https://shop.pimoroni.com/products/breakout-garden-mini-i2c-spi) (I2C + SPI). It reads a Pimoroni SCD41, draws a 240×240 dark UI on the 1.54" ST7789 LCD, and colours the RGB Encoder LED to match the air. A small web UI on the Pi shows history, exports CSV, and edits calibration, night mode, MQTT, and alerts. Nothing here needs Node, and the Pi does not build a frontend.

The encoder on this build is **rotate-only**. There is no push-button action. One detent moves one screen, and the list wraps.

![Live CO₂](docs/screens/live.png)
![Six-hour trend](docs/screens/trend-6h.png)
![24-hour stats](docs/screens/stats.png)
![Status](docs/screens/status.png)

Those are the native 240×240 frames.

## What you plug in

Breakout Garden Mini, solderless, on a Pi Zero 2 WH:

| Part | Slot | Notes |
| --- | --- | --- |
| 1.54" SPI Colour Square LCD (ST7789V, 240×240) | The only SPI slot | `port=0`, chip-select `1` (BCM 7), D/C BCM 9, backlight BCM 19 |
| SCD41 CO₂ / temperature / humidity | I2C, address `0x62` | Put this in the I2C slot **farthest from the Pi processor and the LCD**. Both of those run warm, and the sensor will otherwise read high. |
| RGB Encoder Breakout | The other I2C slot, address `0x0F` | 24 detents per turn. The LED follows the CO₂ band. The click, if the part has one, is not used. |

Default bands, same as the LED:

- under 800 ppm — Good, green
- 800–1200 ppm — Moderate, amber
- over 1200 ppm — Poor, red

Temperature is stored in Celsius and shown in **°F** unless you change it. The screen order, clockwise, is Live, CO₂ 1h, CO₂ 6h, CO₂ 24h, 24h stats, Status.

## Install on the Pi

Raspberry Pi OS with Python 3.11 or newer. From a clone of this repo:

```bash
sudo ./install.sh
```

The script is safe to re-run. It will:

- install apt packages (Python, Pillow libraries, DejaVu, `i2c-tools`)
- enable I2C and SPI with `raspi-config nonint` when that tool exists
- add your user to the `i2c`, `spi`, `gpio`, and `video` groups
- append `dtoverlay=pwm,pin=19,func=2` so the backlight can dim in hardware (BCM 19 is a PWM pin; analog audio uses that same block, so the overlay also sets `dtparam=audio=off` if audio is still on)
- create `/opt/airpi/.venv` and install this package with the hardware extras
- write `/etc/airpi/config.toml` only if it is missing
- keep readings in `/var/lib/airpi/readings.sqlite`
- install and start `airpi.service`

It prints the web UI URL and the log command. The first boot after enabling I2C, SPI, or the PWM overlay needs:

```bash
sudo reboot
```

Then:

```bash
journalctl -u airpi -f
sudo systemctl restart airpi
```

`i2cdetect -y 1` should show `0x0f` and `0x62`. If the picture is sideways, set `rotation` in the config (0, 90, 180, or 270) and restart. The default is 90, which matches Pimoroni's square LCD examples. If the image is shifted, try `offset_top = 80`.

## Run it on a laptop

No GPIO, I2C, or SPI required. `--simulate` draws the same frames, serves the same web UI, publishes MQTT if you enable it, and sends alerts. The dashboard has Turn back / Turn forward in place of the dial. An empty database is filled with a week of plausible desk air so the charts are not blank.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
airpi --simulate
```

Open http://127.0.0.1:8741/

```bash
airpi --render-samples docs/screens   # write the 240×240 PNGs and exit
airpi --init-config ./config.toml     # write defaults and exit
```

## Web UI

Served by the same process (FastAPI and uvicorn, access log off so a refreshing page does not wear the SD card). Default port **8741**, bound to all interfaces. There is no login; it is a LAN device. Do not expose it to the internet.

- **Dashboard** — live CO₂, temperature, and humidity, a chart for 1h / 6h / 24h / 7d, CSV export for a time range, and a copy of the panel.
- **Settings** — units and band thresholds, night schedule, SCD41 offset / altitude / pressure / automatic self-calibration, forced recalibration, Discord / ntfy / JSON webhook alerts with a test button, and Home Assistant MQTT. Saved settings are written back to the TOML file and applied immediately, except display rotation and the web port, which need a restart.

CSV columns: `timestamp` (local ISO-8601), `co2_ppm`, `co2_min`, `co2_max`, `temp_c`, `temp_f`, `humidity_pct`, `source` (`raw` or `hourly`).

## Home Assistant

In Settings, enable MQTT and point it at your broker. AirPi publishes discovery under `homeassistant/sensor/<id>/…/config` for:

- CO₂ (ppm, `carbon_dioxide`)
- Temperature, in the unit selected on the device
- Humidity (%)
- Air quality (`good`, `moderate`, or `poor`)

State is a retained JSON payload on `airpi/<id>/state`. Availability is `airpi/<id>/availability` (`online` / `offline`), including a last-will message if the process dies. The MQTT thread reconnects on its own and will not block a sensor read or a screen update. Change `device.id` if you have more than one AirPi; the default is `desk`.

## Alerts

Off until you enable them. The default threshold is 1200 ppm, hysteresis 100 ppm, cooldown 15 minutes. Crossing the threshold sends one alert. It stays quiet while the reading remains high. If recovery notices are on, you get one more when it falls to `threshold - hysteresis` (or just under the threshold if hysteresis is 0). A new high alert waits out the cooldown.

Channels, any combination:

- Discord incoming webhook (embed)
- [ntfy](https://ntfy.sh) (JSON publish, optional bearer token)
- Generic JSON webhook: `event` is `co2_high`, `co2_recovered`, or `test`, plus ppm, both temperature units, humidity, status, threshold, and a UTC timestamp

**Send test alert** on the settings page posts a test through every enabled channel and does not change the alert state.

## Calibration

The SCD41 is a decent sensor and a poor thermometer when it is bolted next to a Pi Zero 2 W and a backlit LCD.

1. Seat the SCD41 in the outer I2C slot, away from the SoC and the display.
2. Let it run for about 20 minutes in a stable room.
3. Compare with a thermometer you trust. The offset is in **°C** even if the screen shows °F. If the sensor reads 4 °C high, set the offset to `4`. The chip subtracts it.
4. Set altitude in metres, or set ambient pressure in hPa if you have it. A non-zero pressure replaces the altitude compensation.
5. Leave automatic self-calibration **off** unless this room actually returns to outdoor air (~420 ppm) on a regular basis. A room that stays occupied will teach the sensor the wrong baseline. ASC is off by default.

**Forced recalibration** overwrites the CO₂ offset in the sensor's memory. The settings page makes you confirm it. On real hardware the sensor must already have been measuring for at least 3 minutes in steady, known air (shade, outdoors, not in your breath). 420 ppm is the usual outdoor target. Doing this in a stuffy room makes every later reading wrong. The Pi does not call `persist_settings` on every boot; the SCD41 EEPROM is only written when you save a calibration change or a recalibration succeeds.

## Night mode

Off by default, so a new install does not boot dark. Set a local start and end. `22:00` to `07:00` is a real overnight window: it is active from 22:00 inclusive until 07:00 exclusive, including midnight. Brightness eases from the day level to the night level over the first `fade_minutes`, and back over the last `fade_minutes`. `0` turns that light off.

The encoder LED dims in the IO expander's PWM. The LCD backlight dims with hardware PWM on BCM 19 once the overlay from `install.sh` is active and you have rebooted. Before that, night mode switches the backlight fully on or off.

## Storage

SQLite in WAL mode with `synchronous=NORMAL`, one small sequential write per sample. Raw rows are kept for 7 days, then collapsed into hourly min/max/avg rollups. Rollups are kept for a year. Both limits are editable. A checkpoint runs with the hourly maintenance, not on every reading.

## Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
pytest
bash -n install.sh
```

Hardware libraries (`st7789`, `pimoroni-ioexpander`, `smbus2`) are an extra:

```bash
pip install -e '.[hardware]'
```

They are imported only when you start without `--simulate`.

Layout of the package:

- `airpi/hardware` — SCD41, ST7789, RGB encoder, and the simulator
- `airpi/render` — Pillow frames for the 240×240 panel
- `airpi/web` — dashboard and settings, no build step
- `airpi/storage.py` — readings, rollups, CSV
- `airpi/night.py`, `airpi/alerts.py`, `airpi/mqtt_ha.py` — schedule, notifications, Home Assistant discovery

Tests cover storage and retention, the night window (including overnight and the fade), the alert state machine and payload shapes, MQTT discovery, the rotate-only screen list, every panel screen at 240×240, the web API, the SCD41 command encoding, and `bash -n install.sh`.
