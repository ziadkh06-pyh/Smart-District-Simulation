import math


def _validate_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number")

    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")


def expected_waiting_time(
    headway_min: float,
    headway_cv: float = 0.0
) -> float:

    # Step 1: Validate data types
    _validate_number(headway_min, "headway_min")
    _validate_number(headway_cv, "headway_cv")

    # Step 2: Validate values
    if headway_min <= 0:
        raise ValueError("headway_min must be greater than 0")

    if headway_cv < 0:
        raise ValueError("headway_cv cannot be negative")

    # Step 3: Apply Expected Waiting Time formula
    result = (headway_min / 2) * (1 + headway_cv ** 2)

    return result