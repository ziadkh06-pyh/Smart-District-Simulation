"""PySide6 application shell with city simulation and saved-run navigation."""

from __future__ import annotations

import sys
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .scenario_center import SimulationCenterPage
from .results_page import ResultsPage
from .results_hybrid_page import HybridResultsPage
from .transit_page import TransitNetworkPageQt
from ._bundle import load_viewer_module
from .live_viewer_page import LiveViewerPage
from .live_recorder import make_production_recorder
from .live_production import make_production_controller_factory
from .scenario_comparison_page import ScenarioComparisonPage

# (page_id, rail label, glyph) — mirrors the Tkinter rail order/labels.
NAV_ITEMS = (
    ("home", "Home", "⌂"),
    ("simulation", "City Simulation", "◈"),
    ("transit", "Transit Network", "◎"),
    ("analytics", "Run Results", "▤"),
    ("comparison", "Scenario Comparison", "⇄"),
    ("reports", "Reports & Export", "⎙"),
)

PAGE_TEXTS = {
    "home": (
        "Home",
        "Smart District Mobility Lab — unified urban simulation platform.",
        "Open City Simulation, explore the transit network, or review saved results.",
    ),
    "transit": (
        "Transit Network",
        "District bus network preview — no simulation running.",
        "The interactive transit network explorer will be migrated in a later phase.",
    ),
    "analytics": (
        "Run Results",
        "Post-simulation analytics from persisted run records.",
        "The results dashboard will be migrated in a later phase.",
    ),
    "comparison": (
        "Scenario Comparison",
        "Numeric comparison of completed High Passenger and High Car Demand runs.",
        "Compares saved matching configurations without rerunning either simulation.",
    ),
    "reports": (
        "Reports & Export",
        "Report bundles for saved runs.",
        "Report generation is not part of this phase.",
    ),
}


class PlaceholderPage(QWidget):
    """Consistent empty-state page (title, subtitle, concise purpose)."""

    def __init__(self, page_id: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        title_text, subtitle, body_text = PAGE_TEXTS[page_id]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(10)
        title = QLabel(title_text)
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle_lbl = QLabel(subtitle)
        subtitle_lbl.setObjectName("PageSubtitle")
        layout.addWidget(subtitle_lbl)
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 16, 20, 16)
        body = QLabel(body_text)
        body.setObjectName("BodyText")
        body.setWordWrap(True)
        card_layout.addWidget(body)
        layout.addWidget(card)
        layout.addStretch(1)


