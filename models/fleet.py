"""Fleet sizing and round-trip cycle time models."""

import math


def _validate_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number")

    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")

    return float(value)


def cycle_time(
    one_way_time_min: float,
    terminal_layover_min: float,
) -> float:
    """Computes round-trip bus cycle time in minutes.

    Args:
        one_way_time_min: One-way corridor travel time in minutes (> 0).
        terminal_layover_min: Terminal layover duration in minutes (>= 0).

    Returns:
        Round-trip cycle time in minutes as a float.

    Raises:
        TypeError: If any argument is a bool or non-numeric type.
        ValueError: If any argument is non-finite or violates its domain.
    """
    one_way = _validate_number(one_way_time_min, "one_way_time_min")
    layover = _validate_number(terminal_layover_min, "terminal_layover_min")

    if one_way <= 0.0:
        raise ValueError("one_way_time_min must be greater than 0")

    if layover < 0.0:
        raise ValueError("terminal_layover_min cannot be negative")

    return float(2.0 * (one_way + layover))


def fleet_size(
    cycle_time_min: float,
    target_headway_min: float,
) -> int:
    """Computes minimum required bus fleet size using ceiling rounding.

    Args:
        cycle_time_min: Round-trip bus cycle time in minutes (> 0).
        target_headway_min: Target service headway in minutes (> 0).

    Returns:
        Minimum integer fleet size required to maintain the target headway.

    Raises:
        TypeError: If any argument is a bool or non-numeric type.
        ValueError: If any argument is non-finite or <= 0.
    """
    cycle = _validate_number(cycle_time_min, "cycle_time_min")
    headway = _validate_number(target_headway_min, "target_headway_min")

    if cycle <= 0.0:
        raise ValueError("cycle_time_min must be greater than 0")

    if headway <= 0.0:
        raise ValueError("target_headway_min must be greater than 0")

    return math.ceil(cycle / headway)
