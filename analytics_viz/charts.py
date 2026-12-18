from dataclasses import dataclass
from statistics import fmean, median, pstdev
from typing import Any, Mapping, Sequence

import matplotlib.pyplot as plt


@dataclass
class FigureResult:
    """Standard result returned by every chart function."""

    viz_id: str
    title: str
    figure: Any = None
    available: bool = True
    unavailable_reason: str = ""
    data_scope: str = "legacy"


def _unavailable(viz_id: str, title: str, reason: str) -> FigureResult:
    return FigureResult(
        viz_id=viz_id,
        title=title,
        figure=None,
        available=False,
        unavailable_reason=reason,
        data_scope="legacy",
    )


def _finish(viz_id: str, title: str, fig: Any) -> FigureResult:
    fig.tight_layout()
    return FigureResult(
        viz_id=viz_id,
        title=title,
        figure=fig,
        available=True,
        data_scope="legacy",
    )


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _valid_values(values: Sequence[Any]) -> list[float]:
    result = []
    for value in values:
        number = _number(value)
        if number is not None:
            result.append(number)
    return result


# UI-C-02: Scenario Comparison Bar Charts

def plot_scenario_comparison(
    scenario_metrics_map: Mapping[str, Any],
    metric_key: str,
) -> FigureResult:
    """Compare one metric across scenarios S0-S5."""

    if scenario_metrics_map.get("level_mode") == "level4":
        return _unavailable(
            "scenario_comparison",
            "Scenario Comparison",
            "S0-S5 scenarios are not supported in Level 4.",
        )

    scenarios = []

    for scenario_id, metrics in scenario_metrics_map.items():
        if not isinstance(metrics, Mapping):
            continue

        value = _number(metrics.get(metric_key))
        if value is not None:
            scenarios.append((scenario_id, value))

    if len(scenarios) < 2:
        return _unavailable(
            "scenario_comparison",
            "Scenario Comparison",
            "At least two scenarios with valid data are required.",
        )

    scenarios.sort(key=lambda item: item[0])
    names = [item[0] for item in scenarios]
    values = [item[1] for item in scenarios]

    fig, ax = plt.subplots(figsize=(9, 5))
    bars = ax.bar(names, values)

    ax.set_title(f"Scenario Comparison: {metric_key}")
    ax.set_xlabel("Scenario")
    ax.set_ylabel(metric_key.replace("_", " ").title())
    ax.grid(axis="y", alpha=0.25)

    for bar, value in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height(),
            f"{value:.2f}",
            ha="center",
            va="bottom",
        )

    return _finish(
        "scenario_comparison",
        "Scenario Comparison",
        fig,
    )


# UI-C-03: Passenger Waiting-Time Charts

def plot_passenger_waiting_distribution(
    passengers: Sequence[Mapping[str, Any]],
    metrics: Mapping[str, Any],
) -> FigureResult:
    """Show the distribution of passenger waiting times."""

    if not passengers:
        return _unavailable(
            "passenger_waiting",
            "Passenger Waiting-Time Distribution",
            "No passenger data is available.",
        )

    waiting_times = []
    unboarded_count = 0

    for passenger in passengers:
        arrival = _number(passenger.get("arrival_time_min"))
        boarding = _number(passenger.get("boarding_time_min"))

        if boarding is None:
            unboarded_count += 1
            continue

        if arrival is None:
            continue

        wait = boarding - arrival

        if wait >= 0:
            waiting_times.append(wait)
    if not waiting_times:
        return _unavailable(
            "passenger_waiting",
            "Passenger Waiting-Time Distribution",
            "No valid boarded passenger waiting times are available.",
        )

    avg_wait = _number(metrics.get("avg_waiting_time_min"))
    mean_wait = fmean(waiting_times)
    median_wait = median(waiting_times)

    fig, ax = plt.subplots(figsize=(9, 5))

    ax.hist(
        waiting_times,
        bins="auto",
        edgecolor="black",
        alpha=0.75,
    )

    ax.axvline(
        mean_wait,
        linestyle="--",
        linewidth=2,
        label=f"Mean: {mean_wait:.2f} min",
    )

    ax.axvline(
        median_wait,
        linestyle=":",
        linewidth=2,
        label=f"Median: {median_wait:.2f} min",
    )

    if avg_wait is not None:
        ax.axvline(
            avg_wait,
            linestyle="-.",
            label=f"Reported average: {avg_wait:.2f} min",
        )

    ax.set_title("Passenger Waiting-Time Distribution")
    ax.set_xlabel("Waiting Time (minutes)")
    ax.set_ylabel("Number of Passengers")
    ax.legend()

    ax.text(
        0.98,
        0.95,
        f"Unboarded passengers: {unboarded_count}",
        transform=ax.transAxes,
        ha="right",
        va="top",
    )
    return _finish(
        "passenger_waiting",
        "Passenger Waiting-Time Distribution",
        fig,
    )


