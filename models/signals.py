import math


def _validate_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number")

    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")


def signal_delay(
    cycle_min: float,
    green_ratio: float,
    saturation_ratio: float
) -> float:

    # Step 1: Validate data types
    _validate_number(cycle_min, "cycle_min")
    _validate_number(green_ratio, "green_ratio")
    _validate_number(saturation_ratio, "saturation_ratio")

    # Step 2: Validate values
    if cycle_min <= 0:
        raise ValueError("cycle_min must be greater than 0")

    if not 0 < green_ratio < 1:
        raise ValueError("green_ratio must be between 0 and 1")

    if not 0 <= saturation_ratio < 1:
        raise ValueError("saturation_ratio must be between 0 and 1")

    # Step 3: Apply Signal Delay formula
    result = (
        0.5 * cycle_min * (1 - green_ratio) ** 2
    ) / (
        1 - saturation_ratio * green_ratio
    )

    return result