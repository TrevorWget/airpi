from airpi.hardware.backlight import SysfsBacklight, duty_ns


def test_duty_is_a_fraction_of_the_period():
    assert duty_ns(0, 1_000_000) == 0
    assert duty_ns(1, 1_000_000) == 1_000_000
    assert duty_ns(0.25, 1000) == 250
    assert duty_ns(2, 1000) == 1000
    assert duty_ns(-1, 1000) == 0


def test_sysfs_backlight_writes_duty(tmp_path):
    chip = tmp_path / "pwmchip0"
    pwm = chip / "pwm0"
    pwm.mkdir(parents=True)
    (pwm / "period").write_text("0")
    (pwm / "duty_cycle").write_text("0")
    (pwm / "enable").write_text("0")
    backlight = SysfsBacklight(chip, period_ns=1000)
    backlight.set(0.5)
    assert (pwm / "duty_cycle").read_text() == "500"
    assert (pwm / "enable").read_text() == "1"
    backlight.close()
    assert (pwm / "duty_cycle").read_text() == "0"
