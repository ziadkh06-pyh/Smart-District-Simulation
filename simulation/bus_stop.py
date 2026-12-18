"""Bus stop queues and queue snapshot serialization."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field


@dataclass
class BusStop:
    """A route stop with FIFO queues in both travel directions."""

    stop_id: str
    stop_index: int
    distance_km: float
    outbound_queue: deque[str] = field(default_factory=deque)
    inbound_queue: deque[str] = field(default_factory=deque)

    def queue_for(self, direction: str) -> deque[str]:
        """Returns the FIFO queue for a validated travel direction."""
        if direction == "outbound":
            return self.outbound_queue
        if direction == "inbound":
            return self.inbound_queue
        raise ValueError(f"Invalid direction: {direction!r}.")

    def snapshot(self, time_min: float) -> dict[str, object]:
        """Returns the canonical QueueSnapshot for this stop."""
        outbound_count = len(self.outbound_queue)
        inbound_count = len(self.inbound_queue)
        return {
            "time_min": time_min,
            "stop_id": self.stop_id,
            "outbound_queue_count": outbound_count,
            "inbound_queue_count": inbound_count,
            "total_queue_count": outbound_count + inbound_count,
        }
