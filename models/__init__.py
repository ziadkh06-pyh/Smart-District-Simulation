"""Transportation mathematical models, config validation, and scenario merge utilities.

Exports the eight frozen TASK-2 public model APIs alongside pre-simulation
configuration validation and deep-copy scenario merge helpers for TASK-1 and
TASK-4 integration.
"""

from __future__ import annotations

import copy
import math
from typing import Any

from .dwell_time import dwell_time
from .fleet import cycle_time, fleet_size
from .headway import expected_waiting_time
from .route import cumulative_stop_distances, get_next_stop
from .signals import signal_delay
from .traffic import bpr_travel_time

PENDING_APPROVAL_SENTINEL: str = "[PENDING_TEAM_LEADER_APPROVAL]"
VALID_SCENARIO_IDS: tuple[str, ...] = ("S0", "S1", "S2", "S3", "S4", "S5")
S5_SOURCE_SCENARIOS: tuple[str, ...] = ("S1", "S2", "S3", "S4")
APPROVED_S5_CONFLICT_RULE: str = "deduplicate_identical_reject_conflicting"

_SCENARIO_ENTRY_METADATA_KEYS: frozenset[str] = frozenset(
    {"name", "description", "compose_from", "conflict_resolution_rule", "deltas"}
)
_DIRECT_OVERRIDE_ROOT_KEYS: frozenset[str] = frozenset(
    {"config", "route_data", "simulation", "fleet", "dwell", "demand"}
)


class PendingConfigurationError(ValueError):
    """Raised when required runtime configuration contains pending placeholders."""


