from __future__ import annotations

import inspect
from types import SimpleNamespace

from platform_shell.level5_adapter import Level5WorkspaceAdapter
from platform_shell.live_dashboard import UnifiedLiveDashboard


class _DashboardStub:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.passenger_view: dict[str, object] = {}

    def set_value(self, key: str, value: str) -> None:
        self.values[key] = value

    def set_level5_passenger_view(self, **kwargs: object) -> None:
        self.passenger_view = kwargs


def test_level5_dashboard_contains_only_the_passenger_and_bus_sections() -> None:
    """Guard the Level 5 widget builder against reintroducing removed traffic rows."""
    source = inspect.getsource(UnifiedLiveDashboard._build_level5_status)
    for retained in (
        "Passenger Overview",
        "Total Waiting Passengers",
        "Total Onboard Passengers",
        "Bus Line Operations",
        '"B1"',
        '"B2"',
        '"B3"',
    ):
        assert retained in source

    for removed in (
        "Passengers Waiting at Each Stop",
        "Passengers Inside Each Bus Line",
        "Walking Passengers (Estimated)",
        "Avg Elapsed Wait — Current Stop Queues (s)",
        "Passengers on Buses",
        "Passengers Waiting at Stops",
        "Traffic and Signals",
        "Network profile",
        "Cars in Network",
        "Average Car Speed",
        "Average Bus Speed",
        "Vehicles below 0.3 m/s",
        "Signal Controllers",
        "Onboard not individually identified",
    ):
        assert removed not in source

    assert "pax_grid.columnconfigure(c, weight=1, uniform=\"pax_kpi\")" in source
    assert source.count('("Total ') == 2


def test_waiting_stop_detail_separates_stop_ids_from_counts() -> None:
    assert Level5WorkspaceAdapter._format_top_stops({"BS02": 2, "BS03": 5, "BS04": 4}) == (
        "Stop BS03 — 5 waiting\nStop BS04 — 4 waiting\nStop BS02 — 2 waiting\nTotal waiting: 11"
    )
    assert Level5WorkspaceAdapter._format_top_stops({"BS03": 0}) == "No passengers waiting\nTotal waiting: 0"
    assert Level5WorkspaceAdapter._format_top_stops(None) == "—"


def test_waiting_section_shows_every_nonzero_stop_in_stable_order_and_checks_total() -> None:
    text = Level5WorkspaceAdapter._format_top_stops(
        {"BS03": 4, "BS01": 4, "BS05": 1, "BS02": 2, "BS04": 3},
        expected_total=14,
    )
    assert text == (
        "Stop BS01 — 4 waiting\n"
        "Stop BS03 — 4 waiting\n"
        "Stop BS04 — 3 waiting\n"
        "Stop BS02 — 2 waiting\n"
        "Stop BS05 — 1 waiting\n"
        "Total waiting: 14"
    )
    assert "+" not in text and "more" not in text
    assert Level5WorkspaceAdapter._format_top_stops({"BS03": 2}, expected_total=3).endswith(
        "Stop total: 2 · Dashboard total: 3 (mismatch)"
    )


def test_onboard_detail_separates_vehicle_ids_from_occupancy() -> None:
    passengers = SimpleNamespace(
        onboard_by_bus={"B3_5": 5, "B1_1": 2},
        onboard_pax=7,
        known_onboard_pax=7,
        unknown_onboard_pax=0,
    )
    assert Level5WorkspaceAdapter._format_bus_occupancy(passengers) == (
        "Bus B3_5 — 5 onboard\nBus B1_1 — 2 onboard\nTotal onboard: 7"
    )
    aggregate_only = SimpleNamespace(
        onboard_by_bus={"B3_2": 4, "B1_1": 0, "B2_7": 2, "B1_2": 3, "B2_8": 2, "B3_9": 1},
        onboard_pax=12,
        known_onboard_pax=0,
        unknown_onboard_pax=12,
    )
    assert Level5WorkspaceAdapter._format_bus_occupancy(aggregate_only) == (
        "Bus B3_2 — 4 onboard\n"
        "Bus B1_2 — 3 onboard\n"
        "Bus B2_7 — 2 onboard\n"
        "Bus B2_8 — 2 onboard\n"
        "Bus B3_9 — 1 onboard\n"
        "Total onboard: 12"
    )
    assert "+" not in Level5WorkspaceAdapter._format_bus_occupancy(aggregate_only)
    assert Level5WorkspaceAdapter._format_bus_occupancy(
        SimpleNamespace(onboard_by_bus={"B1_1": 2}, onboard_pax=3)
    ).endswith("Bus total: 2 · Dashboard total: 3 (mismatch)")
    assert Level5WorkspaceAdapter._format_bus_occupancy(
        SimpleNamespace(onboard_by_bus={"B1_1": 0, "B2_1": 0}, onboard_pax=0)
    ) == "No passengers onboard\nTotal onboard: 0"
    assert Level5WorkspaceAdapter._format_bus_occupancy(
        SimpleNamespace(onboard_by_bus=None, onboard_pax=5, known_onboard_pax=0, unknown_onboard_pax=5)
    ) == "Per-bus counts unavailable\nTotal onboard: 5"
    assert Level5WorkspaceAdapter._format_bus_occupancy(
        SimpleNamespace(onboard_by_bus=None, onboard_pax=None)
    ) == "—"


def test_passenger_values_preserve_unavailable_and_original_snapshot_sources() -> None:
    dashboard = _DashboardStub()
    passengers = SimpleNamespace(
        waiting_pax=3,
        onboard_pax=2,
        walking_pax=None,
        unknown_onboard_pax=1,
        live_avg_wait_s=None,
        waiting_by_stop={"BS03": 3},
        onboard_by_bus={"B2_4": 2},
        known_onboard_pax=2,
        reconciliation_complete=False,
    )

    Level5WorkspaceAdapter._sync_passenger_panel(
        dashboard,
        SimpleNamespace(passengers=passengers, passenger_error=None),
        passenger_mode_enabled=True,
    )

    assert dashboard.values["pax_waiting"] == "3"
    assert dashboard.values["pax_onboard"] == "2"
    assert "pax_walking" not in dashboard.values
    assert "pax_live_wait" not in dashboard.values
    assert "pax_stops" not in dashboard.values
    assert "pax_bus_occ" not in dashboard.values
    assert dashboard.passenger_view["badge_text"] == "● Counts incomplete"


def test_passenger_totals_require_matching_authoritative_breakdown_sums() -> None:
    dashboard = _DashboardStub()
    passengers = SimpleNamespace(
        waiting_pax=5,
        waiting_by_stop={"BS01": 2, "BS02": 3},
        onboard_pax=4,
        onboard_by_bus={"B1_1": 4},
        reconciliation_complete=True,
    )
    Level5WorkspaceAdapter._sync_passenger_panel(
        dashboard, SimpleNamespace(passengers=passengers, passenger_error=None)
    )
    assert dashboard.values["pax_waiting"] == "5"
    assert dashboard.values["pax_onboard"] == "4"

    passengers.waiting_pax = 6
    passengers.onboard_by_bus = None
    Level5WorkspaceAdapter._sync_passenger_panel(
        dashboard, SimpleNamespace(passengers=passengers, passenger_error=None)
    )
    assert dashboard.values["pax_waiting"] == "—"
    assert dashboard.values["pax_onboard"] == "—"

    Level5WorkspaceAdapter._sync_passenger_panel(
        dashboard, SimpleNamespace(passengers=passengers, passenger_error="observation error")
    )
    assert dashboard.values["pax_waiting"] == "—"
    assert dashboard.values["pax_onboard"] == "—"
