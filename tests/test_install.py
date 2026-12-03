import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_install_script_is_valid_bash():
    script = ROOT / "install.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)
    text = script.read_text(encoding="utf-8")
    assert "raspi-config nonint do_i2c 0" in text
    assert "raspi-config nonint do_spi 0" in text
    assert "systemctl enable airpi.service" in text
    assert "[hardware]" in text


def test_systemd_unit_points_at_the_config():
    unit = (ROOT / "systemd" / "airpi.service").read_text(encoding="utf-8")
    assert "ExecStart=__VENV__/bin/airpi --config /etc/airpi/config.toml" in unit
    assert "MemoryMax=220M" in unit