# UI-C-04: Journey-Time Charts

def plot_journey_time_analysis(
    passengers: Sequence[Mapping[str, Any]],
    metrics: Mapping[str, Any],
) -> FigureResult:
    """Show journey-time distribution and its components."""

    if not passengers:
        return _unavailable(
            "journey_time",
            "Passenger Journey-Time Analysis",
            "No passenger data is available.",
        )

    completed = [
        passenger
        for passenger in passengers
        if passenger.get("status") == "completed"
    ]

    journey_times = []
    in_vehicle_times = []

    for passenger in completed:
        arrival = _number(passenger.get("arrival_time_min"))
        boarding = _number(passenger.get("boarding_time_min"))
        alighting = _number(passenger.get("alighting_time_min"))

        if arrival is None or boarding is None or alighting is None:
            continue

        journey = alighting - arrival
        in_vehicle = alighting - boarding

        if journey >= 0 and in_vehicle >= 0:
            journey_times.append(journey)
            in_vehicle_times.append(in_vehicle)

    if not journey_times:
        return _unavailable(
            "journey_time",
            "Passenger Journey-Time Analysis",
            "No completed passenger journeys are available.",
        )

    avg_wait = _number(metrics.get("avg_waiting_time_min"))
    avg_vehicle = _number(metrics.get("avg_in_vehicle_time_min"))
    avg_journey = _number(metrics.get("avg_journey_time_min"))
    p95 = _number(metrics.get("p95_journey_time_min"))

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    axes[0].hist(
        journey_times,
        bins="auto",
        edgecolor="black",
        alpha=0.75,
    )

    if avg_journey is not None:
        axes[0].axvline(
            avg_journey,
            linestyle="--",
            label=f"Average: {avg_journey:.2f} min",
        )

    if p95 is not None:
        axes[0].axvline(
            p95,
            linestyle=":",
            label=f"P95: {p95:.2f} min",
        )

    axes[0].set_title("Journey-Time Distribution")
    axes[0].set_xlabel("Journey Time (minutes)")
    axes[0].set_ylabel("Number of Passengers")
    axes[0].legend()

    if avg_wait is not None and avg_vehicle is not None:
        axes[1].bar(
            ["Average Journey"],
            [avg_wait],
            label="Waiting Time",
        )
        axes[1].bar(
            ["Average Journey"],
            [avg_vehicle],
            bottom=[avg_wait],
            label="In-Vehicle Time",
        )

    axes[1].set_title("Average Journey Breakdown")
    axes[1].set_ylabel("Time (minutes)")
    axes[1].legend()
    return _finish(
        "journey_time",
        "Passenger Journey-Time Analysis",
        fig,
    )


# UI-C-05: Passenger Service & Completion Charts

def plot_passenger_completion(
    metrics: Mapping[str, Any],
) -> FigureResult:
    """Show passenger service counts and completion rate."""

    arrived = _number(metrics.get("arrived_passengers"))

    if arrived is None or arrived <= 0:
        return _unavailable(
            "passenger_completion",
            "Passenger Service and Completion",
            "No arrived passengers are available.",
        )

    keys = [
        "boarded_passengers",
        "completed_passengers",
        "waiting_passengers",
        "unboarded_passengers",
    ]

    labels = [
        "Boarded",
        "Completed",
        "Waiting",
        "Unboarded",
    ]

    values = [
        max(0, _number(metrics.get(key)) or 0)
        for key in keys
    ]

    completed = _number(metrics.get("completed_passengers")) or 0
    completion_rate = (completed / arrived) * 100

    fig, axes = plt.subplots(1, 2, figsize=(11, 5))

    axes[0].barh(labels, values)
    axes[0].set_title("Passenger Service Counts")
    axes[0].set_xlabel("Passengers")

    axes[1].bar(
        ["Completion Rate", "Remaining"],
        [completion_rate, 100 - completion_rate],
    )
    axes[1].set_ylim(0, 100)
    axes[1].set_ylabel("Percentage")
    axes[1].set_title(
        f"Completion Rate: {completion_rate:.1f}%"
    )

    return _finish(
        "passenger_completion",
        "Passenger Service and Completion",
        fig,
    )


# UI-C-06: Bus Delay Charts

