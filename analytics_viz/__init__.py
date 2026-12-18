from .charts import (
    FigureResult,
    plot_scenario_comparison,
    plot_passenger_waiting_distribution,
    plot_journey_time_analysis,
    plot_passenger_completion,
    plot_bus_delay_by_segment,
    plot_legacy_headway_analysis,
    plot_corridor_timeseries,
    plot_route_comparison,
    plot_operational_summary,
)

from .kpis import (
    KpiCardSpec,
    build_legacy_kpi_cards,
    build_level4_kpi_cards,
)

from .level4_charts import (
    plot_level4_signal_analysis,
    plot_level4_trip_timeline,
    plot_level4_headways,
    plot_level4_route_performance,
)
from .loaders import (
    load_legacy_bundle,
    load_level4_bundle,
    normalize_legacy_run,
    normalize_level4_run,
)