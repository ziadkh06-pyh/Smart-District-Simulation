"""City simulation entry and the existing Level 5 Scenario Center."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from ._bundle import load_source_module

LEVELS = load_source_module(
    "smartdistrict_registry", "platform_shell/registry.py"
).LEVELS

from . import theme
from .scenario_definitions import DEFAULT_INCREASE_PERCENT, MAX_INCREASE_PERCENT, SCENARIOS


def _card(parent: QWidget, *, enabled: bool = True) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame(parent)
    card.setObjectName("Card" if enabled else "CardDisabled")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(6)
    return card, layout


class ScenarioCenterWidget(QWidget):
    """Pre-launch selection for the three available Level 5 scenarios."""

    back_to_levels = Signal()
    open_results = Signal()
    open_comparison = Signal()
    launch_live = Signal(str, int)  # scenario_id, demand increase percentage

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(12)

        title = QLabel("Scenario Center")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("Choose the baseline or an independent demand scenario")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)

        self.scenario_buttons: dict[str, QPushButton] = {}
        self.increase_spins: dict[str, QSpinBox] = {}
        for scenario_id in ("F3", "HIGH_PASSENGER_DEMAND", "HIGH_CAR_DEMAND"):
            self._add_scenario_card(layout, scenario_id, configurable=scenario_id != "F3")
        self.scenario_id = "F3"
        self.launch_button = self.scenario_buttons["F3"]

        # Kept as an empty compatibility attribute; no unavailable scenarios
        # are presented to users.
        self.planned_buttons: list[QPushButton] = []

        # Phase-1 notice (hidden until Launch is pressed)
        self.notice_label = QLabel(
            "The live Qt simulation viewer is not migrated yet — "
            "no simulation has started. The existing Tkinter application "
            "remains available for live runs."
        )
        self.notice_label.setObjectName("Notice")
        self.notice_label.setWordWrap(True)
        self.notice_label.setVisible(False)
        layout.addWidget(self.notice_label)

        nav_row = QHBoxLayout()
        results_btn = QPushButton("View Results")
        results_btn.setObjectName("SecondaryButton")
        results_btn.clicked.connect(self.open_results)
        compare_btn = QPushButton("Compare Demand Scenarios")
        compare_btn.setObjectName("SecondaryButton")
        compare_btn.clicked.connect(self.open_comparison)
        nav_row.addWidget(results_btn)
        nav_row.addWidget(compare_btn)
        nav_row.addStretch(1)
        layout.addLayout(nav_row)
        layout.addStretch(1)

    def _add_scenario_card(self, parent_layout: QVBoxLayout, scenario_id: str, *, configurable: bool) -> None:
        definition = SCENARIOS[scenario_id]
        card, card_layout = _card(self, enabled=True)
        name = QLabel(definition["label"])
        name.setObjectName("ItemTitle")
        card_layout.addWidget(name)
        desc = QLabel(definition["description"])
        desc.setObjectName("BodyText")
        desc.setWordWrap(True)
        card_layout.addWidget(desc)
        if configurable:
            demand_row = QHBoxLayout()
            demand_row.addWidget(QLabel("Demand increase"))
            spin = QSpinBox()
            spin.setObjectName(f"{scenario_id}IncreasePercent")
            spin.setRange(1, MAX_INCREASE_PERCENT)
            spin.setValue(DEFAULT_INCREASE_PERCENT)
            spin.setSuffix(" %")
            demand_row.addWidget(spin)
            demand_row.addStretch(1)
            card_layout.addLayout(demand_row)
            self.increase_spins[scenario_id] = spin
        button = QPushButton("Run scenario" if configurable else "Run Normal Day (F3)")
        button.setObjectName("PrimaryButton" if scenario_id == "F3" else "SecondaryButton")
        button.clicked.connect(lambda _checked=False, sid=scenario_id: self._run_scenario(sid))
        card_layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.scenario_buttons[scenario_id] = button
        parent_layout.addWidget(card)

    def _run_scenario(self, scenario_id: str) -> None:
        percent = self.increase_spins[scenario_id].value() if scenario_id in self.increase_spins else 0
        self.scenario_id = scenario_id
        self.launch_live.emit(scenario_id, percent)

    def _on_launch_clicked(self) -> None:
        self._run_scenario(self.scenario_id)


class LevelCatalogWidget(QWidget):
    """Level selection list (mirrors the Tkinter catalog entries)."""

    level5_requested = Signal()
    level_not_migrated = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(12)

        title = QLabel("Simulation Environments Catalog")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("Choose a simulation level")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)

        for index, level in enumerate(LEVELS):
            card, card_layout = _card(self, enabled=True)
            head = QHBoxLayout()
            tag = QLabel(f"L0{index + 1}")
            tag.setStyleSheet(f"font-family: {theme.MONO_FAMILY}; font-weight: 700; color: {theme.ACCENT_TEXT};")
            head.addWidget(tag)
            name = QLabel(level.display_name)
            name.setObjectName("ItemTitle")
            head.addWidget(name)
            head.addStretch(1)
            card_layout.addLayout(head)
            desc = QLabel(level.description)
            desc.setObjectName("BodyText")
            desc.setWordWrap(True)
            card_layout.addWidget(desc)
            meta = QLabel(f"{level.engine_name} · {level.integration_status}")
            meta.setObjectName("CaptionText")
            card_layout.addWidget(meta)
            btn = QPushButton("Open level")
            btn.setObjectName("PrimaryButton" if level.level_id == "level5" else "SecondaryButton")
            if level.level_id == "level5":
                btn.clicked.connect(self.level5_requested)
            else:
                btn.clicked.connect(
                    lambda _checked=False, disp=level.display_name: self.level_not_migrated.emit(disp)
                )
            card_layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignLeft)
            layout.addWidget(card)

        self.notice_label = QLabel("")
        self.notice_label.setObjectName("Notice")
        self.notice_label.setWordWrap(True)
        self.notice_label.setVisible(False)
        layout.addWidget(self.notice_label)
        layout.addStretch(1)

    def show_not_migrated(self, display_name: str) -> None:
        self.notice_label.setText(
            f"{display_name}: the live Qt viewer is not migrated yet — "
            "no simulation has started."
        )
        self.notice_label.setVisible(True)


class SimulationCenterPage(QWidget):
    """City Simulation destination with Scenario Center as the entry view."""

    open_results = Signal()
    open_comparison = Signal()
    launch_live = Signal(str, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stack = QStackedLayout(self)
        self.catalog = LevelCatalogWidget(self)
        self.center = ScenarioCenterWidget(self)
        self._stack.addWidget(self.catalog)
        self._stack.addWidget(self.center)
        self.catalog.level5_requested.connect(self.show_scenario_center)
        self.catalog.level_not_migrated.connect(self.catalog.show_not_migrated)
        self.center.back_to_levels.connect(self.show_catalog)
        self.center.open_results.connect(self.open_results)
        self.center.open_comparison.connect(self.open_comparison)
        self.center.launch_live.connect(self.launch_live)
        self._stack.setCurrentWidget(self.center)

    def show_catalog(self) -> None:
        self._stack.setCurrentWidget(self.catalog)

    def show_scenario_center(self) -> None:
        self._stack.setCurrentWidget(self.center)

    def at_scenario_center(self) -> bool:
        return self._stack.currentWidget() is self.center
