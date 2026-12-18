import matplotlib.pyplot as plt

from models.route import cumulative_stop_distances


STATUS_COLORS = {
    "in_transit": "#2563eb",
    "dwelling": "#d97706",
    "layover": "#0f766e",
    "finished": "#64748b",
}


def plot_route(
    config: dict,
    route_data: dict,
    positions: list[dict],
    at_time: float,
) -> plt.Figure:
    """Draw the schematic outbound and inbound bus routes at a given time."""

    # Extract the 19 segment distances from route_data.
    segments = route_data["segments"]
    segment_distances = [
        segment["distance_km"] for segment in segments
    ]

    # Calculate the cumulative distance of all 20 stops.
    stop_distances = cumulative_stop_distances(segment_distances)

    stops = route_data["stops"]
    stop_ids = [stop["stop_id"] for stop in stops]

    # Create the figure using the approved dimensions.
    fig, ax = plt.subplots(figsize=(12, 6), dpi=150)

    # Draw the two route tracks.
    ax.hlines(1.0, 0.0, 10.0, color="black", linewidth=2)
    ax.hlines(0.0, 0.0, 10.0, color="black", linewidth=2)

    # Draw and label the 20 stops on both tracks.
    for distance, stop_id in zip(stop_distances, stop_ids):
        ax.scatter(distance, 1.0, color="black", s=25, zorder=3)
        ax.scatter(distance, 0.0, color="black", s=25, zorder=3)

        ax.annotate(
            stop_id,
            (distance, 1.0),
            xytext=(0, 10),
            textcoords="offset points",
            ha="center",
            fontsize=7,
        )

        ax.annotate(
            stop_id,
            (distance, 0.0),
            xytext=(0, -15),
            textcoords="offset points",
            ha="center",
            fontsize=7,
        )

    # Track labels.
    ax.text(-0.3, 1.0, "Outbound →", ha="right", va="center")
    ax.text(-0.3, 0.0, "Inbound ←", ha="right", va="center")

    # Show buses at the requested simulation time.
    current_positions = [
        position
        for position in positions
        if position["time_min"] == at_time
    ]

    for position in current_positions:
        direction = position["direction"]
        y = 1.0 if direction == "outbound" else 0.0

        status = position["status"]
        color = STATUS_COLORS.get(status, "#64748b")

        x = position["distance_km"]

        ax.scatter(
            x,
            y,
            color=color,
            s=100,
            edgecolors="white",
            linewidths=1,
            zorder=5,
        )

        badge = (
            f'{position["bus_id"]}\n'
            f'{position["passenger_count"]}/{position["capacity"]}'
        )

        ax.annotate(
            badge,
            (x, y),
            xytext=(0, 18),
            textcoords="offset points",
            ha="center",
            fontsize=7,
            fontweight="bold",
        )

    # Title and axis settings.
    ax.set_title(f"Bus Route Simulation - Time: {at_time:.1f} min")
    ax.set_xlabel("Route Distance (km)")
    ax.set_xlim(0.0, 10.0)
    ax.set_ylim(-0.5, 1.5)
    ax.set_yticks([])
    ax.grid(axis="x", linestyle="--", alpha=0.3)

    # Add a legend for bus statuses.
    for status, color in STATUS_COLORS.items():
        ax.scatter([], [], color=color, label=status)

    ax.legend(
        title="Bus Status",
        loc="upper center",
        bbox_to_anchor=(0.5, -0.18),
        ncol=4,
    )

    fig.tight_layout(rect=(0.0, 0.10, 1.0, 1.0))

    return fig