class HomePage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(10)
        title = QLabel("Smart District Mobility Lab")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("Run the Smart District city simulation, explore the transit network, or review saved results.")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)

        city_card = QFrame()
        city_card.setObjectName("Card")
        city_layout = QVBoxLayout(city_card)
        city_layout.setContentsMargins(24, 22, 24, 22)
        city_layout.setSpacing(10)
        city_title = QLabel("Level 5 — City Simulation")
        city_title.setObjectName("PageTitle")
        city_layout.addWidget(city_title)
        city_description = QLabel(
            "Explore live traffic and public transport across the Smart District. "
            "Choose the available scenario, then start the simulation in the Live Viewer."
        )
        city_description.setObjectName("BodyText")
        city_description.setWordWrap(True)
        city_layout.addWidget(city_description)
        self.city_simulation_btn = QPushButton("Open Scenario Center")
        self.city_simulation_btn.setObjectName("PrimaryButton")
        self.city_simulation_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.city_simulation_btn.clicked.connect(lambda: self._go("simulation"))
        city_layout.addWidget(self.city_simulation_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(city_card)

        self._nav_buttons: dict[str, QPushButton] = {}
        row = QHBoxLayout()
        for page_id, label in (
            ("transit", "Explore Transit Network"),
            ("analytics", "View Run Results"),
        ):
            btn = QPushButton(label)
            btn.setObjectName("SecondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, pid=page_id: self._go(pid))
            self._nav_buttons[page_id] = btn
            row.addWidget(btn)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(1)

    def _go(self, page_id: str) -> None:
        window = self.window()
        navigate = getattr(window, "navigate", None)
        if callable(navigate):
            navigate(page_id)


class SmartDistrictQtWindow(QMainWindow):
    """Main window: left navigation rail + stacked destination pages."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Smart District Mobility Lab")
        self.setMinimumSize(1100, 680)
        self.resize(1326, 768)

        central = QWidget()
        central.setObjectName("CentralHost")
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        rail = QWidget()
        rail.setObjectName("NavRail")
        rail.setFixedWidth(204)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(12, 16, 12, 16)
        rail_layout.setSpacing(4)

        brand = QLabel("Smart District")
        brand.setObjectName("Brand")
        rail_layout.addWidget(brand)
        brand_sub = QLabel("MOBILITY LAB")
        brand_sub.setObjectName("BrandSub")
        rail_layout.addWidget(brand_sub)

        section = QLabel("SIMULATION")
        section.setObjectName("NavSection")
        rail_layout.addWidget(section)
        rail_layout.addSpacing(4)

        self._nav_buttons: dict[str, QPushButton] = {}
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        for page_id, label, glyph in NAV_ITEMS:
            # Escape "&" so Qt does not treat it as a mnemonic marker
            # (e.g. "Reports & Export" must display with a literal ampersand).
            btn = QPushButton(f"{glyph}  {label}".replace("&", "&&"))
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, pid=page_id: self.navigate(pid))
            self._nav_buttons[page_id] = btn
            self._nav_group.addButton(btn)
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)
        status = QLabel("Level 5 SUMO\nIntegrated")
        status.setObjectName("CaptionText")
        rail_layout.addWidget(status)
        root_layout.addWidget(rail)

        self._stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        self._stack_widgets: dict[str, QWidget] = {}
        self._add_page("home", HomePage(self))
        self.simulation_page = SimulationCenterPage(self)
        self._add_page("simulation", self.simulation_page)
        self.transit_page = TransitNetworkPageQt(self)
        self._add_page("transit", self.transit_page)
        # The Hybrid HTML dashboard is the approved Results destination.
        # Its native ResultsPage is only an internal fallback when WebEngine
        # is unavailable or the inline dashboard fails to load.
        # Analytics/comparison pages are built lazily on first access (they
        # cost ~0.25s each at startup); properties below create them on demand.
        self._results_page: HybridResultsPage | None = None
        self._comparison_page: ScenarioComparisonPage | None = None
        for page_id in ("reports",):
            self._add_page(page_id, PlaceholderPage(page_id, self))
        # Scenario Center internal navigation -> shell destinations
        self.simulation_page.open_results.connect(lambda: self.navigate("analytics"))
        self.simulation_page.open_comparison.connect(lambda: self.navigate("comparison"))
        self.simulation_page.launch_live.connect(self._launch_scenario)
        self.transit_page.show_in_live_view.connect(self._open_live_viewer_at_stop)
        self.live_page: LiveViewerPage | None = None  # lazy, exactly one instance
        self._shutdown_pending_close = False

        # Stage 5.3-A: no whole-page scroll container around the stack.
        # Only genuinely tall pages (home/simulation catalog) are wrapped
        # in their own QScrollArea (see _add_page); the live viewer, transit
        # explorer, and results pages size to the viewport with their own
        # internal scrolling, so map pan/zoom can never scroll the chrome.
        root_layout.addWidget(self._stack, stretch=1)
        self.setCentralWidget(central)

        self.current_page_id = "home"
        self.navigate("home")

    @property
    def results_page(self) -> HybridResultsPage:
        """Analytics page, constructed on first use (startup stays fast)."""
        if self._results_page is None:
            page = HybridResultsPage(self)
            page.back_to_live_requested.connect(self._back_to_live_visualization)
            self._results_page = page
            self._add_page("analytics", page)
        return self._results_page

    @results_page.setter
    def results_page(self, value) -> None:
        self._results_page = value

    @property
    def comparison_page(self) -> ScenarioComparisonPage:
        """Comparison page, constructed on first use."""
        if self._comparison_page is None:
            page = ScenarioComparisonPage(
                self,
                percentage_provider=lambda scenario_id: self.simulation_page.center.increase_spins[scenario_id].value(),
            )
            self._comparison_page = page
            self._add_page("comparison", page)
        return self._comparison_page

    @comparison_page.setter
    def comparison_page(self, value) -> None:
        self._comparison_page = value

    _SCROLL_PAGE_IDS = frozenset({"home", "simulation"})

    def _add_page(self, page_id: str, widget: QWidget) -> None:
        self.pages[page_id] = widget
        if page_id in self._SCROLL_PAGE_IDS:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidget(widget)
            self._stack_widgets[page_id] = scroll
            self._stack.addWidget(scroll)
        else:
            self._stack_widgets[page_id] = widget
            self._stack.addWidget(widget)

    def _ensure_live_page(self) -> LiveViewerPage:
        """Create the single live-viewer page on first use (Stage 5)."""
        if self.live_page is not None:
            return self.live_page
        profiles = load_viewer_module("network_profiles")
        parser = load_viewer_module("sumo_network_parser")
        prof = profiles.get_network_profile(profiles.DEFAULT_PROFILE_ID)
        network = parser.parse_smart_district_network(prof.net_xml, prof.stops_xml)
        shared: dict = {}
        recorder = make_production_recorder(shared=shared)

        def _builder(scenario: str, speed_provider, scenario_config: dict):
            return make_production_controller_factory(
                scenario=scenario, shared=shared, speed_provider=speed_provider,
                scenario_config=scenario_config,
            )

        page = LiveViewerPage(
            network, factory_builder=_builder, recorder=recorder,
            fake_mode=False, scenario="F3",
        )
        page.run_finalized.connect(self._on_live_run_finalized)
        page.go_to_dashboard.connect(self._go_to_dashboard)
        # results_page.back_to_live_requested is connected when the analytics
        # page is first created (see the results_page property).
        self.live_page = page
        self._add_page("live", page)
        return page

    def _open_live_viewer(self, scenario_id: str = "F3", increase_percent: int = 0) -> None:
        page = self._ensure_live_page()
        page.set_scenario(str(scenario_id or "F3"), int(increase_percent))
        self.navigate("live")

    def _launch_scenario(self, scenario_id: str, increase_percent: int) -> None:
        """Open the live viewer and start the selected production scenario."""
        try:
            page = self._ensure_live_page()
        except Exception as exc:
            center = self.simulation_page.center
            center.notice_label.setText(
                f"Could not open the live viewer ({type(exc).__name__}: {exc}). "
                "Check the selected network profile and its required input files."
            )
            center.notice_label.setVisible(True)
            self.navigate("simulation")
            return
        if page.bridge.is_active:
            page.status_label.setText("Error: stop the active run before starting another scenario.")
            self.navigate("live")
            return
        page.set_scenario(str(scenario_id), int(increase_percent))
        self.navigate("live")
        # Let Qt finish presenting the live page before its Start action runs.
        QTimer.singleShot(0, page.start_btn.click)

    def _go_to_dashboard(self) -> None:
        """Live -> Dashboard: session already paused by the viewer page."""
        page = self.live_page
        if page is None:
            return
        self.results_page.show_provisional(page.provisional_payload())
        self.navigate("analytics")

    def _back_to_live_visualization(self) -> None:
        """Dashboard -> Live: resume the exact same paused session."""
        page = self.live_page
        self.navigate("live")
        if page is not None:
            page.resume_from_dashboard()

    def _open_live_viewer_at_stop(self, stop_id: str) -> None:
        page = self._ensure_live_page()
        self.navigate("live")
        page.focus_stop(str(stop_id))

    _last_finalized_run_id: str | None = None

    def _on_live_run_finalized(self, run_id: str) -> None:
        # Only reached after successful recorder finalization (completed/stopped).
        # Stage 5.3-D: persistence success is independent of rendering
        # success — never let a show_run exception swallow the navigation.
        self._last_finalized_run_id = run_id
        self.comparison_page.refresh_comparison()
        try:
            self.results_page.show_run(run_id)
        except Exception as exc:
            self.results_page.show_run_error(run_id, f"{type(exc).__name__}: {exc}")
        self.navigate("analytics")

    def closeEvent(self, event) -> None:  # noqa: N802
        # Stage 5.1: never close while a managed worker is still alive.
        page = getattr(self, "live_page", None)
        if page is not None and (page.bridge.is_active or page.bridge.worker_alive):
            if getattr(self, "_shutdown_pending_close", False):
                # repeated close request while already pending: idempotent ignore
                event.ignore()
                return
            self._shutdown_pending_close = True
            page.bridge.request_stop()
            _wait_s = float(getattr(self, "shutdown_wait_s", 15.0))
            if page.bridge.wait_until_idle(timeout_s=_wait_s):
                # Terminal published; the watcher thread may still be in
                # its final emit microseconds — brief bounded recheck.
                _deadline = time.monotonic() + 2.0
                while page.bridge.worker_alive and time.monotonic() < _deadline:
                    QApplication.processEvents()
                    time.sleep(0.01)
            if page.bridge.state in ("COMPLETED", "STOPPED", "ERROR") and not page.bridge.worker_alive:
                self._shutdown_pending_close = False
                if self._results_page is not None:
                    self._results_page.shutdown_webengine()
                super().closeEvent(event)
                return
            # Worker still alive after the bounded wait: defer closing,
            # show the pending state, and retry automatically once the
            # bridge publishes its (single) terminal outcome.
            page.show_shutdown_pending()
            page.bridge.terminal.connect(self._retry_close_after_shutdown)
            event.ignore()
            return
        if self._results_page is not None:
            self._results_page.shutdown_webengine()
        super().closeEvent(event)

    def _retry_close_after_shutdown(self, _outcome: str = "", _detail: str = "") -> None:
        page = getattr(self, "live_page", None)
        if page is not None and page.bridge.worker_alive:
            # Watcher may still be finishing its final emit: recheck shortly
            # instead of dropping the pending close on the floor.
            QTimer.singleShot(50, lambda: self._retry_close_after_shutdown())
            return
        self._shutdown_pending_close = False
        self.close()

    def navigate(self, page_id: str) -> None:
        if page_id == "analytics":
            _ = self.results_page  # lazy-create + register in the stack
        elif page_id == "comparison":
            _ = self.comparison_page
        if page_id not in self.pages:
            raise KeyError(f"Unknown workspace {page_id!r}")
        self.current_page_id = page_id
        self._stack.setCurrentWidget(self._stack_widgets[page_id])
        if page_id == "comparison":
            self.comparison_page.refresh_comparison()
        for pid, btn in self._nav_buttons.items():
            active = pid == page_id
            btn.setChecked(active)
            btn.setProperty("active", "true" if active else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)


def launch_qt_platform() -> int:
    """Create the application, apply the theme, show the window, exec."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(theme.build_stylesheet())
    app.setFont(QFont(theme.FONT_FAMILY, 10))
    window = SmartDistrictQtWindow()
    window.show()
    return app.exec()
