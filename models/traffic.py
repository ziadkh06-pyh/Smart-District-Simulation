import math


def _validate_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number")

    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")


def bpr_travel_time(
    free_flow_time_min: float,
    volume: float,
    capacity: float,
    alpha: float = 0.15,
    beta: float = 4.0,
) -> float:
    """Compute segment travel time (minutes) via the BPR congestion formula.

    ``volume`` and ``capacity`` are expressed in ``vehicles/hour/direction``
    and enter the formula directly as a dimensionless ratio ``volume / capacity``.
    """

    _validate_number(free_flow_time_min, "free_flow_time_min")
    _validate_number(volume, "volume")
    _validate_number(capacity, "capacity")
    _validate_number(alpha, "alpha")
    _validate_number(beta, "beta")

    if free_flow_time_min <= 0:
        raise ValueError("free_flow_time_min must be greater than 0")

    if volume < 0:
        raise ValueError("volume cannot be negative")

    if capacity <= 0:
        raise ValueError("capacity must be greater than 0")

    if alpha < 0 or beta < 0:
        raise ValueError("alpha and beta cannot be negative")

    result = free_flow_time_min * (
        1 + alpha * (volume / capacity) ** beta
    )

    return result