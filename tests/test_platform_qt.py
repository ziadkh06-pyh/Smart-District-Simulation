"""PySide6 shell foundation (Phase 1): offscreen widget tests only.

No SUMO, no simulation, no legacy Tk widgets are started. The Qt
application runs with the offscreen platform plugin.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

_VIEWER_DIR = (
    Path(__file__).resolve().parents[1]
    / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
)
for _p in (str(_VIEWER_DIR),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from platform_qt import theme  # noqa: E402
from platform_qt.shell import NAV_ITEMS, SmartDistrictQtWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(theme.build_stylesheet())
    yield app


@pytest.fixture()
def window(qapp):
    win = SmartDistrictQtWindow()
    win.show()
    qapp.processEvents()
    yield win
    win.close()
    win.deleteLater()
    qapp.processEvents()


def _buttons(widget, text: str) -> list[QPushButton]:
    return [
        w for w in widget.findChildren(QPushButton)
        if text in w.text()
    ]


def test_shell_initialization(window):
    assert window.windowTitle() == "Smart District Mobility Lab"
    # Analytics/comparison/reports pages are lazy (startup performance): they
    # register in pages on first access/navigation, after which all NAV_ITEMS exist.
    _ = window.results_page
    _ = window.comparison_page
    _ = window.reports_page
    assert set(window.pages) == {pid for pid, _label, _glyph in NAV_ITEMS}
    assert window.current_page_id == "home"
    assert window.minimumWidth() >= 1000


def test_navigation_all_destinations_and_active_state(window, qapp):
    for page_id, _label, _glyph in NAV_ITEMS:
        window.navigate(page_id)
        qapp.processEvents()
        assert window.current_page_id == page_id
        # Stage 5.3-A: home/simulation are scroll-wrapped in the stack;
        # _stack_widgets maps page ids to the actual stack children.
        assert window._stack.currentWidget() is window._stack_widgets[page_id]
        for pid, btn in window._nav_buttons.items():
            assert btn.property("active") == ("true" if pid == page_id else "false")
            assert btn.isChecked() == (pid == page_id)


def test_simulation_center_opens_and_level5_goes_to_scenario_center(window, qapp):
    window.navigate("simulation")
    qapp.processEvents()
    page = window.simulation_page
    assert page.at_scenario_center()


def test_scenario_center_cards(window, qapp):
    window.navigate("simulation")
    page = window.simulation_page
    page.show_scenario_center()
    qapp.processEvents()
    center = page.center
    assert center.launch_button.isEnabled()
    assert center.scenario_id == "F3"
    assert center.launch_button.text() == "Run Normal Day"
    # Internal scenario ID is unchanged by the display-wording cleanup.
    assert center.scenario_id == "F3"
    assert center.planned_buttons == []
    visible_text = " ".join(w.text() for w in center.findChildren(type(center.launch_button)))
    assert "Morning Rush" not in visible_text and "Evening Rush" not in visible_text
    assert "07:00" not in visible_text and "10:00" not in visible_text
    assert not center.notice_label.isVisible()


def test_scenario_center_has_exact_independent_demand_scenarios(window, qapp):
    window.navigate("simulation")
    qapp.processEvents()
    center = window.simulation_page.center
    assert tuple(center.scenario_buttons) == ("F3", "HIGH_PASSENGER_DEMAND", "HIGH_CAR_DEMAND")
    assert tuple(center.increase_spins) == ("HIGH_PASSENGER_DEMAND", "HIGH_CAR_DEMAND")
    assert all(spin.value() == 50 for spin in center.increase_spins.values())
    visible_labels = [label.text() for label in center.findChildren(QLabel) if label.isVisible()]
    assert sum("Normal Day — Full-Day Traffic & Transit" in text for text in visible_labels) == 1
    assert sum("High Passenger Demand" in text for text in visible_labels) == 1
    assert sum("High Car Demand" in text for text in visible_labels) == 1


def test_high_demand_selection_starts_viewer_with_selected_configuration(window, qapp):
    from types import SimpleNamespace

    class Controller:
        is_running = False
        snapshot = SimpleNamespace(finished=True)
        started = False

        def start(self):
            type(self).started = True

        def get_latest_snapshot(self):
            return self.snapshot

        def stop(self, _timeout_s):
            self.is_running = False
            return SimpleNamespace(terminated_verified=True)

    center = window.simulation_page.center
    page = window._ensure_live_page()
    page._recorder = None  # this wiring test does not write to the production run store
    page._factory = None
    captured = {}

    def builder(scenario, _speed_provider, config):
        captured.update(scenario=scenario, config=config)
        return Controller

    page._factory_builder = builder
    center.increase_spins["HIGH_PASSENGER_DEMAND"].setValue(75)
    center.scenario_buttons["HIGH_PASSENGER_DEMAND"].click()
    qapp.processEvents()
    assert window.current_page_id == "live"
    assert window.live_page.scenario_id == "HIGH_PASSENGER_DEMAND"
    assert window.live_page._scenario_config == {
        "scenario_id": "HIGH_PASSENGER_DEMAND", "increase_percent": 75,
    }
    assert window.live_page._fake_mode is False
    assert Controller.started is True
    window.live_page.bridge._poll()
    assert window.live_page.state == "COMPLETED"
    assert captured == {
        "scenario": "HIGH_PASSENGER_DEMAND",
        "config": {"scenario_id": "HIGH_PASSENGER_DEMAND", "increase_percent": 75},
    }


def test_reports_nav_button_ampersand_escaped(window, qapp):
    # Qt treats "&" as a mnemonic marker; the button text must escape it
    # as "&&" so the sidebar displays "Reports & Export" correctly.
    btn = window._nav_buttons["reports"]
    assert "Reports && Export" in btn.text()


def test_home_city_simulation_entry_opens_scenario_center(window, qapp):
    assert all("Level 1" not in label and "Level 2" not in label
               and "Level 3" not in label and "Level 4" not in label
               for _page_id, label, _glyph in NAV_ITEMS)
    home = window.pages["home"]
    home_text = " ".join(
        widget.text() for widget in [*home.findChildren(QLabel), *home.findChildren(QPushButton)]
        if widget.isVisible()
    )
    assert "City Simulation" in home_text
    assert "Level 5" not in home_text
    assert "Level 1" not in home_text and "Level 4" not in home_text
    home.city_simulation_btn.click()
    qapp.processEvents()
    assert window.current_page_id == "simulation"
    # City Simulation opens the active Scenario Center workflow directly;
    # the legacy level catalog is no longer exposed to users.
    assert window.simulation_page.at_scenario_center()
    assert not hasattr(window.simulation_page, "catalog")


def test_launch_opens_viewer_and_starts_selected_scenario(window, qapp):
    from types import SimpleNamespace

    class Controller:
        is_running = False
        snapshot = SimpleNamespace(finished=True)
        started = False

        def start(self):
            type(self).started = True

        def get_latest_snapshot(self):
            return self.snapshot

        def stop(self, _timeout_s):
            self.is_running = False
            return SimpleNamespace(terminated_verified=True)

    window.pages["home"].city_simulation_btn.click()
    page = window.simulation_page
    qapp.processEvents()
    live = window._ensure_live_page()
    live._recorder = None
    live._factory_builder = None
    live.set_controller_factory(Controller, fake_mode=False)
    page.center.launch_button.click()
    qapp.processEvents()
    assert window.current_page_id == "live"
    assert window.live_page is not None
    assert window.live_page.scenario_id == "F3"
    assert window.live_page._fake_mode is False
    assert Controller.started is True
    window.live_page.bridge._poll()
    assert window.live_page.state == "COMPLETED"
    assert window.live_page.bridge._controller is None


def test_theme_tokens_match_design_system():
    from platform_shell.design_system import PALETTE

    assert theme.ACCENT == PALETTE["accent"]
    assert theme.CANVAS == PALETTE["canvas"]
    assert theme.SURFACE == PALETTE["surface"]
    assert theme.INK == PALETTE["ink"]
    assert theme.AMBER_TEXT == PALETTE["amber_text"]


def test_backend_modules_remain_importable():
    import sumo_live_worker  # noqa: F401
    from platform_shell.run_store import RunStore  # noqa: F401
    from sumo_network_parser import parse_smart_district_network  # noqa: F401

    assert callable(parse_smart_district_network)
    assert RunStore is not None
