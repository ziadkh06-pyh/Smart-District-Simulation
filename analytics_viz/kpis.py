from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class KpiCardSpec:
    """A single KPI card ready for display."""

    kpi_id: str
    label: str
    value_display: str
    raw_value: Any
    unit: str
    delta_display: str
    scope_tag: str
    available: bool
    note: str


def _format_value(value: Any, unit: str = "") -> str:
    """Format a KPI value without converting missing data to zero."""

    if value is None:
        return "N/A"

    if isinstance(value, bool):
        return str(value)

    if isinstance(value, int):
        return f"{value:,}{unit}"

    if isinstance(value, float):
        return f"{value:,.2f}{unit}"

    return f"{value}{unit}"


def _make_card(
    kpi_id: str,
    label: str,
    value: Any,
    unit: str,
    scope_tag: str,
    note: str = "",
    delta_display: str = "—",
) -> KpiCardSpec:
    """Create one KPI card."""

    available = value is not None

    return KpiCardSpec(
        kpi_id=kpi_id,
        label=label,
        value_display=_format_value(value, unit),
        raw_value=value,
        unit=unit,
        delta_display=delta_display if available else "N/A",
        scope_tag=scope_tag,
        available=available,
        note=note if available else (note or "Data is not available."),
    )


def _calculate_delta(value: Any, baseline_value: Any) -> str:
    """Calculate percentage change compared with the baseline."""

    if value is None or baseline_value is None:
        return "N/A"

    try:
        baseline = float(baseline_value)
        current = float(value)

        if baseline == 0:
            return "N/A"

        change = ((current - baseline) / abs(baseline)) * 100
        return f"{change:+.1f}% vs S0"

    except (TypeError, ValueError):
        return "N/A"


def build_legacy_kpi_cards(
    metrics: Mapping[str, Any],
    breakdown: Mapping[str, Any],
    baseline_metrics: Mapping[str, Any] | None = None,
) -> list[KpiCardSpec]:
    """
    Build KPI cards for Levels 1-3.

    Uses simulation metrics and operational breakdown data.
    """

    baseline_metrics = baseline_metrics or {}
    scope = "Levels 1-3"

    kpis = [
        ("avg_waiting_time_min", "Average Waiting Time", " min",
         "Average passenger waiting time."),

        ("avg_journey_time_min", "Average Journey Time", " min",
         "Average passenger journey time."),

        ("completed_passengers", "Completed Passengers", "",
         "Number of passengers who completed their journeys."),

        ("arrived_passengers", "Arrived Passengers", "",
         "Number of passengers who arrived."),

        ("avg_bus_delay_min", "Average Bus Delay", " min",
         "Average bus delay."),

        ("headway_cv", "Headway Variation (CV)", "",
         "Variation in time gaps between buses."),

        ("load_factor", "Average Bus Load Factor", "",
         "Average bus passenger load factor."),
    ]

    cards = []

    for key, label, unit, note in kpis:
        value = metrics.get(key)

        cards.append(
            _make_card(
                kpi_id=key,
                label=label,
                value=value,
                unit=unit,
                scope_tag=scope,
                note=note,
                delta_display=_calculate_delta(
                    value, baseline_metrics.get(key)
                ),
            )
        )

    breakdown_kpis = [
        ("avg_signal_delay_s", "Average Signal Delay", " s"),
        ("avg_dwell_s", "Average Dwell Time", " s"),
    ]

    for key, label, unit in breakdown_kpis:
        cards.append(
            _make_card(
                kpi_id=key,
                label=label,
                value=breakdown.get(key),
                unit=unit,
                scope_tag=scope,
                note="Operational breakdown metric.",
            )
        )

    return cards


def build_level4_kpi_cards(
    l4_metrics: Mapping[str, Any],
    *,
    scope: str = "so_far",
) -> list[KpiCardSpec]:
    """
    Build KPI cards for the independent Level 4 engine.
    Passenger KPIs are explicitly unavailable in Level 4.
    """

    scope_tag = f"Level 4 - {scope}"

    operational_kpis = [
        ("active_buses", "Active Buses", "",
         "Number of buses currently active."),

        ("total_buses", "Total Buses", "",
         "Total number of buses."),

        ("layover_buses", "Buses in Layover", "",
         "Number of buses in terminal layover."),

        ("departed_trips_by_time", "Departed Trips", "",
         "Trips departed by the selected time."),

        ("completed_trips", "Completed Trips", "",
         "Number of completed bus trips."),

        ("avg_signal_wait_s", "Average Signal Waiting", " s",
         "Average waiting time at the junction signal."),

        ("min_layover_min", "Minimum Layover", " min",
         "Minimum terminal layover duration."),
    ]

    cards = []

    for key, label, unit, note in operational_kpis:
        cards.append(
            _make_card(
                kpi_id=key,
                label=label,
                value=l4_metrics.get(key),
                unit=unit,
                scope_tag=scope_tag,
                note=note,
            )
        )

    # Passenger KPIs do not exist in the Level 4 engine.
    unavailable_passenger_kpis = [
        ("avg_waiting_time_min", "Average Passenger Waiting Time", " min"),
        ("avg_journey_time_min", "Average Passenger Journey Time", " min"),
        ("completed_passengers", "Completed Passengers", ""),
    ]

    for key, label, unit in unavailable_passenger_kpis:
        cards.append(
            _make_card(
                kpi_id=key,
                label=label,
                value=None,
                unit=unit,
                scope_tag=scope_tag,
                note="Passenger metrics are not supported by Level 4.",
            )
        )

    return cards