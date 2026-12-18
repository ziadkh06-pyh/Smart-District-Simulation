"""Deterministic passenger arrival and destination generation."""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from typing import Any

from .passenger import Passenger


class PassengerGenerator:
    """Creates passenger arrival events using a run-local random generator.

    The currently specified arrival distribution is ``"poisson"``. Arrival
    rates are keyed by stop ID and direction, and OD probabilities are keyed
    by origin stop ID and destination stop ID.
    """

    def __init__(
        self,
        arrival_rates_per_min: dict[str, Any],
        arrival_distribution: str,
        od_matrix: dict[str, Any],
        stop_ids: list[str],
        random_seed: int,
        horizon_min: float,
    ) -> None:
        if not isinstance(arrival_rates_per_min, Mapping):
            raise TypeError("arrival_rates_per_min must be a mapping.")
        if not isinstance(od_matrix, Mapping):
            raise TypeError("od_matrix must be a mapping.")
        if not isinstance(stop_ids, list) or not stop_ids:
            raise TypeError("stop_ids must be a non-empty list.")
        if isinstance(random_seed, bool) or not isinstance(random_seed, int):
            raise TypeError("random_seed must be an int, not bool.")
        if arrival_distribution != "poisson":
            raise ValueError("demand.arrival_distribution must be 'poisson'.")
        self.arrival_rates_per_min = arrival_rates_per_min
        self.od_matrix = od_matrix
        self.stop_ids = stop_ids
        self.rng = random.Random(random_seed)
        self.horizon_min = horizon_min
        self._next_id = 1

    def generate(self) -> list[Passenger]:
        """Generates all passenger arrivals through the inclusive horizon."""
        passengers: list[Passenger] = []
        for origin_stop_id, direction_rates in self.arrival_rates_per_min.items():
            if origin_stop_id not in self.stop_ids:
                raise ValueError(f"Unknown demand origin stop: {origin_stop_id!r}.")
            if not isinstance(direction_rates, Mapping):
                raise TypeError(
                    f"arrival_rates_per_min[{origin_stop_id!r}] must be a mapping."
                )
            for direction, rate in direction_rates.items():
                if direction not in ("outbound", "inbound"):
                    raise ValueError(f"Invalid demand direction: {direction!r}.")
                if isinstance(rate, bool) or not isinstance(rate, (int, float)):
                    raise TypeError("Arrival rates must be real numbers.")
                if not math.isfinite(rate) or rate < 0:
                    raise ValueError("Arrival rates must be finite and non-negative.")
                if rate == 0:
                    continue
                origin_index = self.stop_ids.index(origin_stop_id)
                destinations = self._destination_probabilities(origin_stop_id, direction)
                arrival = 0.0
                while True:
                    arrival += self.rng.expovariate(float(rate))
                    if arrival > self.horizon_min:
                        break
                    destination = self._choose_destination(destinations)
                    passengers.append(
                        Passenger(
                            passenger_id=f"P{self._next_id:05d}",
                            origin_stop_id=origin_stop_id,
                            destination_stop_id=destination,
                            direction=direction,
                            arrival_time_min=round(arrival, 9),
                        )
                    )
                    self._next_id += 1
        passengers.sort(key=lambda passenger: (passenger.arrival_time_min, passenger.passenger_id))
        return passengers

    def _destination_probabilities(self, origin: str, direction: str) -> list[tuple[str, float]]:
        raw = self.od_matrix.get(origin)
        if not isinstance(raw, Mapping):
            raise ValueError(f"demand.od_matrix.{origin} must map destination IDs to weights.")
        origin_index = self.stop_ids.index(origin)
        choices: list[tuple[str, float]] = []
        for destination, weight in raw.items():
            if destination not in self.stop_ids:
                raise ValueError(f"Unknown OD destination stop: {destination!r}.")
            destination_index = self.stop_ids.index(destination)
            is_valid_direction = (
                destination_index > origin_index
                if direction == "outbound"
                else destination_index < origin_index
            )
            if not is_valid_direction:
                continue
            if isinstance(weight, bool) or not isinstance(weight, (int, float)):
                raise TypeError("OD weights must be real numbers.")
            if not math.isfinite(weight) or weight < 0:
                raise ValueError("OD weights must be finite and non-negative.")
            if weight > 0:
                choices.append((destination, float(weight)))
        if not choices:
            raise ValueError(f"No positive OD weight for {direction} demand at {origin}.")
        return choices

    def _choose_destination(self, choices: list[tuple[str, float]]) -> str:
        total = sum(weight for _, weight in choices)
        draw = self.rng.random() * total
        cumulative = 0.0
        for destination, weight in choices:
            cumulative += weight
            if draw < cumulative:
                return destination
        return choices[-1][0]
