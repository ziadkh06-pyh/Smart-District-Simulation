import math


def _validate_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number")

    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")


def _validate_int(value, name):
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer")


def dwell_time(
    boarding_count: int,
    alighting_count: int,
    *,
    base_dwell_min: float,
    boarding_time_per_passenger_min: float,
    alighting_time_per_passenger_min: float,
    door_count: int = 1
) -> float:

    # Step 1: Validate integer inputs
    _validate_int(boarding_count, "boarding_count")
    _validate_int(alighting_count, "alighting_count")
    _validate_int(door_count, "door_count")

    # Step 2: Validate numeric inputs
    _validate_number(base_dwell_min, "base_dwell_min")
    _validate_number(
        boarding_time_per_passenger_min,
        "boarding_time_per_passenger_min"
    )
    _validate_number(
        alighting_time_per_passenger_min,
        "alighting_time_per_passenger_min"
    )

    # Step 3: Validate values
    if boarding_count < 0 or alighting_count < 0:
        raise ValueError("Passenger counts cannot be negative")

    if door_count < 1:
        raise ValueError("door_count must be at least 1")

    if base_dwell_min < 0:
        raise ValueError("base_dwell_min cannot be negative")

    if boarding_time_per_passenger_min < 0:
        raise ValueError("boarding time cannot be negative")

    if alighting_time_per_passenger_min < 0:
        raise ValueError("alighting time cannot be negative")

    # Step 4: Apply Dwell Time formula
    result = base_dwell_min + (
        boarding_count * boarding_time_per_passenger_min
        + alighting_count * alighting_time_per_passenger_min
    ) / door_count

    return result