def plot_bus_delay_by_segment(
    segment_traversals: Sequence[Mapping[str, Any]],
) -> FigureResult:
    """Compare signal and non-signal delay across corridor segments."""

    if not segment_traversals:
        return _unavailable(
            "bus_delay",
            "Bus Delay by Segment",
            "No segment traversal data is available.",
        )

    grouped: dict[int, dict[str, list[float]]] = {}

    for row in segment_traversals:
        index = _number(row.get("segment_index"))
        total_time = _number(row.get("total_time_min"))
        scheduled = _number(row.get("scheduled_time_min"))
        signal = _number(row.get("signal_delay_min"))

        if index is None or total_time is None or scheduled is None:
            continue

        segment = int(index)
        total_delay = max(0, total_time - scheduled)
        signal_delay = max(0, signal or 0)
        non_signal_delay = max(0, total_delay - signal_delay)

        if segment not in grouped:
            grouped[segment] = {
                "signal": [],
                "non_signal": [],
            }

        grouped[segment]["signal"].append(signal_delay)
        grouped[segment]["non_signal"].append(non_signal_delay)

    if not grouped:
        return _unavailable(
            "bus_delay",
            "Bus Delay by Segment",
            "No valid segment delay values are available.",
        )

    indices = sorted(grouped)

    signal_means = [
        fmean(grouped[i]["signal"])
        for i in indices
    ]

    non_signal_means = [
        fmean(grouped[i]["non_signal"])
        for i in indices
    ]

    labels = [f"Segment {i}" for i in indices]

    fig, ax = plt.subplots(figsize=(12, 5))

    ax.bar(
        labels,
        signal_means,
        label="Signal Delay",
    )

    ax.bar(
        labels,
        non_signal_means,
        bottom=signal_means,
        label="Non-Signal Delay",
    )

    ax.set_title("Average Bus Delay by Segment")
    ax.set_xlabel("Corridor Segment")
    ax.set_ylabel("Average Delay (minutes)")
    ax.tick_params(axis="x", rotation=45)
    ax.legend()

    return _finish(
        "bus_delay",
        "Bus Delay by Segment",
        fig,
    )


# UI-C-07: Headway Analysis (Legacy Corridor)

def plot_legacy_headway_analysis(
    events_or_traversals: Sequence[Mapping[str, Any]],
    metrics: Mapping[str, Any],
) -> FigureResult:
    """Show actual departure gaps at ST01 and ST20."""
    if not events_or_traversals:
        return _unavailable(
            "legacy_headway",
            "Legacy Headway Analysis",
            "No departure or traversal data is available.",
        )

    departures: dict[str, list[float]] = {
        "ST01 Outbound": [],
        "ST20 Inbound": [],
    }

    for row in events_or_traversals:
        event_type = row.get("event_type")

        if event_type is not None and event_type != "bus_departure":
            continue

        stop_id = row.get("stop_id") or row.get("from_stop_id")
        direction = str(row.get("direction", "")).lower()

        time_value = _number(
            row.get("time_min")
            if row.get("time_min") is not None
            else row.get("entry_time_min")
        )

        if time_value is None:
            continue

        if stop_id == "ST01" and (
            not direction or direction == "outbound"
        ):
            departures["ST01 Outbound"].append(time_value)

        elif stop_id == "ST20" and (
            not direction or direction == "inbound"
        ):
            departures["ST20 Inbound"].append(time_value)

    gaps_by_stop = {}

    for label, times in departures.items():
        times.sort()

        if len(times) >= 2:
            gaps_by_stop[label] = [
                current - previous
                for previous, current in zip(times, times[1:])
            ]

    if not gaps_by_stop:
        return _unavailable(
            "legacy_headway",
            "Legacy Headway Analysis",
            "At least two departures at ST01 or ST20 are required.",
        )

    fig, ax = plt.subplots(figsize=(10, 5))

    for label, gaps in gaps_by_stop.items():
        mean_gap = fmean(gaps)
        ax.plot(
            range(1, len(gaps) + 1),
            gaps,
            marker="o",
            label=f"{label} (mean: {mean_gap:.2f} min)",
        )

        ax.axhline(
            mean_gap,
            linestyle="--",
            alpha=0.6,
        )

    reported_cv = _number(metrics.get("headway_cv"))

    if reported_cv is not None:
        ax.text(
            0.98,
            0.95,
            f"Reported Headway CV: {reported_cv:.4f}",
            transform=ax.transAxes,
            ha="right",
            va="top",
        )

    ax.set_title("Legacy Corridor Departure Headways")
    ax.set_xlabel("Departure Gap Number")
    ax.set_ylabel("Headway (minutes)")
    ax.legend()
    ax.grid(alpha=0.25)

    return _finish(
        "legacy_headway",
        "Legacy Headway Analysis",
        fig,
    )


