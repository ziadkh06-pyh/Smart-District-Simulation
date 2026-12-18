"""Bus runtime entity and canonical serialization."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Bus:
    """Mutable bus state owned by the simulation engine."""

    bus_id: str
    capacity: int
    direction: str
    stop_index: int
    distance_km: float
    status: str = "dwelling"
    passenger_ids: list[str] = field(default_factory=list)
    total_boarded: int = 0
    total_alighted: int = 0
    trips_completed: int = 0
    segment_from_km: float | None = None
    segment_to_km: float | None = None
    segment_entry_time_min: float | None = None
    segment_total_time_min: float | None = None
    segment_signal_position_km: float | None = None
    segment_signal_arrival_time_min: float | None = None
    segment_signal_release_time_min: float | None = None

    @property
    def passenger_count(self) -> int:
        """Returns current onboard passenger count."""
        return len(self.passenger_ids)

    def to_dict(self, stop_ids: list[str]) -> dict[str, object]:
        """Serializes this bus using the shared Bus schema."""
        current_stop_id = stop_ids[self.stop_index] if self.status != "in_transit" else None
        return {
            "bus_id": self.bus_id,
            "capacity": self.capacity,
            "status": self.status,
            "direction": self.direction,
            "current_stop_id": current_stop_id,
            "distance_km": self.distance_km,
            "passenger_count": self.passenger_count,
            "total_boarded": self.total_boarded,
            "total_alighted": self.total_alighted,
            "trips_completed": self.trips_completed,
        }
