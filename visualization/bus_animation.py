from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation, FFMpegWriter, PillowWriter

from models.route import cumulative_stop_distances


STATUS_COLORS = {
    "in_transit": "#2563eb",
    "dwelling": "#d97706",
    "layover": "#0f766e",
    "finished": "#64748b",
}


def animate_buses(
    config: dict,
    route_data: dict,
    positions: list[dict],
    out_path: str,
) -> str:
    """Create and save an animation of buses moving along the route."""

    if not isinstance(out_path, str) or not out_path.strip():
        raise ValueError("out_path must be a non-empty string")

    if not positions:
        raise ValueError("positions cannot be empty")

    output_path = Path(out_path).expanduser().resolve()

    if output_path.suffix.lower() not in (".mp4", ".gif"):
        raise ValueError("Output format must be .mp4 or .gif")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Prepare route stops and cumulative distances.
    segment_distances = [
        segment["distance_km"]
        for segment in route_data["segments"]
    ]

    stop_distances = cumulative_stop_distances(segment_distances)
    stops = route_data["stops"]

    # Sort all unique simulation timestamps.
    timestamps = sorted({
        position["time_min"] for position in positions
    })

    bus_ids = sorted({
        position["bus_id"] for position in positions
    })

    # Prepare the figure.
    fig, ax = plt.subplots(figsize=(12, 6), dpi=150)

    ax.hlines(1.0, 0.0, 10.0, color="black", linewidth=2)
    ax.hlines(0.0, 0.0, 10.0, color="black", linewidth=2)

    for distance, stop in zip(stop_distances, stops):
        ax.scatter(distance, 1.0, color="black", s=25)
        ax.scatter(distance, 0.0, color="black", s=25)

        ax.annotate(
            stop["stop_id"],
            (distance, 1.0),
            xytext=(0, 10),
            textcoords="offset points",
            ha="center",
            fontsize=7,
        )

        ax.annotate(
            stop["stop_id"],
            (distance, 0.0),
            xytext=(0, -15),
            textcoords="offset points",
            ha="center",
            fontsize=7,
        )

    ax.text(-0.3, 1.0, "Outbound →", ha="right", va="center")
    ax.text(-0.3, 0.0, "Inbound ←", ha="right", va="center")

    ax.set_xlim(0.0, 10.0)
    ax.set_ylim(-0.5, 1.5)
    ax.set_xlabel("Route Distance (km)")
    ax.set_yticks([])
    ax.grid(axis="x", linestyle="--", alpha=0.3)

    # Create bus markers and labels.
    bus_scatter = ax.scatter(
        [], [],
        s=100,
        edgecolors="white",
        linewidths=1,
        zorder=5,
    )

    bus_labels = {
        bus_id: ax.text(
            0, 0, "",
            ha="center",
            fontsize=7,
            fontweight="bold",
        )
        for bus_id in bus_ids
    }

    for status, color in STATUS_COLORS.items():
        ax.scatter([], [], color=color, label=status)

    ax.legend(
        title="Bus Status",
        loc="upper center",
        bbox_to_anchor=(0.5, -0.18),
        ncol=4,
    )
    fig.tight_layout(rect=(0.0, 0.10, 1.0, 1.0))

    def update(frame):
        current_time = timestamps[frame]

        frame_positions = {
            position["bus_id"]: position
            for position in positions
            if position["time_min"] == current_time
        }

        points = []
        colors = []

        for bus_id in bus_ids:
            position = frame_positions.get(bus_id)

            if position is None:
                bus_labels[bus_id].set_visible(False)
                continue

            x = position["distance_km"]
            y = 1.0 if position["direction"] == "outbound" else 0.0

            points.append((x, y))

            colors.append(
                STATUS_COLORS.get(
                    position["status"], "#64748b"
                )
            )

            bus_labels[bus_id].set_position((x, y + 0.12))
            bus_labels[bus_id].set_text(
                f"{bus_id}\n"
                f'{position["passenger_count"]}/'
                f'{position["capacity"]}'
            )
            bus_labels[bus_id].set_visible(True)

        bus_scatter.set_offsets(
            np.array(points).reshape(-1, 2)
        )
        bus_scatter.set_color(colors)

        ax.set_title(
            f"Bus Route Simulation - Time: {current_time:.1f} min"
        )

        return [bus_scatter, *bus_labels.values()]

    animation = FuncAnimation(
        fig,
        update,
        frames=len(timestamps),
        interval=100,
        blit=False,
    )

    # Save using the writer matching the requested extension.
    if output_path.suffix.lower() == ".mp4":
        writer = FFMpegWriter(fps=5)
    else:
        # Show the same simulation span more slowly so movement is easier to follow.
        writer = PillowWriter(fps=5)

    animation.save(str(output_path), writer=writer)

    plt.close(fig)

    return str(output_path)
