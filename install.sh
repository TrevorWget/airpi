#!/usr/bin/env bash
# Install AirPi on Raspberry Pi OS.
#
# Idempotent: apt packages, the virtualenv, the systemd unit, and the I2C/SPI
# interfaces can be applied again without wiping the config or the database.
# A missing config is created. An existing config is left alone.
#
#   sudo ./install.sh

set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  exec sudo -- "$0" "$@"
fi

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_USER="${SUDO_USER:-${USER:-pi}}"
if [[ -z "${SERVICE_USER}" || "${SERVICE_USER}" == "root" ]]; then
  SERVICE_USER="pi"
fi
if ! id "${SERVICE_USER}" >/dev/null 2>&1; then
  echo "User ${SERVICE_USER} does not exist." >&2
  echo "Run as that user so sudo can see them: sudo ./install.sh" >&2
  exit 1
fi

VENV="/opt/airpi/.venv"
CONFIG_DIR="/etc/airpi"
CONFIG_FILE="${CONFIG_DIR}/config.toml"
DATA_DIR="/var/lib/airpi"
NEED_REBOOT=0

if ! python3 - <<'PY'
import sys
raise SystemExit(0 if sys.version_info >= (3, 11) else 1)
PY
then
  echo "Python 3.11 or newer is required. This Pi has: $(python3 --version 2>&1)" >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
echo "==> Installing system packages"
apt-get update
apt-get install -y \
  python3 \
  python3-venv \
  python3-pip \
  python3-dev \
  i2c-tools \
  fonts-dejavu-core

# Pillow wheels usually cover these. The names differ across Debian releases,
# so a missing one is not fatal.
for pkg in libopenjp2-7 libtiff6 libjpeg62-turbo libfreetype6 liblcms2-2 libwebp7 zlib1g python3-smbus; do
  if apt-cache show "${pkg}" >/dev/null 2>&1; then
    apt-get install -y "${pkg}"
  else
    echo "Note: ${pkg} is not in this release; continuing."
  fi
done

if command -v raspi-config >/dev/null 2>&1; then
  echo "==> Enabling I2C and SPI"
  # raspi-config nonint uses 0 to enable.
  raspi-config nonint do_i2c 0 || true
  raspi-config nonint do_spi 0 || true
else
  echo "raspi-config is not installed; enable I2C and SPI yourself if this is not a Pi."
fi

for group_name in i2c spi gpio video; do
  if getent group "${group_name}" >/dev/null 2>&1; then
    usermod -aG "${group_name}" "${SERVICE_USER}" || true
  fi
done

BOOT_CFG=""
for candidate in /boot/firmware/config.txt /boot/config.txt; do
  if [[ -f "${candidate}" ]]; then
    BOOT_CFG="${candidate}"
    break
  fi
done

if [[ -n "${BOOT_CFG}" ]]; then
  if ! grep -q '^dtoverlay=pwm,pin=19' "${BOOT_CFG}"; then
    {
      echo
      echo "# AirPi: hardware PWM for the ST7789 backlight on BCM 19."
      echo "# Analog audio uses the same PWM block. Leave audio off if the backlight flickers."
      if ! grep -q '^dtparam=audio=off' "${BOOT_CFG}"; then
        echo "dtparam=audio=off"
      fi
      echo "dtoverlay=pwm,pin=19,func=2"
    } >> "${BOOT_CFG}"
    NEED_REBOOT=1
  fi
fi

echo "==> Python environment in ${VENV}"
install -d -o "${SERVICE_USER}" -g "${SERVICE_USER}" /opt/airpi "${DATA_DIR}"
python3 -m venv "${VENV}"
"${VENV}/bin/python" -m pip install --upgrade pip
"${VENV}/bin/pip" install "${REPO_DIR}[hardware]"

install -d -m 0775 -o root -g "${SERVICE_USER}" "${CONFIG_DIR}"
if [[ ! -f "${CONFIG_FILE}" ]]; then
  echo "==> Writing ${CONFIG_FILE}"
  "${VENV}/bin/airpi" --init-config "${CONFIG_FILE}" --storage-path "${DATA_DIR}/readings.sqlite"
fi
chown root:"${SERVICE_USER}" "${CONFIG_FILE}"
chmod 0664 "${CONFIG_FILE}"

echo "==> systemd service"
sed \
  -e "s|__USER__|${SERVICE_USER}|g" \
  -e "s|__VENV__|${VENV}|g" \
  "${REPO_DIR}/systemd/airpi.service" > /etc/systemd/system/airpi.service

if command -v systemctl >/dev/null 2>&1; then
  systemctl daemon-reload
  systemctl enable airpi.service
  if ! systemctl restart airpi.service; then
    echo "The airpi service did not start. After a reboot, check: journalctl -u airpi -e" >&2
  fi
else
  echo "systemd is not available; start AirPi with: ${VENV}/bin/airpi --config ${CONFIG_FILE}"
fi

if [[ ! -e /dev/i2c-1 || ! -e /dev/spidev0.1 ]]; then
  NEED_REBOOT=1
fi

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
if [[ -z "${IP}" ]]; then
  IP="127.0.0.1"
fi
PORT="8741"
if [[ -f "${CONFIG_FILE}" ]]; then
  parsed="$(awk -F= '/^web_port[[:space:]]*=/ { gsub(/[[:space:]]/, "", $2); print $2; exit }' "${CONFIG_FILE}")"
  if [[ -n "${parsed}" ]]; then
    PORT="${parsed}"
  fi
fi

echo
echo "AirPi is installed."
echo "  Web UI:  http://${IP}:${PORT}/"
echo "  Config:  ${CONFIG_FILE}"
echo "  Data:    ${DATA_DIR}/readings.sqlite"
echo "  Logs:    journalctl -u airpi -f"
echo "  Restart: sudo systemctl restart airpi"
echo
echo "i2cdetect -y 1 should list 0x0f (encoder) and 0x62 (SCD41)."
if [[ "${NEED_REBOOT}" == "1" ]]; then
  echo
  echo "Reboot so I2C, SPI, and the backlight PWM overlay come up:"
  echo "  sudo reboot"
fi