def _validate_real(
    value: object,
    name: str,
    *,
    min_val: float | None = None,
    strictly_positive: bool = False,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(
            f"{name} must be a real number (int or float), not {type(value).__name__}."
        )
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{name} must be finite (got {value}).")
    if strictly_positive and num <= 0.0:
        raise ValueError(f"{name} must be > 0 (got {num}).")
    if min_val is not None and num < min_val:
        raise ValueError(f"{name} must be >= {min_val} (got {num}).")
    return num


def _validate_int(
    value: object,
    name: str,
    *,
    min_val: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(
            f"{name} must be an int (not bool or {type(value).__name__})."
        )
    if min_val is not None and value < min_val:
        raise ValueError(f"{name} must be >= {min_val} (got {value}).")
    return value


def _check_no_pending_or_none(obj: Any, path: str) -> None:
    """Recursively rejects PENDING_APPROVAL_SENTINEL strings and None values."""
    if obj is None:
        raise PendingConfigurationError(
            f"Required runtime field '{path}' cannot be None."
        )
    if isinstance(obj, str) and obj == PENDING_APPROVAL_SENTINEL:
        raise PendingConfigurationError(
            f"Required runtime field '{path}' is still {PENDING_APPROVAL_SENTINEL}."
        )
    if isinstance(obj, dict):
        for key, value in obj.items():
            _check_no_pending_or_none(value, f"{path}.{key}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _check_no_pending_or_none(item, f"{path}[{idx}]")


def _require_dict_section(parent: dict[str, Any], key: str, path: str) -> dict[str, Any]:
    if key not in parent:
        raise ValueError(f"Missing required configuration section '{path}.{key}'.")
    section = parent[key]
    if not isinstance(section, dict):
        raise TypeError(f"Configuration section '{path}.{key}' must be a dict.")
    return section


def _require_key(section: dict[str, Any], key: str, path: str) -> Any:
    if key not in section:
        raise ValueError(f"Missing required configuration key '{path}.{key}'.")
    value = section[key]
    _check_no_pending_or_none(value, f"{path}.{key}")
    return value


def _values_identical(a: Any, b: Any) -> bool:
    """Compares two values for equality while distinguishing bool from int."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return a == b


def validate_runtime_config(
    config: dict[str, Any],
    route_data: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validates runtime config and route_data and converts dwell seconds to minutes.

    Canonical JSON stores dwell fields with the intentional ``_s`` suffix
    (seconds), and this boundary converts them to ``_min`` (minutes) for
    model APIs. Intermediate stop names (indices 1..18) are optional
    presentation metadata and may be absent, ``None``, or pending without
    blocking operational validation.

    Args:
        config: Baseline or scenario-overridden configuration dictionary.
        route_data: Separate route geometry, traffic, and signal dictionary.

    Returns:
        A deep-copied ``(normalized_config, normalized_route_data)`` tuple where
        ``normalized_config["dwell"]`` includes minute-converted keys
        (``base_dwell_min``, ``boarding_time_per_passenger_min``,
        ``alighting_time_per_passenger_min``) computed as ``value_s / 60.0``.

    Raises:
        TypeError: If ``config`` or ``route_data`` is not a dict, or any numeric
            field is a bool or wrong structural type.
        PendingConfigurationError: Subclass of ``ValueError``, raised if any
            required operational field contains ``"[PENDING_TEAM_LEADER_APPROVAL]"``
            or ``None``.
        ValueError: If ``route_data`` is nested inside ``config``, required keys
            are missing, stop/segment order is invalid, or any numeric domain is
            violated.
    """
    if not isinstance(config, dict):
        raise TypeError("config must be a dict.")
    if not isinstance(route_data, dict):
        raise TypeError("route_data must be a dict.")
    if "route_data" in config:
        raise ValueError(
            "route_data must be passed separately and must never be nested inside config."
        )

    cfg = copy.deepcopy(config)
    rd = copy.deepcopy(route_data)

    _check_no_pending_or_none(cfg, "config")
    for rd_key, rd_val in rd.items():
        if rd_key != "stops":
            _check_no_pending_or_none(rd_val, f"route_data.{rd_key}")

    # 1. Validate simulation section
    sim = _require_dict_section(cfg, "simulation", "config")
    _validate_real(
        _require_key(sim, "duration_min", "config.simulation"),
        "simulation.duration_min",
        strictly_positive=True,
    )
    _validate_real(
        _require_key(sim, "sampling_interval_min", "config.simulation"),
        "simulation.sampling_interval_min",
        strictly_positive=True,
    )
    _validate_int(
        _require_key(sim, "base_seed", "config.simulation"),
        "simulation.base_seed",
    )
    _validate_int(
        _require_key(sim, "num_repeats", "config.simulation"),
        "simulation.num_repeats",
        min_val=1,
    )

    # 2. Validate fleet section
    fleet = _require_dict_section(cfg, "fleet", "config")
    _validate_int(
        _require_key(fleet, "fleet_size", "config.fleet"),
        "fleet.fleet_size",
        min_val=1,
    )
    _validate_int(
        _require_key(fleet, "bus_capacity", "config.fleet"),
        "fleet.bus_capacity",
        min_val=1,
    )
    _validate_real(
        _require_key(fleet, "operating_speed_kmh", "config.fleet"),
        "fleet.operating_speed_kmh",
        strictly_positive=True,
    )
    _validate_real(
        _require_key(fleet, "terminal_layover_min", "config.fleet"),
        "fleet.terminal_layover_min",
        min_val=0.0,
    )
    _require_key(fleet, "initial_positions", "config.fleet")
    _require_key(fleet, "departure_schedule_min", "config.fleet")

    # 3. Validate dwell section and perform _s -> _min ingestion conversion
    dwell = _require_dict_section(cfg, "dwell", "config")
    base_dwell_s = _validate_real(
        _require_key(dwell, "base_dwell_s", "config.dwell"),
        "dwell.base_dwell_s",
        min_val=0.0,
    )
    boarding_s = _validate_real(
        _require_key(dwell, "boarding_time_per_passenger_s", "config.dwell"),
        "dwell.boarding_time_per_passenger_s",
        min_val=0.0,
    )
    alighting_s = _validate_real(
        _require_key(dwell, "alighting_time_per_passenger_s", "config.dwell"),
        "dwell.alighting_time_per_passenger_s",
        min_val=0.0,
    )
    _validate_int(
        _require_key(dwell, "door_count", "config.dwell"),
        "dwell.door_count",
        min_val=1,
    )
    dwell["base_dwell_min"] = base_dwell_s / 60.0
    dwell["boarding_time_per_passenger_min"] = boarding_s / 60.0
    dwell["alighting_time_per_passenger_min"] = alighting_s / 60.0

    # 4. Validate demand section (terminal_boarding_policy lives under demand)
    demand = _require_dict_section(cfg, "demand", "config")
    _require_key(demand, "arrival_rates_per_min", "config.demand")
    _require_key(demand, "arrival_distribution", "config.demand")
    _require_key(demand, "od_matrix", "config.demand")
    _require_key(demand, "terminal_boarding_policy", "config.demand")

    # 5. Validate route_data structure & numeric domains
    route_id = _require_key(rd, "route_id", "route_data")
    if not isinstance(route_id, str) or not route_id.strip():
        raise ValueError("route_data.route_id must be a non-empty string.")

    if "number_of_stops" in rd:
        num_stops = _validate_int(
            rd["number_of_stops"], "route_data.number_of_stops", min_val=1
        )
        if num_stops != 20:
            raise ValueError("route_data.number_of_stops must equal 20.")

    total_distance_km = _validate_real(
        _require_key(rd, "total_distance_km", "route_data"),
        "route_data.total_distance_km",
        strictly_positive=True,
    )
    if not math.isclose(total_distance_km, 10.0, abs_tol=1e-6):
        raise ValueError("route_data.total_distance_km must equal 10.0.")

    if "stops" not in rd:
        raise ValueError("Missing required configuration key 'route_data.stops'.")
    stops = rd["stops"]
    if stops is None or stops == PENDING_APPROVAL_SENTINEL:
        raise PendingConfigurationError("Required runtime field 'route_data.stops' is pending.")
    if not isinstance(stops, list) or len(stops) != 20:
        raise ValueError("route_data.stops must be a list of exactly 20 stops.")

    stop_ids: list[str] = []
    seen_stop_ids: set[str] = set()
    for idx, stop in enumerate(stops):
        stop_path = f"route_data.stops[{idx}]"
        if not isinstance(stop, dict):
            raise TypeError(f"{stop_path} must be a dict.")
        stop_index = _validate_int(
            _require_key(stop, "stop_index", stop_path),
            f"{stop_path}.stop_index",
            min_val=0,
        )
        if stop_index != idx:
            raise ValueError(
                f"{stop_path}.stop_index must equal {idx} (got {stop_index})."
            )
        stop_id = _require_key(stop, "stop_id", stop_path)
        if not isinstance(stop_id, str) or not stop_id.strip():
            raise ValueError(f"{stop_path}.stop_id must be a non-empty string.")
        if stop_id in seen_stop_ids:
            raise ValueError(f"Duplicate stop_id '{stop_id}' in route_data.stops.")
        seen_stop_ids.add(stop_id)
        stop_ids.append(stop_id)

        is_intermediate = 0 < idx < 19
        for key, value in stop.items():
            if key == "name" and is_intermediate:
                if (
                    value is not None
                    and value != PENDING_APPROVAL_SENTINEL
                    and not isinstance(value, str)
                ):
                    raise TypeError(f"{stop_path}.name must be a string when provided.")
                continue
            _check_no_pending_or_none(value, f"{stop_path}.{key}")

    segments = _require_key(rd, "segments", "route_data")
    if not isinstance(segments, list) or len(segments) != 19:
        raise ValueError("route_data.segments must be a list of exactly 19 segments.")

    segment_distances: list[float] = []
    for idx, seg in enumerate(segments):
        if not isinstance(seg, dict):
            raise TypeError(f"route_data.segments[{idx}] must be a dict.")
        seg_path = f"route_data.segments[{idx}]"
        if "segment_index" in seg:
            seg_idx = _validate_int(
                seg["segment_index"], f"{seg_path}.segment_index", min_val=0
            )
            if seg_idx != idx:
                raise ValueError(
                    f"{seg_path}.segment_index must equal {idx} (got {seg_idx})."
                )
        if "from_stop_id" in seg and seg["from_stop_id"] != stop_ids[idx]:
            raise ValueError(
                f"{seg_path}.from_stop_id must equal '{stop_ids[idx]}' "
                f"(got '{seg['from_stop_id']}')."
            )
        if "to_stop_id" in seg and seg["to_stop_id"] != stop_ids[idx + 1]:
            raise ValueError(
                f"{seg_path}.to_stop_id must equal '{stop_ids[idx + 1]}' "
                f"(got '{seg['to_stop_id']}')."
            )
        dist = _validate_real(
            _require_key(seg, "distance_km", seg_path),
            f"{seg_path}.distance_km",
            strictly_positive=True,
        )
        segment_distances.append(dist)
        _validate_real(
            _require_key(seg, "outbound_volume", seg_path),
            f"{seg_path}.outbound_volume",
            min_val=0.0,
        )
        _validate_real(
            _require_key(seg, "outbound_capacity", seg_path),
            f"{seg_path}.outbound_capacity",
            strictly_positive=True,
        )
        _validate_real(
            _require_key(seg, "inbound_volume", seg_path),
            f"{seg_path}.inbound_volume",
            min_val=0.0,
        )
        _validate_real(
            _require_key(seg, "inbound_capacity", seg_path),
            f"{seg_path}.inbound_capacity",
            strictly_positive=True,
        )

    # Delegate segment-sum validation to the canonical route model
    cumulative_stop_distances(segment_distances)

    signals = _require_key(rd, "signals", "route_data")
    signal_entries: list[Any]
    if isinstance(signals, list):
        signal_entries = signals
    elif isinstance(signals, dict):
        signal_entries = list(signals.values())
    else:
        raise TypeError("route_data.signals must be a list or dict.")

    for idx, sig in enumerate(signal_entries):
        if not isinstance(sig, dict):
            raise TypeError(f"route_data.signals[{idx}] must be a dict.")
        if "segment_index" in sig:
            sig_seg_idx = _validate_int(
                sig["segment_index"], f"route_data.signals[{idx}].segment_index", min_val=0
            )
            if sig_seg_idx >= 19:
                raise ValueError(
                    f"route_data.signals[{idx}].segment_index must be < 19 (got {sig_seg_idx})."
                )
        # Validate Webster parameters via the canonical signal_delay model
        signal_delay(
            _require_key(sig, "cycle_min", f"route_data.signals[{idx}]"),
            _require_key(sig, "green_ratio", f"route_data.signals[{idx}]"),
            _require_key(sig, "saturation_ratio", f"route_data.signals[{idx}]"),
        )

    return cfg, rd


def _validate_wrapper_and_extract_table(
    scenario_deltas: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Validates scenario wrapper format and returns (scenario_table, is_wrapped).

    Supported formats:
      1. Canonical wrapped format: ``{"scenarios": {...}, "apply_order_for_s5": [...]}``
         (``"apply_order_for_s5"`` is optional; no scenario IDs or override keys at root).
      2. Legacy direct format: ``{"S1": {...}, ...}`` (keys must be in ``VALID_SCENARIO_IDS``).

    Mixed or ambiguous wrapper formats raise ``ValueError``.
    """
    if "scenarios" in scenario_deltas:
        allowed_root = {"scenarios", "apply_order_for_s5"}
        extra_keys = set(scenario_deltas) - allowed_root
        if extra_keys:
            raise ValueError(
                "Mixed or ambiguous scenario wrapper format: unexpected top-level keys "
                f"{sorted(extra_keys)} alongside 'scenarios'."
            )
        if "apply_order_for_s5" in scenario_deltas:
            order = scenario_deltas["apply_order_for_s5"]
            if not isinstance(order, list):
                raise TypeError("apply_order_for_s5 must be a list of scenario IDs.")
            if tuple(order) != S5_SOURCE_SCENARIOS:
                raise ValueError(
                    f"apply_order_for_s5 must be exactly {list(S5_SOURCE_SCENARIOS)} "
                    f"(got {order})."
                )
        table = scenario_deltas["scenarios"]
        if not isinstance(table, dict):
            raise TypeError("scenario_deltas['scenarios'] must be a dict.")
        for key in table:
            if key not in VALID_SCENARIO_IDS:
                raise ValueError(f"Invalid scenario ID '{key}' in scenario_deltas['scenarios'].")
        return table, True

    if "apply_order_for_s5" in scenario_deltas:
        raise ValueError(
            "Mixed or ambiguous scenario wrapper format: 'apply_order_for_s5' requires 'scenarios'."
        )

    for key in scenario_deltas:
        if key not in VALID_SCENARIO_IDS:
            raise ValueError(
                f"Mixed or ambiguous scenario wrapper format: unexpected top-level key '{key}'."
            )
    return scenario_deltas, False


def _extract_single_delta(
    scenario_table: dict[str, Any], scenario_id: str, *, is_wrapped: bool
) -> dict[str, Any]:
    if scenario_id not in scenario_table:
        raise ValueError(f"Scenario '{scenario_id}' not found in scenario_deltas.")
    entry = scenario_table[scenario_id]
    _check_no_pending_or_none(entry, f"scenarios.{scenario_id}")
    if not isinstance(entry, dict):
        raise TypeError(f"Scenario entry '{scenario_id}' must be a dict.")

    if "deltas" in entry:
        if not is_wrapped:
            raise ValueError(
                f"Mixed or ambiguous scenario wrapper format: unwrapped '{scenario_id}' "
                "must not wrap overrides in 'deltas'."
            )
        unexpected = set(entry) - _SCENARIO_ENTRY_METADATA_KEYS
        if unexpected:
            raise ValueError(
                f"Mixed or ambiguous scenario wrapper format in '{scenario_id}': "
                f"cannot mix 'deltas' with direct override keys {sorted(unexpected)}."
            )
        deltas = entry["deltas"]
        _check_no_pending_or_none(deltas, f"scenarios.{scenario_id}.deltas")
        if not isinstance(deltas, dict):
            raise TypeError(f"scenarios.{scenario_id}.deltas must be a dict.")
        return deltas

    if is_wrapped:
        # Wrapped entries without 'deltas' are only unambiguous if they don't mix metadata keys
        # with direct override keys.
        has_meta = bool(set(entry) & (_SCENARIO_ENTRY_METADATA_KEYS - {"deltas"}))
        has_direct = bool(set(entry) & _DIRECT_OVERRIDE_ROOT_KEYS)
        if has_meta and has_direct:
            raise ValueError(
                f"Mixed or ambiguous scenario wrapper format in '{scenario_id}': "
                "cannot mix metadata keys with direct override keys."
            )
    return entry


def _validate_s5_policy(
    scenario_deltas: dict[str, Any],
    table: dict[str, Any],
    *,
    is_wrapped: bool,
) -> list[str]:
    """Validates S5 composition order and approved conflict-resolution rule."""
    if "S5" not in table:
        raise ValueError(
            "S5 cannot execute: missing 'S5' entry and required "
            f"conflict_resolution_rule '{APPROVED_S5_CONFLICT_RULE}'."
        )
    s5_entry = table["S5"]
    if s5_entry is None or s5_entry == PENDING_APPROVAL_SENTINEL:
        raise PendingConfigurationError("Required field 'scenarios.S5' is pending.")
    if not isinstance(s5_entry, dict):
        raise TypeError("scenarios.S5 entry must be a dict.")

    if "conflict_resolution_rule" not in s5_entry:
        raise ValueError(
            "S5 cannot execute: missing 'conflict_resolution_rule'; "
            f"expected '{APPROVED_S5_CONFLICT_RULE}'."
        )
    rule = s5_entry["conflict_resolution_rule"]
    if rule is None or rule == PENDING_APPROVAL_SENTINEL:
        raise PendingConfigurationError(
            "Required field 'scenarios.S5.conflict_resolution_rule' is still pending."
        )
    if rule != APPROVED_S5_CONFLICT_RULE:
        raise ValueError(
            f"Unsupported S5 conflict_resolution_rule {rule!r}; "
            f"expected '{APPROVED_S5_CONFLICT_RULE}'."
        )

    if "compose_from" in s5_entry:
        compose_from = s5_entry["compose_from"]
        if compose_from is None or compose_from == PENDING_APPROVAL_SENTINEL:
            raise PendingConfigurationError(
                "Required field 'scenarios.S5.compose_from' is still pending."
            )
    elif is_wrapped and "apply_order_for_s5" in scenario_deltas:
        compose_from = scenario_deltas["apply_order_for_s5"]
    else:
        compose_from = list(S5_SOURCE_SCENARIOS)

    if not isinstance(compose_from, list):
        raise TypeError("S5 compose_from must be a list of scenario IDs.")
    if len(compose_from) != len(set(compose_from)):
        raise ValueError(
            f"S5 compose_from contains duplicate scenario IDs: {compose_from}."
        )
    if tuple(compose_from) != S5_SOURCE_SCENARIOS:
        raise ValueError(
            f"S5 compose_from must follow fixed order {list(S5_SOURCE_SCENARIOS)} "
            f"(got {compose_from})."
        )
    return list(compose_from)


def _flatten_leaf_paths(
    delta_dict: dict[str, Any], prefix: tuple[str, ...] = ()
) -> dict[tuple[str, ...], Any]:
    """Flattens nested delta dicts into scalar/leaf parameter paths."""
    leaves: dict[tuple[str, ...], Any] = {}
    for key, value in delta_dict.items():
        path = prefix + (key,)
        if isinstance(value, dict) and value:
            leaves.update(_flatten_leaf_paths(value, path))
        else:
            leaves[path] = value
    return leaves


def _set_nested_path(target: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    cursor = target
    for key in path[:-1]:
        if key not in cursor or not isinstance(cursor[key], dict):
            cursor[key] = {}
        cursor = cursor[key]
    cursor[path[-1]] = copy.deepcopy(value)


def _normalize_delta_path(path: tuple[str, ...]) -> tuple[str, ...]:
    """Normalizes a delta path by stripping an optional leading 'config' prefix."""
    if not path:
        raise ValueError("Delta path cannot be empty.")
    if path[0] == "config":
        if len(path) < 2:
            raise ValueError("config delta must specify a nested key.")
        return path[1:]
    if path[0] == "route_data" and len(path) < 2:
        raise ValueError("route_data delta must specify a nested key.")
    return path


def _apply_delta_mapping(
    config: dict[str, Any],
    route_data: dict[str, Any],
    delta_mapping: dict[tuple[str, ...], Any],
) -> None:
    for raw_path, value in delta_mapping.items():
        path = _normalize_delta_path(raw_path)
        if path[0] == "route_data":
            _set_nested_path(route_data, path[1:], value)
        else:
            _set_nested_path(config, path, value)


def apply_scenario_deltas(
    baseline_config: dict[str, Any],
    route_data: dict[str, Any],
    scenario_deltas: dict[str, Any],
    scenario_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Applies scenario deltas onto deep copies of baseline_config and route_data.

    Args:
        baseline_config: Baseline configuration dictionary (``S0``).
        route_data: Baseline route data dictionary (kept separate from config).
        scenario_deltas: Scenario parameters dictionary in either the canonical
            wrapped format (``{"scenarios": {...}}``) or the legacy direct
            mapping (``{"S1": {...}, ...}``). Mixed/ambiguous forms are rejected.
        scenario_id: Target scenario identifier (``"S0"`` through ``"S5"``).

    Returns:
        A deep-copied ``(scenario_config, scenario_route_data)`` tuple with the
        requested scenario's deltas applied.

    Raises:
        TypeError: If any argument has an invalid structural type.
        PendingConfigurationError: Subclass of ``ValueError``, raised if any
            required scenario delta or S5 rule contains
            ``"[PENDING_TEAM_LEADER_APPROVAL]"`` or ``None``.
        ValueError: If ``scenario_id`` is invalid, wrapper format is mixed or
            ambiguous, ``S5`` rule is missing or unsupported, ``S5`` composition
            order is invalid, or two ``S1``–``S4`` deltas assign conflicting
            values to the same parameter.
    """
    if not isinstance(baseline_config, dict):
        raise TypeError("baseline_config must be a dict.")
    if not isinstance(route_data, dict):
        raise TypeError("route_data must be a dict.")
    if not isinstance(scenario_deltas, dict):
        raise TypeError("scenario_deltas must be a dict.")
    if not isinstance(scenario_id, str):
        raise TypeError("scenario_id must be a str.")
    if scenario_id not in VALID_SCENARIO_IDS:
        raise ValueError(
            f"Invalid scenario_id '{scenario_id}'; expected one of {VALID_SCENARIO_IDS}."
        )
    if "route_data" in baseline_config:
        raise ValueError(
            "route_data must be passed separately and must never be nested inside baseline_config."
        )

    table, is_wrapped = _validate_wrapper_and_extract_table(scenario_deltas)

    cfg = copy.deepcopy(baseline_config)
    rd = copy.deepcopy(route_data)

    if scenario_id == "S0":
        return cfg, rd

    if scenario_id in S5_SOURCE_SCENARIOS:
        raw_delta = _extract_single_delta(table, scenario_id, is_wrapped=is_wrapped)
        leaves = _flatten_leaf_paths(raw_delta)
        _apply_delta_mapping(cfg, rd, leaves)
        return cfg, rd

    # S5 combined application: validate policy, compose S1 -> S2 -> S3 -> S4,
    # deduplicate identical overrides, and reject conflicting overrides.
    compose_from = _validate_s5_policy(scenario_deltas, table, is_wrapped=is_wrapped)

    merged_leaves: dict[tuple[str, ...], Any] = {}
    leaf_owners: dict[tuple[str, ...], str] = {}

    for src_id in compose_from:
        src_delta = _extract_single_delta(table, src_id, is_wrapped=is_wrapped)
        src_leaves = _flatten_leaf_paths(src_delta)
        for raw_path, value in src_leaves.items():
            path = _normalize_delta_path(raw_path)
            dotted = ".".join(path)
            if path in merged_leaves:
                if _values_identical(merged_leaves[path], value):
                    continue
                prev_owner = leaf_owners[path]
                raise ValueError(
                    f"Unresolved S5 scalar conflict on '{dotted}' between "
                    f"{prev_owner} and {src_id}."
                )
            merged_leaves[path] = value
            leaf_owners[path] = src_id

    _apply_delta_mapping(cfg, rd, merged_leaves)
    return cfg, rd


__all__ = [
    "APPROVED_S5_CONFLICT_RULE",
    "PENDING_APPROVAL_SENTINEL",
    "PendingConfigurationError",
    "S5_SOURCE_SCENARIOS",
    "VALID_SCENARIO_IDS",
    "apply_scenario_deltas",
    "bpr_travel_time",
    "cumulative_stop_distances",
    "cycle_time",
    "dwell_time",
    "expected_waiting_time",
    "fleet_size",
    "get_next_stop",
    "signal_delay",
    "validate_runtime_config",
]
