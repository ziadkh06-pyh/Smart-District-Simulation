from collections import defaultdict
from statistics import fmean
from typing import Any, Mapping, Sequence

import matplotlib.pyplot as plt

from .charts import FigureResult
def _number(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

def _unavailable(viz_id, title, reason):
    return FigureResult(
        viz_id=viz_id,
        title=title,
        figure=None,
        available=False,
        unavailable_reason=reason,
        data_scope="level4",
    )


def _finish(viz_id, title, fig):
    fig.tight_layout()
    return FigureResult(
        viz_id=viz_id,
        title=title,
        figure=fig,
        available=True,
        data_scope="level4",
    )


def _num(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
# UI-C-10: Level 4 Signal Waiting Analysis

def plot_level4_signal_analysis(
    trips: Sequence[Mapping[str, Any]],
    signal_phases: Sequence[Mapping[str, Any]],
    *,
    max_time_min=None,
) -> FigureResult:

    cutoff = _num(max_time_min)

    visible_trips = []

    for trip in trips:
        enter = _num(trip.get("jct_enter_min"))

        if enter is None:
            continue

        if cutoff is not None and enter > cutoff:
            continue

        wait = _num(trip.get("signal_wait_min"))

        if wait is None:
            continue

        visible_trips.append((trip, wait * 60))

    if not visible_trips:
        return _unavailable(
            "level4_signal_analysis",
            "Level 4 Signal Waiting Analysis",
            "No trips have entered the junction by the selected time.",
        )

    fig, axes = plt.subplots(2, 1, figsize=(11, 8))

    # Top chart: 120-second signal cycle
    valid_phases = []

    for phase in signal_phases:
        start = _num(phase.get("start_sec"))
        end = _num(phase.get("end_sec"))

        if start is None or end is None or end <= start:
            continue

        valid_phases.append((phase, start, end))

    if valid_phases:
        for phase, start, end in valid_phases:
            name = phase.get("phase_name", "Phase")

            axes[0].barh(
                [0],
                [end - start],
                left=[start],
                label=name,
            )

            axes[0].text(
                (start + end) / 2,
                0,
                name,
                ha="center",
                va="center",
                fontsize=8,
            )

        axes[0].set_xlim(0, 120)
        axes[0].set_title("120-Second Signal Cycle")
        axes[0].set_xlabel("Time (seconds)")
        axes[0].set_yticks([])
        axes[0].legend(loc="upper center", ncol=4)

    else:
        axes[0].text(
            0.5, 0.5,
            "Signal phase data unavailable",
            ha="center",
            transform=axes[0].transAxes,
        )

    # Bottom chart: signal waiting time per bus
    labels = [
        f"{trip.get('bus_id', 'Bus')} - "
        f"{trip.get('route_id', 'Route')} "
        f"{trip.get('direction', '')}"
        for trip, wait in visible_trips
    ]

    waits = [wait for trip, wait in visible_trips]

    axes[1].barh(labels, waits)
    axes[1].set_title("Actual Junction Signal Waiting")
    axes[1].set_xlabel("Signal Waiting (seconds)")
    axes[1].invert_yaxis()
    axes[1].grid(axis="x", alpha=0.25)

    return _finish(
        "level4_signal_analysis",
        "Level 4 Signal Waiting Analysis",
        fig,
    )


# UI-C-11: Level 4 Trip Analysis

def plot_level4_trip_timeline(
    trips: Sequence[Mapping[str, Any]],
    *,
    max_time_min=None,
) -> FigureResult:

    cutoff = _num(max_time_min)

    if cutoff is None:
        cutoff = 180.0

    if not trips:
        return _unavailable(
            "level4_trip_timeline",
            "Level 4 Bus Trip Timeline",
            "No trip data is available.",
        )

    buses = ["B01", "B02", "B03", "B04", "B05", "B06"]

    fig, ax = plt.subplots(figsize=(13, 7))

    found = False

    for row, bus_id in enumerate(buses):
        bus_trips = [
            trip for trip in trips
            if trip.get("bus_id") == bus_id
        ]

        bus_trips.sort(
            key=lambda trip: _num(trip.get("dep_time_min"))
            if _num(trip.get("dep_time_min")) is not None
            else float("inf")
        )

        for trip in bus_trips:

            dep = _num(trip.get("dep_time_min"))
            arrival = _num(trip.get("term_arr_min"))

            if dep is None or dep > cutoff:
                continue

            end = arrival if arrival is not None else cutoff
            end = min(end, cutoff)

            
        if end < dep:
                continue

        found = True

        ax.barh(
                row,
                end - dep,
                left=dep,
                height=0.35,
                label="Active Trip" if row == 0 else "",
            )
        junction_enter = _num(trip.get("jct_enter_min"))
        junction_exit = _num(trip.get("jct_exit_min"))

        if junction_enter is not None and junction_enter <= cutoff:
                ax.scatter(
                    min(junction_enter, cutoff),
                    row,
                    marker="|",
                    s=120,
                    label="Junction Entry" if row == 0 else "",
                )

        if junction_exit is not None and junction_exit <= cutoff:
                ax.scatter(
                    min(junction_exit, cutoff),
                    row,
                    marker="x",
                    s=45,
                    label="Junction Exit" if row == 0 else "",
                )

            # Layover begins after terminal arrival
        layover = _num(trip.get("actual_layover_min"))

        if arrival is not None and layover is not None:
                lay_start = arrival
                lay_end = min(arrival + layover, cutoff)

                if lay_start <= cutoff and lay_end > lay_start:
                    ax.barh(
                        row,
                        lay_end - lay_start,
                        left=lay_start,
                        height=0.35,
                        alpha=0.45,
                        hatch="//",
                        label="Layover" if row == 0 else "",
                    )

    if not found:
        plt.close(fig)
        return _unavailable(
            "level4_trip_timeline",
            "Level 4 Bus Trip Timeline",
            "No bus trips have started by the selected time.",
        )

    ax.set_yticks(range(len(buses)))
    ax.set_yticklabels(buses)
    ax.set_xlim(0, cutoff)
    ax.set_xlabel("Simulation Time (minutes)")
    ax.set_ylabel("Bus")
    ax.set_title("Level 4 Bus Trip Timeline")
    ax.grid(axis="x", alpha=0.25)

    handles, labels = ax.get_legend_handles_labels()

    if handles:
        unique = dict(zip(labels, handles))
        ax.legend(unique.values(), unique.keys(), loc="best")

    return _finish(
        "level4_trip_timeline",
        "Level 4 Bus Trip Timeline",
        fig,
    )


# UI-C-12: Level 4 Headway Analysis

def plot_level4_headways(
    headways_data: Sequence[Mapping[str, Any]],
) -> FigureResult:

    if not headways_data:
        return _unavailable(
            "level4_headways",
            "Level 4 Headway Analysis",
            "No headway data is available.",
        )

    labels = []
    positions = []
    junction_ranges = []
    junction_means = []
    arrival_ranges = []
    arrival_means = []

    for row in headways_data:

        route = row.get("route_id", "Unknown")
        direction = row.get("direction", "Unknown")

        j_min = _num(row.get("jct_min"))
        j_max = _num(row.get("jct_max"))
        j_avg = _num(row.get("jct_avg"))

        a_min = _num(row.get("arr_min"))
        a_max = _num(row.get("arr_max"))
        a_avg = _num(row.get("arr_avg"))

        if j_avg is None:
            continue

        if j_min is None or j_max is None:
            continue

        if a_avg is None or a_min is None or a_max is None:
            continue
        labels.append(f"{route} {direction}")
        positions.append(len(labels) - 1)

        junction_ranges.append((j_min, j_max))
        junction_means.append(j_avg)

        arrival_ranges.append((a_min, a_max))
        arrival_means.append(a_avg)

    if not labels:
        return _unavailable(
            "level4_headways",
            "Level 4 Headway Analysis",
            "Requires at least 2 junction crossings.",
        )

    fig, axes = plt.subplots(1, 2, figsize=(13, 6))

    for ax, ranges, means, title in [
        (
            axes[0],
            junction_ranges,
            junction_means,
            "Junction Entry Headways",
        ),
        (
            axes[1],
            arrival_ranges,
            arrival_means,
            "Terminal Arrival Headways",
        ),
    ]:

        for position, (low, high), mean in zip(
            positions, ranges, means
        ):

            ax.hlines(
                position,
                low,
                high,
                linewidth=4,
            )

            ax.scatter(
                mean,
                position,
                marker="o",
                s=60,
            )

        ax.axvline(
            25.0,
            linestyle="--",
            label="Scheduled Headway: 25 min",
        )

        ax.set_yticks(positions)
        ax.set_yticklabels(labels)
        ax.set_xlabel("Headway (minutes)")
        ax.set_title(title)
        ax.grid(axis="x", alpha=0.25)
        ax.legend()

    return _finish(
        "level4_headways",
        "Level 4 Headway Analysis",
        fig,
    )


# UI-C-13: Level 4 Route Performance
def plot_level4_route_performance(
    trips: Sequence[Mapping[str, Any]],
    *,
    max_time_min=180.0,
) -> FigureResult:

    cutoff = _num(max_time_min)

    if cutoff is None:
        cutoff = 180.0

    if not trips:
        return _unavailable(
            "level4_route_performance",
            "Level 4 Route Performance",
            "No trip data is available.",
        )

    routes = ["R1", "R2", "R3"]

    completed = defaultdict(list)
    signal_waits = defaultdict(list)
    layovers = defaultdict(list)

    for trip in trips:

        route = trip.get("route_id")

        if route not in routes:
            continue

        dep = _num(trip.get("dep_time_min"))
        arrival = _num(trip.get("term_arr_min"))
        junction = _num(trip.get("jct_enter_min"))
        signal_wait = _num(trip.get("signal_wait_min"))
        layover = _num(trip.get("actual_layover_min"))

        if arrival is not None and arrival <= cutoff:
            if dep is not None and arrival >= dep:
                completed[route].append(arrival - dep)

            if layover is not None:
                layovers[route].append(layover)

        if (
            junction is not None
            and junction <= cutoff
            and signal_wait is not None
        ):
            signal_waits[route].append(signal_wait * 60)

    counts = []
    durations = []
    waits = []
    minimum_layovers = []

    for route in routes:

        counts.append(len(completed[route]))

        durations.append(
            fmean(completed[route])
            if completed[route]
            else None
        )

        waits.append(
            fmean(signal_waits[route])
            if signal_waits[route]
            else None
        )

        minimum_layovers.append(
            min(layovers[route])
            if layovers[route]
            else None
        )

    fig, axes = plt.subplots(2, 2, figsize=(12, 8))

    charts = [
        (axes[0, 0], counts, "Completed Trips", "Trips"),
        (axes[0, 1], durations, "Average Trip Duration", "Minutes"),
        (axes[1, 0], waits, "Average Signal Wait", "Seconds"),
        (axes[1, 1], minimum_layovers, "Minimum Layover", "Minutes"),
    ]

    for ax, values, title, unit in charts:

        for index, value in enumerate(values):

            if value is None:
                ax.text(
                    index,
                    0.03,
                    "N/A",
                    ha="center",
                    transform=ax.get_xaxis_transform(),
                )
            else:
                ax.bar(index, value)

        ax.set_xticks(range(len(routes)))
        ax.set_xticklabels(routes)
        ax.set_title(title)
        ax.set_ylabel(unit)
        ax.grid(axis="y", alpha=0.2)

    return _finish(
        "level4_route_performance",
        "Level 4 Route Performance",
        fig,
    )