import math


def cumulative_stop_distances(segment_distances_km: list[float]) -> list[float]:

    # Step 1: Validate input type
    if not isinstance(segment_distances_km, list):
        raise TypeError("segment_distances_km must be a list")

    # Step 2: Check number of segments
    if len(segment_distances_km) != 19:
        raise ValueError("There must be exactly 19 segments")

    # Step 3: Validate each distance
    for distance in segment_distances_km:

        if isinstance(distance, bool) or not isinstance(distance, (int, float)):
            raise TypeError("Each distance must be a number")

        if not math.isfinite(distance):
            raise ValueError("Distance must be finite")

        if distance <= 0:
            raise ValueError("Distance must be greater than 0")

    # Step 4: Check total route distance
    if not math.isclose(
        sum(segment_distances_km),
        10.0,
        abs_tol=1e-6
    ):
        raise ValueError("Total route distance must equal 10 km")

    # Step 5: Calculate cumulative distances
    cumulative = [0.0]

    for distance in segment_distances_km:
        next_distance = cumulative[-1] + distance
        cumulative.append(next_distance)

    return cumulative



def get_next_stop(
    stop_index: int,
    direction: str,
    number_of_stops: int = 20
) -> int | None:

    # Step 1: Validate data types
    if isinstance(stop_index, bool) or not isinstance(stop_index, int):
        raise TypeError("stop_index must be an integer")

    if not isinstance(direction, str):
        raise TypeError("direction must be a string")

    if isinstance(number_of_stops, bool) or not isinstance(number_of_stops, int):
        raise TypeError("number_of_stops must be an integer")

    # Step 2: Validate values
    if number_of_stops < 2:
        raise ValueError("number_of_stops must be at least 2")

    if not 0 <= stop_index < number_of_stops:
        raise ValueError("Invalid stop index")

    if direction not in ("outbound", "inbound"):
        raise ValueError("Invalid direction")

    # Step 3: Find next stop
    if direction == "outbound":

        if stop_index == number_of_stops - 1:
            return None

        return stop_index + 1

    else:

        if stop_index == 0:
            return None

        return stop_index - 1