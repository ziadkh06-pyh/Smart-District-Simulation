"""Passenger runtime entity and canonical serialization."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Passenger:
    """Passenger journey state held during a single simulation run."""

    passenger_id: str
    origin_stop_id: str
    destination_stop_id: str
    direction: str
    arrival_time_min: float
    boarding_time_min: float | None = None
    alighting_time_min: float | None = None
    bus_id: str | None = None
    status: str = "waiting"

    def to_dict(self) -> dict[str, object]:
        """Serializes this passenger using the shared Passenger schema."""
        return {
            "passenger_id": self.passenger_id,
            "origin_stop_id": self.origin_stop_id,
            "destination_stop_id": self.destination_stop_id,
            "direction": self.direction,
            "arrival_time_min": self.arrival_time_min,
            "boarding_time_min": self.boarding_time_min,
            "alighting_time_min": self.alighting_time_min,
            "bus_id": self.bus_id,
            "status": self.status,
        }
