"""Temperature conversion. Readings are stored in Celsius."""


def c_to_f(temp_c: float) -> float:
    return temp_c * 9.0 / 5.0 + 32.0


def f_to_c(temp_f: float) -> float:
    return (temp_f - 32.0) * 5.0 / 9.0


def format_temperature(temp_c: float, unit: str, decimals: int = 1) -> str:
    if unit.upper() == "F":
        value = c_to_f(temp_c)
        suffix = "°F"
    else:
        value = temp_c
        suffix = "°C"
    return f"{value:.{decimals}f}{suffix}"


def temperature_in_unit(temp_c: float, unit: str) -> float:
    if unit.upper() == "F":
        return c_to_f(temp_c)
    return temp_c