# UI-C-08: Time-Series Charts

def plot_corridor_timeseries(
    queues: Sequence[Mapping[str, Any]],
    positions: Sequence[Mapping[str, Any]],
) -> FigureResult:
    """Show total passenger queues and average bus load factor over time."""

    if not queues and not positions:
        return _unavailable(
            "corridor_timeseries",
            "Corridor Time Series",
            "Queue and bus position tables are both empty.",
        )

    queue_by_time: dict[float, float] = {}

    for row in queues:
        time_value = _number(row.get("time_min"))
        count = _number(row.get("total_queue_count"))

        if time_value is None or count is None:
            continue

        queue_by_time[time_value] = (
            queue_by_time.get(time_value, 0) + count
        )

    load_by_time: dict[float, list[float]] = {}

    for row in positions:
        time_value = _number(row.get("time_min"))
        passengers = _number(row.get("passenger_count"))
        capacity = _number(row.get("capacity"))

        if (
            time_value is None
            or passengers is None
            or capacity is None
            or capacity <= 0
        ):
            continue

        load_by_time.setdefault(time_value, []).append(
            passengers / capacity
        )

    fig, axes = plt.subplots(2, 1, figsize=(10, 8))

    if queue_by_time:
        queue_times = sorted(queue_by_time)
        queue_values = [queue_by_time[t] for t in queue_times]
        axes[0].plot(
            queue_times,
            queue_values,
            marker="o",
        )
    else:
        axes[0].text(
            0.5, 0.5,
            "Queue data unavailable",
            ha="center",
            transform=axes[0].transAxes,
        )

    axes[0].set_title("Total Passenger Queue Over Time")
    axes[0].set_xlabel("Time (minutes)")
    axes[0].set_ylabel("Passengers in Queue")
    axes[0].set_xlim(0, 180)
    axes[0].grid(alpha=0.25)

    if load_by_time:
        load_times = sorted(load_by_time)
        load_values = [
            fmean(load_by_time[t])
            for t in load_times
        ]

        axes[1].plot(
            load_times,
            load_values,
            marker="o",
        )
    else:
        axes[1].text(
            0.5, 0.5,
            "Bus position data unavailable",
            ha="center",
            transform=axes[1].transAxes,
        )

    axes[1].set_title("Average Bus Load Factor Over Time")
    axes[1].set_xlabel("Time (minutes)")
    axes[1].set_ylabel("Load Factor")
    axes[1].set_xlim(0, 180)
    axes[1].grid(alpha=0.25)

    return _finish(
        "corridor_timeseries",
        "Corridor Time Series",
        fig,
    )
# UI-C-09: Route Comparison Charts

def plot_route_comparison(
    records: Sequence[Mapping[str, Any]],
    *,
    level_mode: str,
) -> FigureResult:
    """Compare route performance using available journey records."""

    if not records:
        return _unavailable(
            "route_comparison",
            "Route Comparison",
            "No route records are available.",
        )

    grouped = {}

    for row in records:
        route = row.get("route_id") or row.get("direction")

        if route is None:
            continue

        grouped.setdefault(str(route), {
            "journey_times": [],
            "waiting_times": [],
            "delays": [],
            "completed": 0,
            "total": 0,
        })

        item = grouped[str(route)]
        item["total"] += 1

        status = str(row.get("status", "")).lower()

        if status == "completed":
            item["completed"] += 1

        journey = _number(row.get("journey_time_min"))
        if journey is None:
            journey = _number(row.get("total_time_min"))
        if journey is None:
            dep_t = _number(row.get("dep_time_min"))
            arr_t = _number(row.get("term_arr_min"))
            if dep_t is not None and arr_t is not None and arr_t >= dep_t:
                journey = arr_t - dep_t
        waiting = _number(row.get("waiting_time_min"))
        delay = _number(row.get("delay_min"))
        if delay is None:
            delay = _number(row.get("signal_delay_min"))
        if delay is None:
            delay = _number(row.get("signal_wait_min"))

        if journey is not None and journey >= 0:
            item["journey_times"].append(journey)

        if waiting is not None and waiting >= 0:
            item["waiting_times"].append(waiting)

        if delay is not None and delay >= 0:
            item["delays"].append(delay)

    if not grouped:
        return _unavailable(
            "route_comparison",
            "Route Comparison",
            "No valid route identifiers were found.",
        )

    routes = sorted(grouped)

    metrics = [
        ("journey_times", "Average Journey Time", "Minutes"),
        ("waiting_times", "Average Waiting Time", "Minutes"),
        ("delays", "Average Delay", "Minutes"),
    ]

    fig, axes = plt.subplots(1, 3, figsize=(15, 5))

    for ax, (key, title, unit) in zip(axes, metrics):
        values = []

        for route in routes:
            samples = grouped[route][key]
            values.append(fmean(samples) if samples else 0)

        ax.bar(routes, values)
        ax.set_title(title)
        ax.set_ylabel(unit)
        ax.tick_params(axis="x", rotation=30)
        ax.grid(axis="y", alpha=0.25)

    fig.suptitle(f"Route Comparison ({level_mode})")

    return _finish(
        "route_comparison",
        "Route Comparison",
        fig,
    )
