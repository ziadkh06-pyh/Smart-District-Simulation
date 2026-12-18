"""User-facing level names mapped to existing internal identifiers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LevelDefinition:
    level_id: str
    display_name: str
    description: str
    internal_id: str
    module_name: str
    engine_name: str
    scenario_ids: tuple[str, ...]
    integration_status: str = "Placeholder in B1"


LEVELS: tuple[LevelDefinition, ...] = (
    LevelDefinition(
        level_id="straight",
        display_name="Level 1 — Straight Corridor",
        description="A two-way divided corridor with bus stops and signalized crossings.",
        internal_id="straight",
        module_name="visualization.urban_app.UrbanVisualizationApp",
        engine_name="Bus & passenger simulation",
        scenario_ids=("S0", "S1", "S2", "S3", "S4", "S5"),
        integration_status="Ready to run",
    ),
    LevelDefinition(
        level_id="l_shaped",
        display_name="Level 2 — Curved Corridor (90° turn)",
        description="The corridor layout with a 90-degree turn.",
        internal_id="l_shaped",
        module_name="visualization.urban_app.UrbanVisualizationApp",
        engine_name="Bus & passenger simulation",
        scenario_ids=("S0", "S1", "S2", "S3", "S4", "S5"),
        integration_status="Ready to run",
    ),
    LevelDefinition(
        level_id="t_junction",
        display_name="Level 3 — T-Junction",
        description="A bus corridor with a connected perpendicular side road.",
        internal_id="t_junction",
        module_name="visualization.urban_app.UrbanVisualizationApp",
        engine_name="Bus & passenger simulation",
        scenario_ids=("S0", "S1", "S2", "S3", "S4", "S5"),
        integration_status="Ready to run",
    ),
    LevelDefinition(
        level_id="x_junction",
        display_name="Level 4 — Four-Way Junction",
        description="A deterministic four-way junction with three bus routes.",
        internal_id="x_junction",
        module_name="visualization.level4_network.Level4NetworkSimulation",
        engine_name="Deterministic timetable model",
        scenario_ids=(),
        integration_status="Ready to run",
    ),
    LevelDefinition(
        level_id="level5",
        display_name="Level 5 — Smart District Traffic Network",
        description="A SUMO network with live traffic and signal-state visualization.",
        internal_id="j2_accepted_v5 (default network profile)",
        module_name="smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/smart_district_2d_viewer.py — SmartDistrict2DViewerApp",
        engine_name="Live traffic simulation",
        scenario_ids=("S1", "S2", "S3", "S4"),
        integration_status="Ready to run — SUMO starts when you press Start",
    ),
)

LEVEL_BY_ID = {level.level_id: level for level in LEVELS}
