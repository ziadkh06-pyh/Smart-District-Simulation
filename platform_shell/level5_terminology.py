"""User-facing Level 5 scenario names mapped to stable worker IDs."""

LEVEL5_SCENARIO_LABELS: dict[str, str] = {
    "S1": "S1 — Low Traffic Input",
    "S2": "S2 — Normal Traffic Input",
    "S3": "S3 — Peak Traffic Input",
    "S4": "S4 — Oversaturated Traffic Input",
    "F3": "Normal Day — Full-Day Traffic & Transit",
    "HIGH_PASSENGER_DEMAND": "High Passenger Demand",
    "HIGH_CAR_DEMAND": "High Car Demand",
}

LEVEL5_SCENARIO_IDS_BY_LABEL = {
    label: scenario_id for scenario_id, label in LEVEL5_SCENARIO_LABELS.items()
}


def scenario_display_label(scenario_id: str) -> str:
    return LEVEL5_SCENARIO_LABELS.get(scenario_id, scenario_id)


def scenario_id_from_display(label: str, current_id: str) -> str:
    """Translate presentation text back to its stable scenario ID."""
    return LEVEL5_SCENARIO_IDS_BY_LABEL.get(label, current_id)


# User-facing names for network profiles. Internal profile IDs remain the
# stable keys used by the worker and in saved run records; only the
# presentation label changes (mirrors the scenario mapping above).
LEVEL5_PROFILE_LABELS: dict[str, str] = {
    "j2_accepted_v5": "Smart signals (respond to traffic)",
    "e3_e4j_baseline": "Standard signals (fixed timing)",
    "j2_r14_scurve_isolated": "Experimental S-curve route",
}

LEVEL5_PROFILE_IDS_BY_LABEL = {
    label: profile_id for profile_id, label in LEVEL5_PROFILE_LABELS.items()
}


def profile_display_label(profile_id: str) -> str:
    """Return the user-facing name for a network profile ID."""
    return LEVEL5_PROFILE_LABELS.get(profile_id, profile_id)


def profile_id_from_display(label: str, current_id: str) -> str:
    """Translate presentation text back to its stable profile ID."""
    return LEVEL5_PROFILE_IDS_BY_LABEL.get(label, current_id)