# UI-C-14: Operational Summary Charts

def plot_operational_summary(
    data,
    *,
    level_mode: str,
) -> FigureResult:
    """Plot operational time components as a 100% stacked horizontal bar."""

    if not data:
        return _unavailable(
            "operational_summary",
            "Operational Summary",
            "No operational data is available.",
        )

    mode = str(level_mode).upper()

    if mode in ("L1", "L2", "L3", "LEGACY", "STRAIGHT", "L_SHAPED", "T_JUNCTION"):
        labels = ["Travel", "Signal", "Dwell"]

        travel = 0.0
        signal = 0.0
        dwell = 0.0

        breakdown = None
        if isinstance(data, Mapping):
            rows = data.get("segment_traversals") or []
            breakdown = data.get("breakdown")
        else:
            rows = data if isinstance(data, Sequence) else []

        for row in rows:
            travel += _number(row.get("travel_time_min")) or 0.0
            signal += _number(row.get("signal_delay_min")) or 0.0
            dwell += _number(row.get("dwell_time_min")) or 0.0

        if dwell == 0.0 and isinstance(breakdown, Mapping):
            avg_dwell_s = _number(breakdown.get("avg_dwell_s"))
            if avg_dwell_s is not None and avg_dwell_s > 0 and rows:
                dwell = (avg_dwell_s / 60.0) * len(rows)

        values = [travel, signal, dwell]
        subtitle = (
            "Shares = component time / total cycle time × 100"
        )

    elif mode in ("L4", "LEVEL4", "X_JUNCTION"):
        labels = [
            "Transit",
            "Dwell",
            "Signal Wait",
            "Layover",
        ]

        transit = 0.0
        signal = 0.0
        layover = 0.0
        dwell = 0.0

        rows = data if isinstance(data, Sequence) else []

        for row in rows:
            dep = _number(row.get("dep_time_min"))
            arr = _number(row.get("term_arr_min"))
            wait = _number(row.get("signal_wait_min")) or 0.0
            lay = _number(row.get("actual_layover_min"))
            stops = _number(row.get("stops_count"))
            if stops is None:
                # Level 4 one-way trips have 4 intermediate stops (4 × 0.75 min = 3.0 min)
                stops = 4.0

            dwell_trip = max(0.0, stops) * 0.75
            dwell += dwell_trip

            if wait >= 0:
                signal += wait

            if dep is not None and arr is not None and arr >= dep:
                transit += max(0.0, (arr - dep) - dwell_trip - max(0.0, wait))

            if lay is not None and lay >= 0:
                layover += lay

        values = [transit, dwell, signal, layover]
        subtitle = (
            "Shares = component time / total cycle time × 100; "
            "Dwell = 0.75 min × 4 intermediate stops"
        )

    else:
        return _unavailable(
            "operational_summary",
            "Operational Summary",
            f"Unsupported level_mode: {level_mode}",
        )

    total = sum(values)

    if total <= 0:
        return _unavailable(
            "operational_summary",
            "Operational Summary",
            "Total operational time must be greater than zero.",
        )

    percentages = [
        value / total * 100.0
        for value in values
    ]

    fig, ax = plt.subplots(figsize=(10, 3.5))

    left = 0.0

    for label, percentage in zip(labels, percentages):
        ax.barh(
            ["Operational Time"],
            [percentage],
            left=left,
            label=f"{label}: {percentage:.1f}%",
        )
        left += percentage

    ax.set_xlim(0, 100)
    ax.set_xlabel("Percentage of Total Operational Time (%)")
    ax.set_title("Operational Summary")
    ax.text(
        0.5,
        -0.35,
        subtitle,
        transform=ax.transAxes,
        ha="center",
        fontsize=9,
    )
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.55), ncol=2)
    ax.grid(axis="x", alpha=0.25)

    return _finish(
        "operational_summary",
        "Operational Summary",
        fig,
    )



