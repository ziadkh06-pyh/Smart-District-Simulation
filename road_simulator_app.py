"""Interactive 2D road and bus simulation for the illustrative project profile."""

from __future__ import annotations

import copy
from dataclasses import dataclass
import json
import math
import queue
import threading
from pathlib import Path
from typing import Any

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except ModuleNotFoundError:  # pragma: no cover - allows headless unit testing without Tk
    tk = None  # type: ignore[assignment]
    messagebox = None  # type: ignore[assignment]
    ttk = None  # type: ignore[assignment]

from analysis.metrics import compute_full_metrics
from integration.export_results import export_results


ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / "data" / "assumption_profile"
OUTPUTS = ROOT / "outputs" / "interactive_runs"
BG = "#e8efe4"
ASPHALT = "#454d59"
BUS_COLORS = {
    "in_transit": "#f4b942",
    "dwelling": "#f08c46",
    "layover": "#66c2a5",
    "finished": "#98a2b3",
}
ROAD_CAPACITY_VEH_PER_HOUR = {
    "طريق مستقيم": 1000,
    "شارع حضري بإشارات متعددة": 650,
    "شارع بتقاطعات T": 500,
    "شبكة شوارع": 400,
    "طريق دائري": 850,
}
ROAD_SIGNAL_LIMITS = {
    "طريق مستقيم": 2,
    "شارع حضري بإشارات متعددة": 6,
    "شارع بتقاطعات T": 1,
    "شبكة شوارع": 6,
    "طريق دائري": 1,
}
ROAD_BUS_COUNT_LIMITS = {
    "طريق مستقيم": 12,
    "شارع حضري بإشارات متعددة": 10,
    "شارع بتقاطعات T": 8,
    "شبكة شوارع": 6,
    "طريق دائري": 10,
}
ROAD_BUS_SPEED_LIMITS_KMH = {
    "طريق مستقيم": (30, 70),
    "شارع حضري بإشارات متعددة": (20, 50),
    "شارع بتقاطعات T": (15, 40),
    "شبكة شوارع": (10, 35),
    "طريق دائري": (25, 60),
}


def _traffic_volume_for_car_count(car_count: int) -> int:
    """Convert corridor car count to the model's illustrative per-direction flow."""
    count = max(0, min(32, int(car_count)))
    return int(round((count / 32.0 * 1200.0) / 20.0) * 20)


def _car_count_for_traffic_volume(volume: int) -> int:
    """Map per-direction traffic volume to a default visual-only car count."""
    clamped = max(0, min(1200, int(volume)))
    return max(0, min(32, int(round(clamped / 1200.0 * 32.0))))


def _max_car_count_for_capacity(capacity: int, max_vc_ratio: float = 1.1) -> int:
    allowed_volume = capacity * max_vc_ratio
    return max(
        count for count in range(33)
        if _traffic_volume_for_car_count(count) <= allowed_volume
    )


def _max_traffic_volume_for_capacity(capacity: int, max_vc_ratio: float = 1.1) -> int:
    allowed = int(capacity * max_vc_ratio)
    return max(0, (allowed // 20) * 20)


def _derived_departure_schedule(bus_count: int) -> list[int]:
    """Return the actual staggered departure schedule used by _build_inputs."""
    return [(i // 2) * 10 for i in range(bus_count)]


def _bus_is_parked(position: dict) -> bool:
    return (
        position.get("status") in ("layover", "finished")
        or (
            position.get("status") == "dwelling"
            and position.get("current_stop_id") in ("ST01", "ST20")
        )
    )


def _constrain_display_traffic(
    cars: list[dict],
    buses: list[dict],
    previous: dict[str, tuple[str, float]],
    separate_bus_lane: bool = False,
    car_gap_km: float = 0.35,
    bus_car_gap_km: float = 0.55,
    bus_bus_gap_km: float = 0.72,
) -> dict[str, tuple[str, float]]:
    """Apply smooth visual following to the frame's display copies."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for vehicle in (*cars, *buses):
        if vehicle.get("vehicle_type") == "bus" and _bus_is_parked(vehicle):
            continue
        direction = vehicle["direction"]
        kind = vehicle["vehicle_type"]
        lane_group = kind if separate_bus_lane else "shared"
        vehicle["progress_km"] = (
            float(vehicle["distance_km"])
            if direction == "outbound"
            else 10.0 - float(vehicle["distance_km"])
        )
        groups.setdefault((lane_group, direction), []).append(vehicle)

    current: dict[str, tuple[str, float]] = {}
    for (_lane, direction), vehicles in groups.items():
        def order(vehicle: dict) -> float:
            old = previous.get(vehicle["vehicle_key"])
            return old[1] if old is not None and old[0] == direction else vehicle["progress_km"]

        vehicles.sort(key=order)
        leader_progress: float | None = None
        leader_type: str | None = None
        for vehicle in reversed(vehicles):
            key = vehicle["vehicle_key"]
            old = previous.get(key)
            raw = float(vehicle["progress_km"])
            progress = max(raw, old[1]) if old is not None and old[0] == direction else raw
            if vehicle["vehicle_type"] == "bus" and leader_type == "bus":
                gap = bus_bus_gap_km
            elif "bus" in (vehicle["vehicle_type"], leader_type):
                gap = bus_car_gap_km
            else:
                gap = car_gap_km
            if leader_progress is not None:
                progress = min(progress, leader_progress - gap)
            progress = max(0.0, progress)
            vehicle["waiting_behind_vehicle"] = progress + 0.001 < raw
            vehicle["progress_km"] = progress
            vehicle["distance_km"] = progress if direction == "outbound" else 10.0 - progress
            current[key] = (direction, progress)
            leader_progress = progress
            leader_type = vehicle["vehicle_type"]
    return current


def _signal_indices(count: int) -> list[int]:
    if count == 0:
        return []
    return sorted({round((i + 1) * 18 / (count + 1)) for i in range(count)})


def _build_inputs(
    bus_count: int,
    traffic_volume: int,
    signal_count: int,
    green_percent: int,
    dedicated_bus_lane: bool,
    passenger_rate: float,
    road_layout: str = "شارع حضري بإشارات متعددة",
    bus_speed_kmh: float = 30.0,
) -> tuple[dict, dict]:
    if road_layout not in ROAD_CAPACITY_VEH_PER_HOUR:
        raise ValueError(f"Unknown road layout: {road_layout}")
    if not 2 <= bus_count <= ROAD_BUS_COUNT_LIMITS[road_layout]:
        raise ValueError(
            f"Bus count on {road_layout} must be between 2 and {ROAD_BUS_COUNT_LIMITS[road_layout]}."
        )
    signal_limit = ROAD_SIGNAL_LIMITS[road_layout]
    if not 0 <= signal_count <= signal_limit:
        raise ValueError(f"{road_layout} supports at most {signal_limit} signals.")
    capacity = ROAD_CAPACITY_VEH_PER_HOUR[road_layout] + (200 if dedicated_bus_lane else 0)
    if traffic_volume < 0 or traffic_volume > capacity * 1.1:
        raise ValueError(f"Traffic volume exceeds the practical limit for {road_layout}.")
    speed_min, speed_max = ROAD_BUS_SPEED_LIMITS_KMH[road_layout]
    if not speed_min <= bus_speed_kmh <= speed_max:
        raise ValueError(
            f"Bus speed on {road_layout} must be between {speed_min} and {speed_max} km/h."
        )

    config = json.loads((PROFILE / "baseline_config.json").read_text(encoding="utf-8"))
    route = json.loads((PROFILE / "route_data.json").read_text(encoding="utf-8"))

    fleet = config["fleet"]
    fleet["fleet_size"] = bus_count
    fleet["operating_speed_kmh"] = float(bus_speed_kmh)
    fleet["initial_positions"] = [0 if i % 2 == 0 else 19 for i in range(bus_count)]
    fleet["departure_schedule_min"] = _derived_departure_schedule(bus_count)

    config["demand"]["arrival_rates_per_min"] = {
        "ST01": {"outbound": passenger_rate},
        "ST20": {"inbound": passenger_rate},
    }

    for segment in route["segments"]:
        segment["outbound_volume"] = float(traffic_volume)
        segment["inbound_volume"] = float(traffic_volume)
        segment["outbound_capacity"] = capacity
        segment["inbound_capacity"] = capacity

    route["signals"] = [
        {
            "segment_index": segment_index,
            "direction": direction,
            "cycle_min": 1.5,
            "green_ratio": green_percent / 100.0,
            "saturation_ratio": 0.45,
        }
        for segment_index in _signal_indices(signal_count)
        for direction in ("outbound", "inbound")
    ]
    # Interactive runs use a real signal phase. The task baseline retains its
    # average-delay model unless this explicit opt-in is present.
    route["signal_control"] = "phase"
    return config, route


# ==============================================================================
# Decision-Support Core: Baseline Pinning, Comparison, Fairness & Explanation
# ==============================================================================


@dataclass(frozen=True)
class RunSnapshot:
    """Immutable in-memory snapshot of a completed interactive simulation run."""

    run_id: str
    run_number: int
    settings: dict[str, Any]
    output_summary: dict[str, Any]
    metrics: dict[str, float | int | None]


def build_run_snapshot(
    run_id: str,
    run_number: int,
    settings: dict[str, Any],
    simulation_output: dict[str, Any],
    metrics: dict[str, float | int | None],
) -> RunSnapshot:
    """Build a RunSnapshot strictly from actual simulation output and metrics."""
    buses = simulation_output.get("buses")
    events = simulation_output.get("events")
    metadata = simulation_output.get("metadata", {})
    bus_count = len(buses) if isinstance(buses, list) else None
    departures = (
        sum(
            1
            for event in events
            if isinstance(event, dict) and event.get("event_type") == "bus_departure"
        )
        if isinstance(events, list)
        else None
    )
    duration_min = metadata.get("duration_min", settings.get("duration_min"))
    return RunSnapshot(
        run_id=str(run_id),
        run_number=int(run_number),
        settings=copy.deepcopy(settings),
        output_summary={
            "bus_count": bus_count,
            "departures": departures,
            "duration_min": float(duration_min) if duration_min is not None else None,
        },
        metrics=copy.deepcopy(metrics),
    )


class BaselineManager:
    """Manages pinned Baseline vs. latest Experiment state for the current session."""

    def __init__(self) -> None:
        self.baseline: RunSnapshot | None = None
        self.latest: RunSnapshot | None = None

    def record_successful_run(self, snapshot: RunSnapshot) -> bool:
        """Record a run as latest; auto-pin only if no Baseline is currently pinned."""
        self.latest = snapshot
        if self.baseline is None:
            self.baseline = snapshot
            return True
        return False

    def pin_latest_as_baseline(self) -> RunSnapshot:
        """Explicitly promote the latest successful run to be the pinned Baseline."""
        if self.latest is None:
            raise ValueError("لا يوجد تشغيل مكتمل لتثبيته كأساس.")
        self.baseline = self.latest
        return self.baseline

    def reset_baseline(self) -> None:
        """Clear the pinned Baseline so the next run establishes a new Baseline."""
        self.baseline = None


_PARAMETER_SPECS: tuple[tuple[str, str, str], ...] = (
    ("road_layout", "شكل الطريق", ""),
    ("traffic_volume_veh_per_hour", "حجم المرور", " مركبة/ساعة/اتجاه"),
    ("dedicated_bus_lane", "ممر حافلات مخصص (+200 سعة)", ""),
    ("capacity_veh_per_hour", "السعة الفعالة للمقطع", " مركبة/ساعة/اتجاه"),
    ("bus_count", "عدد الأتوبيسات", " أتوبيس"),
    ("bus_speed_kmh", "سرعة الأتوبيس", " كم/ساعة"),
    ("signal_count", "عدد الإشارات", " إشارة"),
    ("green_percent", "نسبة الوقت الأخضر", "%"),
    ("demand_rate_per_min", "معدل وصول الركاب", " راكب/دقيقة"),
    ("seed", "بذرة العشوائية", ""),
    ("duration_min", "مدة المحاكاة", " دقيقة"),
)


def _format_setting_value(key: str, value: Any, suffix: str) -> str:
    if value is None:
        return "غير متاح"
    if isinstance(value, bool):
        return "مفعّل" if value else "غير مفعّل"
    if key == "demand_rate_per_min":
        return f"{float(value):.2f}{suffix}"
    if key == "duration_min":
        return f"{float(value):.0f}{suffix}"
    return f"{value}{suffix}"


def compute_parameter_diff(
    baseline_settings: dict[str, Any],
    experiment_settings: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    """Compare Baseline and Experiment settings and emit fairness warnings."""
    changed: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []

    for key, label, suffix in _PARAMETER_SPECS:
        old_val = baseline_settings.get(key)
        new_val = experiment_settings.get(key)
        if old_val != new_val:
            changed.append({
                "key": key,
                "label": label,
                "before": old_val,
                "after": new_val,
                "before_text": _format_setting_value(key, old_val, suffix),
                "after_text": _format_setting_value(key, new_val, suffix),
            })
        else:
            unchanged.append({
                "key": key,
                "label": label,
                "value": old_val,
                "value_text": _format_setting_value(key, old_val, suffix),
            })

    warnings: list[str] = []
    if baseline_settings.get("demand_rate_per_min") != experiment_settings.get("demand_rate_per_min"):
        warnings.append(
            "تحذير عدالة المقارنة: تغيّر معدل وصول الركاب بين الأساس والتجربة؛ "
            "لذلك لا تعزل هذه التجربة أثر التغييرات الأخرى وحدها."
        )
    if baseline_settings.get("seed") != experiment_settings.get("seed"):
        warnings.append(
            "تحذير عدالة المقارنة: تغيّرت بذرة العشوائية؛ قد يؤثر التباين العشوائي في وصول الركاب على النتائج."
        )
    if baseline_settings.get("duration_min") != experiment_settings.get("duration_min"):
        warnings.append(
            "تحذير عدالة المقارنة: تختلف مدة المحاكاة بين الأساس والتجربة."
        )

    return {
        "changed": changed,
        "unchanged": unchanged,
        "fairness_warnings": warnings,
    }


_COMPARISON_METRIC_SPECS: tuple[tuple[str, str, str, str, bool | None, int], ...] = (
    ("bus_count", "output", "عدد الأتوبيسات", "أتوبيس", None, 0),
    ("departures", "output", "عدد رحلات الانطلاق", "رحلة", None, 0),
    ("arrived_passengers", "metric", "الركاب الواصلون", "راكب", None, 0),
    ("completed_passengers", "metric", "الركاب الذين أكملوا الرحلة", "راكب", True, 0),
    ("waiting_passengers", "metric", "الركاب المنتظرون بنهاية المحاكاة", "راكب", False, 0),
    ("avg_waiting_time_min", "metric", "متوسط انتظار الراكب", "دقيقة", False, 2),
    ("avg_journey_time_min", "metric", "متوسط زمن رحلة الراكب", "دقيقة", False, 2),
    ("avg_bus_delay_min", "metric", "متوسط تأخير الأتوبيس لكل مقطع", "دقيقة/مقطع", False, 2),
    ("load_factor", "metric", "متوسط معامل الامتلاء", "%", None, 1),
)


def _is_valid_number(value: Any) -> bool:
    return (
        value is not None
        and not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _format_metric_value(value: Any, unit: str, decimals: int) -> str:
    if not _is_valid_number(value):
        return "غير متاح"
    num = float(value)
    if unit == "%":
        return f"{num * 100.0:.{decimals}f}%"
    if decimals == 0:
        return f"{int(round(num))}"
    return f"{num:.{decimals}f} {unit}"


def _format_diff_value(diff: float | None, unit: str, decimals: int) -> str:
    if diff is None:
        return "غير متاح"
    sign = "+" if diff > 0 else ("−" if diff < 0 else "")
    mag = abs(diff)
    if unit == "%":
        return f"{sign}{mag * 100.0:.{decimals}f} نقطة%"
    if decimals == 0:
        return f"{sign}{int(round(mag))}"
    return f"{sign}{mag:.{decimals}f} {unit}"


def build_comparison_rows(
    baseline: RunSnapshot,
    experiment: RunSnapshot,
) -> list[dict[str, Any]]:
    """Build structured comparison rows from genuine Baseline and Experiment data."""
    rows: list[dict[str, Any]] = []
    for key, source, label, unit, higher_is_better, decimals in _COMPARISON_METRIC_SPECS:
        src_b = baseline.output_summary if source == "output" else baseline.metrics
        src_e = experiment.output_summary if source == "output" else experiment.metrics
        raw_b = src_b.get(key)
        raw_e = src_e.get(key)

        if not _is_valid_number(raw_b) or not _is_valid_number(raw_e):
            rows.append({
                "key": key,
                "label": label,
                "unit": unit,
                "before": None,
                "after": None,
                "diff": None,
                "pct_change": None,
                "before_text": _format_metric_value(raw_b, unit, decimals),
                "after_text": _format_metric_value(raw_e, unit, decimals),
                "diff_text": "غير متاح",
                "pct_text": "غير متاح",
                "status": "unavailable",
                "status_text": "غير متاح",
            })
            continue

        val_b = float(raw_b)
        val_e = float(raw_e)
        diff = val_e - val_b
        tol = 0.5 if decimals == 0 else 1e-4

        if val_b == 0.0:
            pct_change = None
            pct_text = "غير متاح (الأساس = 0)"
        else:
            pct_change = (diff / val_b) * 100.0
            pct_text = f"{'+' if pct_change > 0 else ('−' if pct_change < 0 else '')}{abs(pct_change):.1f}%"

        if abs(diff) < tol:
            status = "unchanged"
            status_text = "بدون تغيير"
        elif higher_is_better is True:
            status = "improved" if diff > 0 else "regressed"
            status_text = "تحسّن" if diff > 0 else "تراجع"
        elif higher_is_better is False:
            status = "improved" if diff < 0 else "regressed"
            status_text = "تحسّن" if diff < 0 else "تراجع"
        else:
            status = "changed"
            status_text = "زيادة" if diff > 0 else "نقص"

        rows.append({
            "key": key,
            "label": label,
            "unit": unit,
            "before": val_b,
            "after": val_e,
            "diff": diff,
            "pct_change": pct_change,
            "before_text": _format_metric_value(val_b, unit, decimals),
            "after_text": _format_metric_value(val_e, unit, decimals),
            "diff_text": _format_diff_value(diff, unit, decimals),
            "pct_text": pct_text,
            "status": status,
            "status_text": status_text,
        })
    return rows


def generate_impact_explanation(
    baseline: RunSnapshot,
    experiment: RunSnapshot,
    param_diff: dict[str, list[dict[str, Any]]],
    rows: list[dict[str, Any]],
) -> str:
    """Generate a deterministic, evidence-grounded explanation from actual deltas."""
    row_map = {row["key"]: row for row in rows}
    changed = param_diff["changed"]
    warnings = param_diff["fairness_warnings"]

    if not changed:
        return (
            "لم تتغير أي إعدادات تشغيلية بين الأساس والتجربة الحالية؛ "
            "النتائج متطابقة تحت نفس الظروف والبذرة العشوائية."
        )

    lines: list[str] = []
    change_parts = [f"{item['label']}: {item['before_text']} ← {item['after_text']}" for item in changed]
    lines.append("التغييرات المطبّقة: " + " | ".join(change_parts) + ".")

    if warnings:
        lines.append(
            "ملاحظة منهجية: تغيّر الطلب أو البذرة العشوائية، لذا فإن الفروق المرصودة تعكس أثر التغييرات مجتمعة "
            "مع التباين العشوائي ولا تثبت علاقة سببية منفردة."
        )

    # Fleet & departures observation
    bus_row = row_map.get("bus_count", {})
    dep_row = row_map.get("departures", {})
    wait_row = row_map.get("avg_waiting_time_min", {})
    journey_row = row_map.get("avg_journey_time_min", {})
    delay_row = row_map.get("avg_bus_delay_min", {})
    comp_row = row_map.get("completed_passengers", {})
    waiting_pax_row = row_map.get("waiting_passengers", {})
    load_row = row_map.get("load_factor", {})

    if bus_row.get("diff") is not None and bus_row["diff"] != 0:
        b_cnt = int(round(bus_row["before"]))
        a_cnt = int(round(bus_row["after"]))
        d_b = dep_row.get("before_text", "غير متاح")
        d_a = dep_row.get("after_text", "غير متاح")
        lines.append(
            f"تغيّر الأسطول من {b_cnt} إلى {a_cnt} أتوبيس، وتغيّر عدد رحلات الانطلاق من {d_b} إلى {d_a}. "
            f"الجدول المشتق يطلق كل زوج أتوبيسات بفارق 10 دقائق ({_derived_departure_schedule(a_cnt)})."
        )
        if wait_row.get("status") == "unchanged":
            lines.append(
                f"رغم تغيّر حجم الأسطول، بقي متوسط انتظار الراكب دون تغيير يُذكر ({wait_row['after_text']})، "
                "مما يعني أن زيادة الأسطول رفعت النشاط التشغيلي دون تقليل انتظار الركاب في هذه التجربة."
            )
        elif wait_row.get("status") == "improved":
            lines.append(
                f"تزامن ذلك مع انخفاض متوسط انتظار الراكب من {wait_row['before_text']} إلى {wait_row['after_text']}."
            )
        elif wait_row.get("status") == "regressed":
            lines.append(
                f"مع ذلك، ارتفع متوسط انتظار الراكب من {wait_row['before_text']} إلى {wait_row['after_text']}."
            )

    # Summarize improvements and regressions across core KPIs
    improved = [
        f"{row['label']} ({row['before_text']} ← {row['after_text']})"
        for row in rows
        if row["status"] == "improved"
    ]
    regressed = [
        f"{row['label']} ({row['before_text']} ← {row['after_text']})"
        for row in rows
        if row["status"] == "regressed"
    ]

    if improved:
        lines.append("المؤشرات التي تحسّنت: " + "، ".join(improved) + ".")
    if regressed:
        lines.append("المؤشرات التي تراجعت: " + "، ".join(regressed) + ".")
    if not improved and not regressed:
        lines.append("النتيجة غير حاسمة: لم تظهر المؤشرات الأساسية تحسناً أو تراجعاً واضحاً عن الأساس.")
    elif improved and regressed:
        lines.append("توجد مفاضلة واضحة بين تحسّن بعض المؤشرات وتراجع أخرى؛ راجع الجدول لتقييم الأولوية.")

    if load_row.get("diff") is not None and abs(load_row["diff"]) >= 0.01:
        lines.append(
            f"تغيّر متوسط معامل الامتلاء من {load_row['before_text']} إلى {load_row['after_text']}."
        )
    if delay_row.get("status") in ("improved", "regressed"):
        lines.append(
            f"متوسط تأخير الأتوبيس لكل مقطع (وليس إجمالي الرحلة) تغيّر من {delay_row['before_text']} إلى {delay_row['after_text']}."
        )
    if comp_row.get("diff") and waiting_pax_row.get("diff"):
        lines.append(
            f"الركاب المكتملون: {comp_row['before_text']} ← {comp_row['after_text']} | "
            f"المنتظرون بنهاية المحاكاة: {waiting_pax_row['before_text']} ← {waiting_pax_row['after_text']}."
        )
    if journey_row.get("status") == "unchanged" and not improved and not regressed:
        lines.append(f"متوسط زمن رحلة الراكب بقي عند {journey_row['after_text']}.")

    return "\n".join(lines)


class RoadSimulatorApp:
    def __init__(self, root: Any) -> None:
        if tk is None or ttk is None or messagebox is None:
            raise RuntimeError("Tkinter is required to run RoadSimulatorApp.")
        self.root = root
        self.root.title("محاكي قرارات تشغيل الأتوبيسات | Bus Operations Simulator")
        self.root.geometry("1480x930")
        self.root.minsize(1160, 760)
        self.root.configure(bg=BG)

        self.result_queue: queue.Queue = queue.Queue()
        self.signal_lights: list[dict] = []
        self.baseline_manager = BaselineManager()
        self.result: dict | None = None
        self.metrics: dict | None = None
        self.frames: list[tuple[float, list[dict]]] = []
        self.frame_index = 0
        self.last_display_positions: dict[str, tuple[str, float]] = {}
        self.is_playing = False
        self._scrubbing = False
        existing_runs = [
            int(path.name.removeprefix("run_"))
            for path in OUTPUTS.glob("run_*")
            if path.is_dir() and path.name.removeprefix("run_").isdigit()
        ] if OUTPUTS.exists() else []
        self.run_number = max(existing_runs, default=0)
        self.run_dir: Path | None = None
        self.setting_controls: list[Any] = []
        self._applying_limits = False
        self._syncing_traffic = False
        self.pending_settings: dict[str, Any] = {}

        # Variables
        self.layout_var = tk.StringVar(value="شارع حضري بإشارات متعددة")
        self.traffic_volume_var = tk.IntVar(value=600)
        self.car_count_var = tk.IntVar(value=16)
        self.bus_lane_var = tk.BooleanVar(value=False)
        self.bus_count_var = tk.IntVar(value=6)
        self.bus_speed_var = tk.IntVar(value=30)
        self.signal_count_var = tk.IntVar(value=4)
        self.green_var = tk.IntVar(value=50)
        self.demand_var = tk.DoubleVar(value=0.12)
        self.seed_var = tk.IntVar(value=142)

        self.road_capacity_var = tk.StringVar(value="")
        self.dispatch_summary_var = tk.StringVar(value="")
        self.speed_var = tk.StringVar(value="1x")
        self.timeline_var = tk.DoubleVar(value=0.0)
        self.time_var = tk.StringVar(value="الوقت: جاهز (0.0 / 180 دقيقة)")
        self.status_var = tk.StringVar(value="اختر الإعدادات ثم اضغط «تشغيل المحاكاة» لتثبيت الأساس")
        self.baseline_badge_var = tk.StringVar(value="الأساس المثبّت: لا يوجد بعد")
        self.experiment_badge_var = tk.StringVar(value="التجربة الحالية: لم تُشغّل بعد")

        self.metric_vars = {
            "avg_waiting_time_min": tk.StringVar(value="—"),
            "avg_journey_time_min": tk.StringVar(value="—"),
            "avg_bus_delay_min": tk.StringVar(value="—"),
            "completed_passengers": tk.StringVar(value="—"),
            "waiting_passengers": tk.StringVar(value="—"),
            "load_factor": tk.StringVar(value="—"),
        }
        self.metric_delta_vars = {key: tk.StringVar(value="بانتظار الأساس") for key in self.metric_vars}
        self.metric_delta_labels: dict[str, Any] = {}
        self.fairness_var = tk.StringVar(value="شغّل الأساس أولاً ثم عدّل إعداداً واحداً لمقارنة عادلة.")
        self.diff_summary_var = tk.StringVar(value="لا توجد مقارنة بعد.")

        self._build_ui()
        self._apply_layout_limits()
        self._update_road_capacity_label()
        self._update_dispatch_summary_label()
        self._sync_car_count_to_volume()

        for variable in (
            self.bus_count_var,
            self.bus_speed_var,
            self.signal_count_var,
            self.green_var,
            self.bus_lane_var,
            self.demand_var,
            self.seed_var,
        ):
            variable.trace_add("write", self._on_model_settings_changed)
        self.traffic_volume_var.trace_add("write", self._on_traffic_volume_changed)
        self.car_count_var.trace_add("write", self._on_visual_car_count_changed)
        self._refresh_signal_control_state()
        self._draw_road()

    def _build_ui(self) -> None:
        header = tk.Frame(self.root, bg="#16324f", height=64)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header,
            text="محاكي قرارات تشغيل الأتوبيسات",
            bg="#16324f",
            fg="white",
            font=("Tahoma", 17, "bold"),
            anchor="e",
            padx=18,
        ).pack(side="right", fill="y")
        tk.Label(
            header,
            textvariable=self.baseline_badge_var,
            bg="#1f476e",
            fg="#e2f0fb",
            font=("Tahoma", 9, "bold"),
            padx=10,
            pady=4,
        ).pack(side="right", padx=(0, 8), pady=16)
        tk.Label(
            header,
            textvariable=self.status_var,
            bg="#16324f",
            fg="#d7e4f0",
            font=("Tahoma", 10),
            anchor="w",
            padx=18,
        ).pack(side="left", fill="y")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=12)

        # Right sidebar: Settings organized into A, B, C
        settings_shell = tk.Frame(body, bg="white", width=370, highlightbackground="#d4dce2", highlightthickness=1)
        settings_shell.pack(side="right", fill="y", padx=(10, 0))
        settings_shell.pack_propagate(False)
        self.settings_canvas = tk.Canvas(settings_shell, bg="white", highlightthickness=0, width=350)
        settings_scrollbar = ttk.Scrollbar(settings_shell, orient="vertical", command=self.settings_canvas.yview)
        self.settings_canvas.configure(yscrollcommand=settings_scrollbar.set)
        settings_scrollbar.pack(side="left", fill="y")
        self.settings_canvas.pack(side="right", fill="both", expand=True)
        settings = tk.Frame(self.settings_canvas, bg="white", width=350)
        self.settings_window = self.settings_canvas.create_window((0, 0), window=settings, anchor="nw")
        settings.bind(
            "<Configure>",
            lambda _event: self.settings_canvas.configure(scrollregion=self.settings_canvas.bbox("all")),
        )
        self.settings_canvas.bind(
            "<Configure>",
            lambda event: self.settings_canvas.itemconfigure(self.settings_window, width=event.width),
        )

        tk.Label(settings, text="إعداد التجربة والمقارنة", bg="white", fg="#16324f", font=("Tahoma", 14, "bold"), anchor="e").pack(fill="x", padx=14, pady=(12, 2))
        tk.Label(
            settings,
            text="1) شغّل الأساس  2) عدّل إعداداً  3) شغّل التجربة  4) قارن النتائج",
            bg="white",
            fg="#526575",
            font=("Tahoma", 8, "bold"),
            anchor="e",
            wraplength=315,
            justify="right",
        ).pack(fill="x", padx=14, pady=(0, 8))

        # Group A: Corridor & Traffic
        corridor_card = self._settings_group(settings, "أ. الممر والمرور")
        self._field_label(corridor_card, "شكل الطريق (تخطيط توضيحي)")
        layout = ttk.Combobox(
            corridor_card,
            textvariable=self.layout_var,
            state="readonly",
            values=("طريق مستقيم", "شارع حضري بإشارات متعددة", "شارع بتقاطعات T", "شبكة شوارع", "طريق دائري"),
            font=("Tahoma", 10),
            justify="right",
        )
        layout.pack(fill="x", padx=12, pady=(0, 4), ipady=3)
        self.setting_controls.append(layout)
        layout.bind("<<ComboboxSelected>>", self._on_layout_changed)
        tk.Label(
            corridor_card,
            text="الأشكال تخطيطية فقط (تغيّر السعة الافتراضية والشكل؛ لا تحاكي تقاطعات أو اختيار مسار).",
            bg="#f6f8fa",
            fg="#64748b",
            font=("Tahoma", 8),
            justify="right",
            wraplength=300,
        ).pack(fill="x", padx=12, pady=(0, 4))
        tk.Label(corridor_card, textvariable=self.road_capacity_var, bg="#f6f8fa", fg="#16845b", font=("Tahoma", 8, "bold"), anchor="e", wraplength=300, justify="right").pack(fill="x", padx=12, pady=(0, 6))

        self.traffic_volume_scale = self._add_scale(
            corridor_card,
            "حجم المرور الفعلي (مدخل نموذج BPR)",
            self.traffic_volume_var,
            0,
            1100,
            20,
            " مركبة/ساعة/اتجاه",
        )
        lane = tk.Checkbutton(
            corridor_card,
            text="ممر حافلات مخصص (+200 مركبة/ساعة/اتجاه سعة)",
            variable=self.bus_lane_var,
            command=self._on_bus_lane_toggled,
            bg="#f6f8fa",
            fg="#263746",
            activebackground="#f6f8fa",
            font=("Tahoma", 9, "bold"),
            anchor="e",
            justify="right",
            wraplength=290,
        )
        lane.pack(fill="x", padx=12, pady=(4, 2))
        self.setting_controls.append(lane)
        tk.Label(
            corridor_card,
            text="تأثيره الحالي: زيادة السعة الفعالة بمقدار 200 فقط (ليس أولوية إشارات TSP).",
            bg="#f6f8fa",
            fg="#64748b",
            font=("Tahoma", 8),
            justify="right",
            wraplength=300,
        ).pack(fill="x", padx=12, pady=(0, 4))

        self.car_count_scale = self._add_scale(
            corridor_card,
            "سيارات العرض البصري (للتوضيح فقط)",
            self.car_count_var,
            0,
            32,
            1,
            " سيارة",
        )
        tk.Label(
            corridor_card,
            text="السيارات المرسومة للعرض البصري فقط ولا تُحسب كوكلاء فرديين في المؤشرات.",
            bg="#f6f8fa",
            fg="#64748b",
            font=("Tahoma", 8),
            justify="right",
            wraplength=300,
        ).pack(fill="x", padx=12, pady=(0, 6))

        # Group B: Fleet & Signals
        fleet_card = self._settings_group(settings, "ب. الأسطول والإشارات")
        self.bus_count_scale = self._add_scale(fleet_card, "عدد الأتوبيسات", self.bus_count_var, 2, 12, 1, " أتوبيس")
        tk.Label(fleet_card, textvariable=self.dispatch_summary_var, bg="#f6f8fa", fg="#475569", font=("Tahoma", 8), justify="right", anchor="e", wraplength=300).pack(fill="x", padx=12, pady=(0, 4))
        self.bus_speed_scale = self._add_scale(fleet_card, "سرعة تشغيل الأتوبيس", self.bus_speed_var, 10, 70, 2, " كم/ساعة")
        self.signal_count_scale = self._add_scale(fleet_card, "عدد الإشارات", self.signal_count_var, 0, 8, 1, " إشارة")
        self.green_scale = self._add_scale(fleet_card, "نسبة الوقت الأخضر", self.green_var, 20, 80, 5, "%")

        # Group C: Passenger Demand & Experiment
        demand_card = self._settings_group(settings, "ج. الطلب والتجربة")
        self._add_scale(demand_card, "معدل وصول الركاب عند كل طرف", self.demand_var, 0.0, 0.5, 0.02, " راكب/دقيقة")
        self._field_label(demand_card, "بذرة العشوائية (ثبّتها لمقارنة عادلة)")
        seed_entry = tk.Spinbox(demand_card, from_=0, to=999999, textvariable=self.seed_var, justify="center", font=("Tahoma", 10), width=10)
        seed_entry.pack(fill="x", padx=12, pady=(0, 8), ipady=3)
        self.setting_controls.append(seed_entry)

        self.run_button = tk.Button(
            settings,
            text="تشغيل المحاكاة",
            command=self._start_run,
            bg="#16845b",
            fg="white",
            activebackground="#116d4a",
            activeforeground="white",
            relief="flat",
            font=("Tahoma", 11, "bold"),
            cursor="hand2",
            pady=9,
        )
        self.run_button.pack(fill="x", padx=14, pady=(8, 6))

        baseline_btns = tk.Frame(settings, bg="white")
        baseline_btns.pack(fill="x", padx=14, pady=(0, 12))
        self.pin_baseline_btn = tk.Button(
            baseline_btns,
            text="تثبيت الحالي كأساس",
            command=self._pin_latest_as_baseline,
            state="disabled",
            bg="#1d4ed8",
            fg="white",
            relief="flat",
            font=("Tahoma", 9, "bold"),
            pady=6,
        )
        self.pin_baseline_btn.pack(side="right", fill="x", expand=True, padx=(4, 0))
        self.reset_baseline_btn = tk.Button(
            baseline_btns,
            text="إعادة ضبط الأساس",
            command=self._reset_baseline,
            state="disabled",
            bg="#e2e8f0",
            fg="#1e293b",
            relief="flat",
            font=("Tahoma", 9, "bold"),
            pady=6,
        )
        self.reset_baseline_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        # Main workspace
        main = tk.Frame(body, bg=BG)
        main.pack(side="left", fill="both", expand=True)

        toolbar = tk.Frame(main, bg=BG)
        toolbar.pack(fill="x", pady=(0, 6))
        tk.Label(toolbar, textvariable=self.time_var, bg=BG, fg="#16324f", font=("Tahoma", 11, "bold")).pack(side="right")
        legend = tk.Frame(toolbar, bg=BG)
        legend.pack(side="left")
        for color, text in (
            ("#ef4444", "توقف"),
            ("#22c55e", "حركة"),
            ("#f4b942", "أتوبيس محاكى"),
            ("#9ec6a2", "سيارة عرض فقط (غير محاكاة)"),
        ):
            item = tk.Frame(legend, bg=BG)
            item.pack(side="right", padx=(0, 10))
            tk.Label(item, text="●", fg=color, bg=BG, font=("Tahoma", 11, "bold")).pack(side="right", padx=(3, 0))
            tk.Label(item, text=text, fg="#334155", bg=BG, font=("Tahoma", 9, "bold")).pack(side="right")

        map_frame = tk.Frame(main, bg="white", highlightbackground="#d4dce2", highlightthickness=1)
        map_frame.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(map_frame, bg="#cfe1c6", highlightthickness=0, height=340)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self._draw_road())

        # Playback + Timeline bar
        controls = tk.Frame(main, bg=BG)
        controls.pack(fill="x", pady=(6, 6))
        self.play_button = tk.Button(controls, text="▶ تشغيل الحركة", command=self._toggle_play, state="disabled", bg="#16324f", fg="white", relief="flat", font=("Tahoma", 10, "bold"), padx=12, pady=5)
        self.play_button.pack(side="right")
        tk.Label(controls, text="سرعة العرض:", bg=BG, fg="#263746", font=("Tahoma", 9)).pack(side="right", padx=(12, 4))
        speed = ttk.Combobox(controls, textvariable=self.speed_var, state="readonly", values=("0.5x", "1x", "2x", "4x"), width=6)
        speed.pack(side="right")
        tk.Label(controls, text="الخط الزمني (0–180 د):", bg=BG, fg="#263746", font=("Tahoma", 9)).pack(side="right", padx=(16, 4))
        self.timeline_scale = ttk.Scale(
            controls,
            from_=0.0,
            to=180.0,
            orient="horizontal",
            variable=self.timeline_var,
            command=self._on_timeline_scrub,
        )
        self.timeline_scale.pack(side="right", fill="x", expand=True, padx=(0, 8))
        self.timeline_scale.state(["disabled"])

        # Results Notebook: 1) Current KPIs, 2) BEFORE vs AFTER, 3) Impact Explanation
        notebook = ttk.Notebook(main)
        notebook.pack(fill="x", pady=(2, 0))
        self.results_notebook = notebook

        # Tab 1: Current Run KPIs
        kpi_tab = tk.Frame(notebook, bg="white")
        notebook.add(kpi_tab, text="مؤشرات التشغيل الحالي")
        tk.Label(kpi_tab, textvariable=self.experiment_badge_var, bg="white", fg="#334155", font=("Tahoma", 9, "bold"), anchor="e").pack(fill="x", padx=12, pady=(6, 2))
        cards = tk.Frame(kpi_tab, bg="white")
        cards.pack(fill="x", padx=8, pady=(0, 8))
        card_specs = (
            ("avg_waiting_time_min", "متوسط انتظار الراكب", "دقيقة"),
            ("avg_journey_time_min", "متوسط زمن الرحلة", "دقيقة"),
            ("avg_bus_delay_min", "متوسط تأخير المقطع", "دقيقة/مقطع"),
            ("completed_passengers", "ركاب مكتملون", "راكب"),
            ("waiting_passengers", "منتظرون بالنهاية", "راكب"),
            ("load_factor", "متوسط الامتلاء", "%"),
        )
        for key, label_text, unit in card_specs:
            card = tk.Frame(cards, bg="#f1f6f8", padx=8, pady=6, highlightbackground="#dce5eb", highlightthickness=1)
            card.pack(side="right", fill="both", expand=True, padx=3, pady=2)
            tk.Label(card, text=label_text, bg="#f1f6f8", fg="#475569", font=("Tahoma", 8, "bold"), anchor="e").pack(fill="x")
            tk.Label(card, textvariable=self.metric_vars[key], bg="#f1f6f8", fg="#116d4a", font=("Tahoma", 14, "bold"), anchor="e").pack(fill="x")
            tk.Label(card, text=unit, bg="#f1f6f8", fg="#64748b", font=("Tahoma", 8), anchor="e").pack(fill="x")
            delta = tk.Label(card, textvariable=self.metric_delta_vars[key], bg="#f1f6f8", fg="#64748b", font=("Tahoma", 8, "bold"), anchor="e", wraplength=150)
            delta.pack(fill="x", pady=(2, 0))
            self.metric_delta_labels[key] = delta

        # Tab 2: BEFORE vs AFTER Comparison
        compare_tab = tk.Frame(notebook, bg="white")
        notebook.add(compare_tab, text="مقارنة قبل وبعد (BEFORE vs AFTER)")
        tk.Label(compare_tab, textvariable=self.diff_summary_var, bg="#f8fafc", fg="#1e293b", font=("Tahoma", 9, "bold"), anchor="e", justify="right", wraplength=980, padx=10, pady=5).pack(fill="x", padx=8, pady=(6, 2))
        self.fairness_label = tk.Label(compare_tab, textvariable=self.fairness_var, bg="#fef3c7", fg="#92400e", font=("Tahoma", 9), anchor="e", justify="right", wraplength=980, padx=10, pady=4)
        self.fairness_label.pack(fill="x", padx=8, pady=(0, 4))

        cols = ("metric", "before", "after", "diff", "pct", "status")
        self.compare_tree = ttk.Treeview(compare_tab, columns=cols, show="headings", height=7)
        headings = {
            "metric": "المؤشر",
            "before": "الأساس (قبل)",
            "after": "التجربة (بعد)",
            "diff": "الفرق",
            "pct": "التغيير %",
            "status": "التقييم",
        }
        widths = {"metric": 240, "before": 130, "after": 130, "diff": 130, "pct": 140, "status": 100}
        for col in cols:
            self.compare_tree.heading(col, text=headings[col])
            self.compare_tree.column(col, width=widths[col], anchor="center")
        self.compare_tree.pack(fill="x", padx=8, pady=(0, 4))
        tk.Label(
            compare_tab,
            text="ملاحظة: «متوسط تأخير الأتوبيس لكل مقطع» يقيس التأخير في كل مقطع طريق وليس إجمالي تأخير الرحلة الكاملة.",
            bg="white",
            fg="#64748b",
            font=("Tahoma", 8),
            anchor="e",
        ).pack(fill="x", padx=10, pady=(0, 6))

        # Tab 3: Impact Explanation
        explain_tab = tk.Frame(notebook, bg="white")
        notebook.add(explain_tab, text="تفسير الأثر")
        self.explanation_text = tk.Text(explain_tab, height=8, wrap="word", font=("Tahoma", 10), bg="#f8fafc", fg="#1e293b", relief="flat", padx=12, pady=10)
        self.explanation_text.pack(fill="both", expand=True, padx=8, pady=8)
        self.explanation_text.insert("1.0", "شغّل المحاكاة الأولى لتثبيت الأساس، ثم عدّل إعداداً وشغّل تجربة جديدة لعرض التفسير التحليلي هنا.")
        self.explanation_text.configure(state="disabled")

    @staticmethod
    def _field_label(parent: Any, text: str) -> None:
        tk.Label(parent, text=text, bg=parent.cget("bg"), fg="#263746", font=("Tahoma", 9, "bold"), anchor="e").pack(fill="x", padx=12, pady=(6, 2))

    @staticmethod
    def _settings_group(parent: Any, title: str) -> Any:
        card = tk.Frame(parent, bg="#f6f8fa", highlightbackground="#e0e7ed", highlightthickness=1)
        card.pack(fill="x", padx=10, pady=4)
        tk.Label(card, text=title, bg="#eaf1f5", fg="#16324f", font=("Tahoma", 10, "bold"), anchor="e", padx=12, pady=6).pack(fill="x")
        return card

    def _add_scale(self, parent: Any, label: str, variable: Any, start: float, end: float, resolution: float, suffix: str) -> Any:
        bg = parent.cget("bg")
        frame = tk.Frame(parent, bg=bg)
        frame.pack(fill="x", padx=12, pady=(3, 2))
        top = tk.Frame(frame, bg=bg)
        top.pack(fill="x")
        tk.Label(top, text=label, bg=bg, fg="#263746", font=("Tahoma", 9, "bold"), anchor="e").pack(side="right")
        value = tk.Label(top, text="", bg=bg, fg="#16845b", font=("Tahoma", 9, "bold"))
        value.pack(side="left")

        def update_value(*_args) -> None:
            number = variable.get()
            shown = f"{number:.2f}" if isinstance(number, float) and resolution < 1 else str(int(float(number)))
            value.config(text=f"{shown}{suffix}")

        variable.trace_add("write", update_value)
        update_value()
        scale = tk.Scale(frame, variable=variable, from_=start, to=end, resolution=resolution, orient="horizontal", showvalue=False, highlightthickness=0, bg=bg, activebackground="#16845b", troughcolor="#dce6eb", length=250, bd=0, relief="flat")
        scale.pack(fill="x")
        self.setting_controls.append(scale)
        return scale

    def _grid_waypoints(self) -> list[tuple[float, float]]:
        width = max(self.canvas.winfo_width(), 700)
        height = max(self.canvas.winfo_height(), 300)
        left, right = 112.0, width - 112.0
        top, bottom = height * 0.23, height * 0.79
        return [
            (left, bottom), (right, bottom), (right, height * 0.60),
            (left, height * 0.60), (left, height * 0.40), (right, height * 0.40), (right, top),
        ]

    @staticmethod
    def _polyline_at(t: float, points: list[tuple[float, float]]) -> tuple[float, float]:
        lengths = [math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1]) for i in range(len(points) - 1)]
        total = sum(lengths)
        remaining = min(1.0, max(0.0, t)) * total
        for index, length in enumerate(lengths):
            if remaining <= length or index == len(lengths) - 1:
                ratio = remaining / length if length else 0.0
                x0, y0 = points[index]
                x1, y1 = points[index + 1]
                return x0 + (x1 - x0) * ratio, y0 + (y1 - y0) * ratio
            remaining -= length
        return points[-1]

    def _center_at(self, t: float, direction: str) -> tuple[float, float]:
        width = max(self.canvas.winfo_width(), 700)
        height = max(self.canvas.winfo_height(), 300)
        t = min(1.0, max(0.0, t))
        layout = self.layout_var.get()
        if layout == "شبكة شوارع":
            return self._polyline_at(t, self._grid_waypoints())
        if layout == "شارع بتقاطعات T":
            return self._polyline_at(t, self._t_road_waypoints())
        if layout == "طريق دائري":
            cx, cy = width / 2, height * 0.52
            rx, ry = min((width - 220) / 2, 410), min((height - 190) / 2, 230)
            angle = math.pi - math.pi * t if direction == "outbound" else -math.pi + math.pi * t
            return cx + rx * math.cos(angle), cy - ry * math.sin(angle)
        left, right = 72.0, width - 72.0
        x = left + (right - left) * t
        center = height * 0.51
        if layout == "شارع حضري بإشارات متعددة":
            center += 42 * math.sin(t * math.pi * 2) + 16 * math.sin(t * math.pi * 4)
        return x, center

    def _t_road_waypoints(self) -> list[tuple[float, float]]:
        width = max(self.canvas.winfo_width(), 700)
        height = max(self.canvas.winfo_height(), 300)
        junction_x = width * 0.52
        junction_y = height * 0.43
        return [(junction_x, height * 0.84), (junction_x, junction_y), (width - 72.0, junction_y)]

    def _point_at(self, distance_km: float, direction: str, lane: str = "bus") -> tuple[float, float]:
        t = min(1.0, max(0.0, distance_km / 10.0))
        x, y = self._center_at(t, direction)
        lane_offset = 50.0 if lane == "bay" else (28.0 if lane == "dedicated_bus" else 20.0)
        before = self._center_at(max(0.0, t - 0.002), direction)
        after = self._center_at(min(1.0, t + 0.002), direction)
        dx, dy = after[0] - before[0], after[1] - before[1]
        magnitude = math.hypot(dx, dy) or 1.0
        normal_x, normal_y = -dy / magnitude, dx / magnitude
        sign = -1.0 if direction == "outbound" else 1.0
        return x + sign * lane_offset * normal_x, y + sign * lane_offset * normal_y

    def _route_points(self, direction: str) -> list[tuple[float, float]]:
        return [self._point_at(10.0 * index / 100, direction) for index in range(101)]

    def _heading_at(self, distance_km: float, direction: str) -> tuple[float, float]:
        t = min(1.0, max(0.0, distance_km / 10.0))
        before = self._center_at(max(0.0, t - 0.002), direction)
        after = self._center_at(min(1.0, t + 0.002), direction)
        dx, dy = after[0] - before[0], after[1] - before[1]
        if direction == "inbound":
            dx, dy = -dx, -dy
        magnitude = math.hypot(dx, dy) or 1.0
        return dx / magnitude, dy / magnitude

    def _offset_points(self, points: list[tuple[float, float]], offset: float) -> list[tuple[float, float]]:
        result = []
        for index, (x, y) in enumerate(points):
            before = points[max(0, index - 1)]
            after = points[min(len(points) - 1, index + 1)]
            dx, dy = after[0] - before[0], after[1] - before[1]
            magnitude = math.hypot(dx, dy) or 1.0
            result.append((x - offset * dy / magnitude, y + offset * dx / magnitude))
        return result

    def _draw_road(self) -> None:
        if not hasattr(self, "canvas"):
            return
        self.canvas.delete("road")
        self.canvas.delete("signal")
        self.canvas.delete("vehicles")
        self.signal_lights = []
        width = max(self.canvas.winfo_width(), 700)
        height = max(self.canvas.winfo_height(), 300)
        self.canvas.configure(bg="#cfe1c6")

        for i in range(7):
            x = 20 + i * (width - 40) / 7
            self.canvas.create_rectangle(x, 28, x + 45, height * 0.25, fill="#dfd2bd", outline="#c7b99f", tags="road")
            self.canvas.create_rectangle(x + 55, height * 0.76, x + 100, height - 24, fill="#dfd2bd", outline="#c7b99f", tags="road")

        flat = lambda pts: [coordinate for point in pts for coordinate in point]
        layout = self.layout_var.get()
        smooth_route = layout not in ("شبكة شوارع", "شارع بتقاطعات T")
        if layout == "طريق دائري":
            cx, cy = width / 2, height * 0.52
            rx, ry = min((width - 220) / 2, 410), min((height - 190) / 2, 230)
            self.canvas.create_oval(cx - rx - 50, cy - ry - 50, cx + rx + 50, cy + ry + 50, outline="#aeb7b7", width=5, tags="road")
            self.canvas.create_oval(cx - rx, cy - ry, cx + rx, cy + ry, outline=ASPHALT, width=76, tags="road")
            self.canvas.create_oval(cx - rx + 38, cy - ry + 38, cx + rx - 38, cy + ry - 38, fill="#91b37f", outline="", tags="road")
            self.canvas.create_oval(cx - rx + 38, cy - ry + 38, cx + rx - 38, cy + ry - 38, outline="#f6f7f8", width=2, tags="road")
            self.canvas.create_oval(cx - rx, cy - ry, cx + rx, cy + ry, outline="#f3c64e", width=3, dash=(18, 12), tags="road")
            self.canvas.create_text(cx, cy, text="مسار دائري تخطيطي\n20 محطة", fill="#536b4d", font=("Tahoma", 14, "bold"), justify="center", tags="road")
        else:
            center_points = [self._center_at(index / 100, "outbound") for index in range(101)]
            upper_edge = self._offset_points(center_points, -38)
            lower_edge = self._offset_points(center_points, 38)
            center_mark_a = self._offset_points(center_points, -2)
            center_mark_b = self._offset_points(center_points, 2)

            if layout == "شبكة شوارع":
                for t in (0.12, 0.30, 0.50, 0.70, 0.88):
                    x = 112 + (width - 224) * t
                    self.canvas.create_line(x, height * 0.18, x, height * 0.84, fill=ASPHALT, width=76, tags="road")
                    self.canvas.create_line(x, height * 0.18, x, height * 0.84, fill="#f3c64e", width=3, dash=(12, 10), tags="road")
                for y in (height * 0.25, height * 0.42, height * 0.59, height * 0.77):
                    self.canvas.create_line(55, y, width - 55, y, fill=ASPHALT, width=76, tags="road")
                    self.canvas.create_line(55, y, width - 55, y, fill="#f3c64e", width=3, dash=(12, 10), tags="road")

            if layout == "شارع بتقاطعات T":
                junction_x = width * 0.52
                junction_y = height * 0.43
                side_road = [(72.0, junction_y), (junction_x, junction_y)]
                self.canvas.create_line(*flat(side_road), fill="#aeb7b7", width=100, tags="road")
                self.canvas.create_line(*flat(side_road), fill=ASPHALT, width=76, tags="road")
                self.canvas.create_line(72, junction_y - 38, junction_x, junction_y - 38, fill="#f6f7f8", width=2, tags="road")
                self.canvas.create_line(72, junction_y + 38, junction_x, junction_y + 38, fill="#f6f7f8", width=2, tags="road")
                self.canvas.create_line(72, junction_y - 2, junction_x, junction_y - 2, fill="#f3c64e", width=2, tags="road")
                self.canvas.create_line(72, junction_y + 2, junction_x, junction_y + 2, fill="#f3c64e", width=2, tags="road")
                for crosswalk_x in (junction_x - 72, junction_x - 60, junction_x - 48):
                    self.canvas.create_line(crosswalk_x, junction_y - 32, crosswalk_x, junction_y + 32, fill="#f6f7f8", width=3, tags="road")
                self.canvas.create_text(155, junction_y - 62, text="شارع جانبي", fill="#263746", font=("Tahoma", 9, "bold"), tags="road")
                self.canvas.create_text(width * 0.72, 24, text="تخطيط T — مسار خطي 10 كم", fill="#263746", font=("Tahoma", 10, "bold"), tags="road")
            elif int(self.signal_count_var.get()) > 0 and layout in ("طريق مستقيم", "شارع حضري بإشارات متعددة"):
                for segment_index in _signal_indices(int(self.signal_count_var.get())):
                    t = (segment_index + 0.5) / 19
                    x, center_y = self._center_at(t, "outbound")
                    self.canvas.create_line(x, center_y - 125, x, center_y + 125, fill="#707a70", width=22, tags="road")
                    self.canvas.create_line(x, center_y - 125, x, center_y + 125, fill="#f4e7a1", width=2, dash=(12, 10), tags="road")

            self.canvas.create_line(*flat(center_points), fill="#aeb7b7", width=100, smooth=smooth_route, tags="road")
            self.canvas.create_line(*flat(center_points), fill=ASPHALT, width=76, smooth=smooth_route, tags="road")
            self.canvas.create_line(*flat(center_mark_a), fill="#f3c64e", width=2, smooth=smooth_route, tags="road")
            self.canvas.create_line(*flat(center_mark_b), fill="#f3c64e", width=2, smooth=smooth_route, tags="road")
            self.canvas.create_line(*flat(upper_edge), fill="#f6f7f8", width=2, smooth=smooth_route, tags="road")
            self.canvas.create_line(*flat(lower_edge), fill="#f6f7f8", width=2, smooth=smooth_route, tags="road")

        for direction in ("outbound", "inbound"):
            for t in (0.22, 0.50, 0.78):
                distance = t * 10.0
                x, y = self._point_at(distance, direction, lane="car")
                hx, hy = self._heading_at(distance, direction)
                nx, ny = -hy, hx
                arrow = (x + hx * 10, y + hy * 10, x - hx * 7 + nx * 5, y - hy * 7 + ny * 5, x - hx * 7 - nx * 5, y - hy * 7 - ny * 5)
                self.canvas.create_polygon(*arrow, fill="#e9edf0", outline="", tags="road")

        if int(self.signal_count_var.get()) > 0:
            for segment_index in _signal_indices(int(self.signal_count_var.get())):
                t = (segment_index + 0.5) / 19
                for direction in ("outbound", "inbound"):
                    x, y = self._point_at(t * 10.0, direction, lane="bus")
                    hx, hy = self._heading_at(t * 10.0, direction)
                    nx, ny = -hy, hx
                    self.canvas.create_line(x - nx * 34, y - ny * 34, x + nx * 34, y + ny * 34, fill="#ffffff", width=4, tags="road")
                    if layout == "طريق دائري":
                        self.canvas.create_line(x - nx * 105, y - ny * 105, x + nx * 105, y + ny * 105, fill="#707a70", width=20, tags="road")
                        self.canvas.create_line(x - nx * 100, y - ny * 100, x + nx * 100, y + ny * 100, fill="#f4e7a1", width=2, dash=(12, 10), tags="road")
                    pole_x = x + 16
                    pole_y = y - 42 if direction == "outbound" else y + 42
                    self.canvas.create_rectangle(pole_x - 8, pole_y - 22, pole_x + 8, pole_y + 22, fill="#252b33", outline="#15191e", tags="signal")
                    light_ids = [
                        self.canvas.create_oval(pole_x - 4, light_y - 4, pole_x + 4, light_y + 4, fill="#414a54", outline="#15191e", tags="signal")
                        for light_y in (pole_y - 13, pole_y, pole_y + 13)
                    ]
                    self.canvas.create_text(pole_x + 25, pole_y, text="إشارة", fill="#263746", font=("Tahoma", 8, "bold"), tags="signal")
                    self.signal_lights.append({"segment_index": segment_index, "direction": direction, "items": light_ids})

        for stop_index in range(20):
            distance = stop_index * 10 / 19
            x, y = self._point_at(distance, "outbound")
            _, y_in = self._point_at(distance, "inbound")
            self.canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill="#ffffff", outline="#17324b", width=1, tags="road")
            self.canvas.create_oval(x - 4, y_in - 4, x + 4, y_in + 4, fill="#ffffff", outline="#17324b", width=1, tags="road")
            if stop_index % 2 == 0 or stop_index in (0, 19):
                center_x, center_y = self._center_at(distance / 10, "outbound")
                hx, hy = self._heading_at(distance, "outbound")
                label_x = center_x - hy * 66
                label_y = center_y + hx * 66
                self.canvas.create_rectangle(label_x - 22, label_y - 10, label_x + 22, label_y + 10, fill="#f8fafc", outline="#b8c5cf", tags="road")
                self.canvas.create_text(label_x, label_y, text=f"ST{stop_index + 1:02d}", fill="#17324b", font=("Tahoma", 8, "bold"), tags="road")

        flow_label = "ممر حافلات مخصص (+200 سعة)" if self.bus_lane_var.get() else "حركة مشتركة"
        self.canvas.create_text(20, 20, text=f"التخطيط: {layout} | {flow_label} | 20 محطة | 10 كم", fill="#263746", font=("Tahoma", 9, "bold"), anchor="w", tags="road")

        if self.result is None:
            self._draw_traffic_cars(0.0)
            self._update_signal_lights(0.0)
            self.canvas.create_text(width / 2, height - 20, text="اضغط «تشغيل المحاكاة» لبدء الحركة وتثبيت الأساس", fill="#34495a", font=("Tahoma", 11, "bold"), tags="road")
        else:
            self._draw_vehicles_at_current_frame()

    def _refresh_scene(self, *_args) -> None:
        if not hasattr(self, "canvas"):
            return
        if self.result is None:
            self._draw_road()
        else:
            self._draw_vehicles_at_current_frame()

    def _on_traffic_volume_changed(self, *_args) -> None:
        if self._syncing_traffic:
            return
        self._syncing_traffic = True
        try:
            self.car_count_var.set(_car_count_for_traffic_volume(int(self.traffic_volume_var.get())))
        finally:
            self._syncing_traffic = False
        self._on_model_settings_changed()

    def _on_visual_car_count_changed(self, *_args) -> None:
        if self._syncing_traffic:
            return
        self._refresh_scene()

    def _on_bus_lane_toggled(self) -> None:
        self._apply_layout_limits()
        self._update_road_capacity_label()
        self._draw_road()

    def _on_model_settings_changed(self, *_args) -> None:
        if not self._applying_limits:
            self._apply_layout_limits()
        self._update_road_capacity_label()
        self._update_dispatch_summary_label()
        self._refresh_signal_control_state()
        self._refresh_scene()
        if self.result is not None and str(self.run_button.cget("state")) == "normal":
            self.status_var.set("تم تعديل الإعدادات؛ اضغط «تشغيل المحاكاة» لمقارنة التجربة بالأساس")

    def _sync_car_count_to_volume(self) -> None:
        self._syncing_traffic = True
        try:
            self.car_count_var.set(_car_count_for_traffic_volume(int(self.traffic_volume_var.get())))
        finally:
            self._syncing_traffic = False

    def _on_layout_changed(self, _event=None) -> None:
        self._apply_layout_limits()
        self._update_road_capacity_label()
        self._refresh_signal_control_state()
        self._draw_road()
        if self.result is not None and str(self.run_button.cget("state")) == "normal":
            self.status_var.set("تم تغيير شكل الطريق؛ النتائج الحالية للتشغيل السابق")

    def _update_road_capacity_label(self) -> None:
        base = ROAD_CAPACITY_VEH_PER_HOUR[self.layout_var.get()]
        capacity = base + (200 if self.bus_lane_var.get() else 0)
        max_flow = _max_traffic_volume_for_capacity(capacity)
        signal_limit = ROAD_SIGNAL_LIMITS[self.layout_var.get()]
        bus_max = ROAD_BUS_COUNT_LIMITS[self.layout_var.get()]
        self.road_capacity_var.set(
            f"السعة الفعالة: {capacity} مركبة/ساعة/اتجاه • حد المرور: {max_flow} • حتى {signal_limit} إشارات و{bus_max} أتوبيس"
        )

    def _update_dispatch_summary_label(self) -> None:
        sched = _derived_departure_schedule(int(self.bus_count_var.get()))
        self.dispatch_summary_var.set(
            f"الانطلاق المشتق (دقيقة): {sched} — زيادة العدد تضيف رحلات ولا تضمن تقليل الانتظار تلقائياً"
        )

    def _apply_layout_limits(self) -> None:
        if not hasattr(self, "signal_count_scale"):
            return
        self._applying_limits = True
        try:
            layout = self.layout_var.get()
            bus_max = ROAD_BUS_COUNT_LIMITS[layout]
            self.bus_count_scale.configure(from_=2, to=bus_max, tickinterval=max(1, bus_max - 2))
            if self.bus_count_var.get() > bus_max:
                self.bus_count_var.set(bus_max)

            signal_max = ROAD_SIGNAL_LIMITS[layout]
            self.signal_count_scale.configure(to=signal_max, tickinterval=max(1, signal_max))
            if self.signal_count_var.get() > signal_max:
                self.signal_count_var.set(signal_max)

            speed_min, speed_max = ROAD_BUS_SPEED_LIMITS_KMH[layout]
            self.bus_speed_scale.configure(from_=speed_min, to=speed_max, tickinterval=10)
            speed = min(speed_max, max(speed_min, self.bus_speed_var.get()))
            if speed != self.bus_speed_var.get():
                self.bus_speed_var.set(speed)

            capacity = ROAD_CAPACITY_VEH_PER_HOUR[layout] + (200 if self.bus_lane_var.get() else 0)
            max_flow = _max_traffic_volume_for_capacity(capacity)
            self.traffic_volume_scale.configure(to=max_flow, tickinterval=max(200, max_flow // 2))
            if self.traffic_volume_var.get() > max_flow:
                self.traffic_volume_var.set(max_flow)
                self._sync_car_count_to_volume()
        finally:
            self._applying_limits = False

    def _refresh_signal_control_state(self) -> None:
        if not hasattr(self, "green_scale"):
            return
        if str(self.run_button.cget("state")) != "disabled":
            self.green_scale.configure(state="disabled" if self.signal_count_var.get() == 0 else "normal")

    def _draw_traffic_cars(self, sim_time: float, bus_positions: list[dict] | None = None) -> None:
        count = int(self.car_count_var.get())
        volume = int(self.traffic_volume_var.get())
        capacity = ROAD_CAPACITY_VEH_PER_HOUR[self.layout_var.get()] + (200 if self.bus_lane_var.get() else 0)
        congestion_factor = 1.0 + 0.15 * (volume / capacity) ** 4
        motion_factor = max(0.01, float(self.bus_speed_var.get()) / 60.0 / congestion_factor)
        cars: list[dict] = []
        for car_index in range(count):
            lane_index = car_index // 2
            cars_per_direction = max(1, math.ceil(count / 2))
            initial = (lane_index + 1) / (cars_per_direction + 1) * 10.0
            outbound = car_index % 2 == 0
            progress = initial if outbound else 10.0 + initial
            distance, direction, waiting = self._traffic_car_position(progress, sim_time, motion_factor)
            cars.append({
                "vehicle_key": f"car:{car_index}",
                "vehicle_type": "car",
                "car_index": car_index,
                "distance_km": distance,
                "direction": direction,
                "waiting_at_signal": waiting,
            })

        buses = bus_positions or []
        route_points = self._route_points("outbound")
        route_length_px = sum(
            math.hypot(route_points[i + 1][0] - route_points[i][0], route_points[i + 1][1] - route_points[i][1])
            for i in range(len(route_points) - 1)
        )
        km_per_pixel = 10.0 / max(1.0, route_length_px)
        next_display_positions = _constrain_display_traffic(
            cars,
            buses,
            self.last_display_positions,
            separate_bus_lane=bool(self.bus_lane_var.get()),
            car_gap_km=24.0 * km_per_pixel,
            bus_car_gap_km=36.0 * km_per_pixel,
            bus_bus_gap_km=47.0 * km_per_pixel,
        )
        for car in cars:
            x, y = self._point_at(car["distance_km"], car["direction"], lane="car")
            self._draw_car(x, y, car["direction"], car["car_index"], car["distance_km"], car["waiting_at_signal"], car["waiting_behind_vehicle"])
        self.last_display_positions = next_display_positions

    def _traffic_car_position(self, progress: float, sim_time: float, speed: float) -> tuple[float, str, bool]:
        cycle = 1.5
        green = cycle * (float(self.green_var.get()) / 100.0 - 0.08)
        crossings = []
        for index in _signal_indices(int(self.signal_count_var.get())):
            route_distance = (index + 0.5) * 10.0 / 19.0
            crossings.extend(((route_distance, index, "outbound"), (20.0 - route_distance, index, "inbound")))
        if not crossings or sim_time <= 0:
            final = (progress + speed * sim_time) % 20.0
            return (final if final <= 10.0 else 20.0 - final, "outbound" if final < 10.0 else "inbound", False)

        now = 0.0
        position_now = progress
        waiting_at_signal = False
        max_lap = int((progress + speed * sim_time) // 20.0) + 1
        events = sorted(
            (lap * 20.0 + distance, index, direction)
            for lap in range(max(0, int(progress // 20.0)), max_lap + 1)
            for distance, index, direction in crossings
            if lap * 20.0 + distance > progress
        )
        for position, index, direction in events:
            arrival = now + (position - position_now) / speed
            if arrival >= sim_time:
                position_now += speed * (sim_time - now)
                break
            offset = 0.0 if direction == "outbound" else cycle / 2
            phase = (arrival + index * 0.17 + offset) % cycle
            wait = cycle - phase if phase >= green else 0.0
            if arrival + wait > sim_time:
                position_now = position
                waiting_at_signal = wait > 0.0
                break
            now = arrival + wait
            position_now = position
        else:
            position_now += speed * (sim_time - now)

        final = position_now % 20.0
        return (final if final <= 10.0 else 20.0 - final, "outbound" if final < 10.0 else "inbound", waiting_at_signal)

    def _draw_car(self, x: float, y: float, direction: str, car_index: int, distance_km: float, waiting_at_signal: bool = False, waiting_behind_vehicle: bool = False) -> None:
        hx, hy = self._heading_at(distance_km, direction)
        nx, ny = -hy, hx
        color = ("#72b7c8", "#d99a72", "#9c98c4", "#79a982")[car_index % 4]
        if waiting_at_signal or waiting_behind_vehicle:
            self.canvas.create_oval(x - 15, y - 12, x + 15, y + 12, outline="#ef4444", width=2, tags="vehicles")
        body = [coord for along, across in ((10, 4.5), (10, -4.5), (-10, -4.5), (-10, 4.5)) for coord in (x + hx * along + nx * across, y + hy * along + ny * across)]
        self.canvas.create_polygon(*body, fill=color, outline="#263746", width=1.5, tags="vehicles")

    def _draw_bus(self, position: dict) -> None:
        distance = float(position["distance_km"])
        direction = position["direction"]
        parked = _bus_is_parked(position)
        if parked:
            slot = max(0, (int(position["bus_id"][1:]) - 1) // 2)
            lane = "bay"
        else:
            slot = 0
            lane = "dedicated_bus" if self.bus_lane_var.get() else "car"
        x, y = self._point_at(distance, direction, lane=lane)
        hx, hy = self._heading_at(distance, direction)
        if parked and slot:
            x += hx * slot * 48.0
            y += hy * slot * 48.0
        nx, ny = -hy, hx
        color = BUS_COLORS.get(position["status"], "#f4b942")
        if position.get("waiting_at_signal") or position.get("waiting_behind_vehicle"):
            self.canvas.create_oval(x - 21, y - 18, x + 21, y + 18, outline="#ef4444", width=3, tags="vehicles")
        body = [coord for along, across in ((21, 9), (21, -9), (-21, -9), (-21, 9)) for coord in (x + hx * along + nx * across, y + hy * along + ny * across)]
        self.canvas.create_polygon(*body, fill=color, outline="#142b40", width=2, tags="vehicles")
        for along in (9, -1, -11):
            pane = [coord for a, b in ((along + 4, 5.5), (along + 4, -5.5), (along - 4, -5.5), (along - 4, 5.5)) for coord in (x + hx * a + nx * b, y + hy * a + ny * b)]
            self.canvas.create_polygon(*pane, fill="#d8f0f4", outline="#aac8d0", width=1, tags="vehicles")
        label = f"{position['bus_id']}  {position['passenger_count']}/{position['capacity']}"
        self.canvas.create_rectangle(x - 25, y + 12, x + 25, y + 24, fill="#f8fafc", outline="#17324b", width=1, tags="vehicles")
        self.canvas.create_text(x, y + 18, text=label, fill="#142b40", font=("Tahoma", 7, "bold"), tags="vehicles")
        if position.get("waiting_at_signal") or position.get("waiting_behind_vehicle"):
            reason = "إشارة" if position.get("waiting_at_signal") else "ازدحام"
            self.canvas.create_text(x, y + 34, text=f"متوقف: {reason}", fill="#b91c1c", font=("Tahoma", 8, "bold"), tags="vehicles")

    def _draw_vehicles_at_current_frame(self) -> None:
        self.canvas.delete("vehicles")
        if not self.frames:
            return
        time_min, positions = self.frames[self.frame_index]
        self._update_signal_lights(time_min)
        display_positions = [dict(position, vehicle_type="bus", vehicle_key=f"bus:{position['bus_id']}") for position in positions]
        self._draw_traffic_cars(time_min, display_positions)
        for position in display_positions:
            self._draw_bus(position)

    def _update_signal_lights(self, time_min: float) -> None:
        cycle_min = 1.5
        green_ratio = float(self.green_var.get()) / 100.0
        inactive = "#414a54"
        active_colors = ("#ef4444", "#f59e0b", "#22c55e")
        green_end = cycle_min * green_ratio
        amber_start = max(0.0, green_end - cycle_min * 0.08)

        for signal in self.signal_lights:
            direction_offset = 0.0 if signal["direction"] == "outbound" else cycle_min / 2
            phase = (time_min + signal["segment_index"] * 0.17 + direction_offset) % cycle_min
            if phase < amber_start:
                active_light = 2
            elif phase < green_end:
                active_light = 1
            else:
                active_light = 0
            for index, item_id in enumerate(signal["items"]):
                self.canvas.itemconfigure(item_id, fill=active_colors[index] if index == active_light else inactive)

    def _collect_current_settings(self, config: dict, route: dict) -> dict[str, Any]:
        return {
            "road_layout": self.layout_var.get(),
            "traffic_volume_veh_per_hour": int(self.traffic_volume_var.get()),
            "displayed_car_count": int(self.car_count_var.get()),
            "dedicated_bus_lane": bool(self.bus_lane_var.get()),
            "capacity_veh_per_hour": int(route["segments"][0]["outbound_capacity"]),
            "bus_count": int(self.bus_count_var.get()),
            "bus_speed_kmh": int(self.bus_speed_var.get()),
            "signal_count": int(self.signal_count_var.get()),
            "green_percent": int(self.green_var.get()),
            "demand_rate_per_min": float(self.demand_var.get()),
            "seed": int(self.seed_var.get()),
            "duration_min": float(config["simulation"]["duration_min"]),
            "departure_schedule_min": list(config["fleet"]["departure_schedule_min"]),
        }

    def _start_run(self) -> None:
        if self.is_playing:
            self._stop_playback()
        self.run_button.config(state="disabled", text="جاري تشغيل المحاكاة...")
        self._set_settings_enabled(False)
        self.play_button.config(state="disabled")
        self.timeline_scale.state(["disabled"])
        self.status_var.set("المحاكاة قيد التشغيل؛ جاري حساب المؤشرات...")
        self.result = None
        self.frames = []
        self.last_display_positions.clear()
        for variable in self.metric_vars.values():
            variable.set("—")

        try:
            config, route = _build_inputs(
                int(self.bus_count_var.get()),
                int(self.traffic_volume_var.get()),
                int(self.signal_count_var.get()),
                int(self.green_var.get()),
                bool(self.bus_lane_var.get()),
                float(self.demand_var.get()),
                self.layout_var.get(),
                int(self.bus_speed_var.get()),
            )
            seed = int(self.seed_var.get())
        except Exception as exc:
            self.run_button.config(state="normal", text="تشغيل المحاكاة")
            self._set_settings_enabled(True)
            messagebox.showerror("إعدادات غير صالحة", str(exc))
            return

        self.pending_settings = self._collect_current_settings(config, route)
        worker = threading.Thread(
            target=self._run_worker,
            args=(config, route, seed, self.pending_settings),
            daemon=True,
        )
        worker.start()
        self.root.after(100, self._poll_worker)

    def _set_settings_enabled(self, enabled: bool) -> None:
        for widget in self.setting_controls:
            if isinstance(widget, ttk.Combobox):
                widget.configure(state="readonly" if enabled else "disabled")
            else:
                widget.configure(state="normal" if enabled else "disabled")
        self._refresh_signal_control_state()

    def _run_worker(self, config: dict, route: dict, seed: int, settings_snapshot: dict[str, Any]) -> None:
        try:
            from simulation.engine import run_simulation

            next_num = self.run_number + 1
            run_id = f"interactive_{next_num:03d}"
            output = run_simulation(config, route, "interactive", run_id, seed)
            output["metadata"]["interactive_settings"] = settings_snapshot
            metrics = compute_full_metrics(output)
            self.run_number = next_num
            out_dir = OUTPUTS / f"run_{self.run_number:03d}"
            export_results(output, metrics, str(out_dir))
            snapshot = build_run_snapshot(run_id, self.run_number, settings_snapshot, output, metrics)
            self.result_queue.put((output, metrics, snapshot, out_dir, None))
        except Exception as exc:  # surfaced in the UI thread
            self.result_queue.put((None, None, None, None, exc))

    def _poll_worker(self) -> None:
        try:
            output, metrics, snapshot, out_dir, error = self.result_queue.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_worker)
            return

        self.run_button.config(state="normal", text="تشغيل المحاكاة")
        self._set_settings_enabled(True)
        if error is not None:
            self.status_var.set("فشل تشغيل المحاكاة")
            messagebox.showerror("خطأ أثناء المحاكاة", str(error))
            return

        self.result = output
        self.metrics = metrics
        self.run_dir = out_dir
        auto_pinned = self.baseline_manager.record_successful_run(snapshot)
        self._refresh_comparison_views(auto_pinned=auto_pinned)

        grouped: dict[float, list[dict]] = {}
        for position in output["positions"]:
            grouped.setdefault(float(position["time_min"]), []).append(position)
        self.frames = sorted(grouped.items())
        self.frame_index = 0
        self.last_display_positions.clear()
        self.timeline_var.set(0.0)
        self.timeline_scale.state(["!disabled"])

        self.metric_vars["avg_waiting_time_min"].set(self._format_metric(metrics.get("avg_waiting_time_min")))
        self.metric_vars["avg_journey_time_min"].set(self._format_metric(metrics.get("avg_journey_time_min")))
        self.metric_vars["avg_bus_delay_min"].set(self._format_metric(metrics.get("avg_bus_delay_min")))
        self.metric_vars["completed_passengers"].set(str(metrics.get("completed_passengers", 0)))
        self.metric_vars["waiting_passengers"].set(str(metrics.get("waiting_passengers", 0)))
        lf = metrics.get("load_factor")
        self.metric_vars["load_factor"].set("—" if lf is None else f"{float(lf) * 100:.1f}%")

        self.pin_baseline_btn.config(state="normal")
        self.reset_baseline_btn.config(state="normal")
        self.status_var.set(f"اكتمل {snapshot.run_id}؛ محفوظ في {out_dir.relative_to(ROOT)}")
        self.play_button.config(state="normal", text="❚❚ إيقاف الحركة")
        self._draw_road()
        self._start_playback()

    def _refresh_comparison_views(self, *, auto_pinned: bool = False) -> None:
        baseline = self.baseline_manager.baseline
        latest = self.baseline_manager.latest
        if baseline is None or latest is None:
            self.baseline_badge_var.set("الأساس المثبّت: لا يوجد بعد")
            self.experiment_badge_var.set("التجربة الحالية: لم تُشغّل بعد")
            return

        b_set = baseline.settings
        self.baseline_badge_var.set(
            f"الأساس: {baseline.run_id} ({b_set['bus_count']} أتوبيس، {b_set['traffic_volume_veh_per_hour']} م/س، بذرة {b_set['seed']})"
        )
        self.experiment_badge_var.set(
            f"التجربة الحالية: {latest.run_id} | مقارنة بالأساس المثبّت: {baseline.run_id}"
        )

        param_diff = compute_parameter_diff(baseline.settings, latest.settings)
        rows = build_comparison_rows(baseline, latest)
        explanation = generate_impact_explanation(baseline, latest, param_diff, rows)

        # Update KPI card deltas relative to pinned Baseline
        row_map = {row["key"]: row for row in rows}
        for key, label in self.metric_delta_labels.items():
            row = row_map.get(key)
            if auto_pinned or baseline.run_id == latest.run_id:
                self.metric_delta_vars[key].set("تشغيل الأساس المثبّت")
                label.configure(fg="#1d4ed8")
            elif row is None or row["status"] == "unavailable":
                self.metric_delta_vars[key].set("غير متاح")
                label.configure(fg="#64748b")
            else:
                self.metric_delta_vars[key].set(f"{row['diff_text']} ({row['status_text']})")
                color = "#16845b" if row["status"] == "improved" else ("#c2413b" if row["status"] == "regressed" else "#475569")
                label.configure(fg=color)

        # Update Parameter Diff & Fairness Warnings
        if param_diff["changed"]:
            changed_txt = " | ".join(f"{c['label']}: {c['before_text']} ← {c['after_text']}" for c in param_diff["changed"])
            self.diff_summary_var.set(f"الإعدادات المتغيّرة: {changed_txt}")
        else:
            self.diff_summary_var.set("لم تتغير أي إعدادات عن الأساس المثبّت.")

        if param_diff["fairness_warnings"]:
            self.fairness_var.set(" • ".join(param_diff["fairness_warnings"]))
            self.fairness_label.configure(bg="#fef3c7", fg="#92400e")
        else:
            self.fairness_var.set("مقارنة منضبطة: نفس معدل الطلب وبذرة العشوائية ومدة المحاكاة (180 دقيقة).")
            self.fairness_label.configure(bg="#dcfce7", fg="#166534")

        # Populate Comparison Treeview
        for item in self.compare_tree.get_children():
            self.compare_tree.delete(item)
        for row in rows:
            self.compare_tree.insert(
                "",
                "end",
                values=(row["label"], row["before_text"], row["after_text"], row["diff_text"], row["pct_text"], row["status_text"]),
            )

        # Populate Explanation Text
        self.explanation_text.configure(state="normal")
        self.explanation_text.delete("1.0", "end")
        self.explanation_text.insert("1.0", explanation)
        self.explanation_text.configure(state="disabled")

    def _pin_latest_as_baseline(self) -> None:
        if self.baseline_manager.latest is None:
            return
        pinned = self.baseline_manager.pin_latest_as_baseline()
        self._refresh_comparison_views()
        self.status_var.set(f"تم تثبيت {pinned.run_id} كأساس جديد للمقارنة")

    def _reset_baseline(self) -> None:
        if self.baseline_manager.baseline is None:
            return
        confirmed = messagebox.askyesno(
            "تأكيد إعادة ضبط الأساس",
            "هل تريد مسح الأساس المثبّت حالياً؟ سيصبح التشغيل التالي هو الأساس الجديد.",
        )
        if not confirmed:
            return
        self.baseline_manager.reset_baseline()
        self.baseline_badge_var.set("الأساس المثبّت: لا يوجد (التشغيل التالي سيُثبّت كأساس)")
        self.reset_baseline_btn.config(state="disabled")
        self.status_var.set("تم مسح الأساس؛ شغّل محاكاة جديدة لتثبيت أساس جديد")

    def _on_timeline_scrub(self, value_str: str) -> None:
        if self._scrubbing or not self.frames:
            return
        target_min = float(value_str)
        if self.is_playing:
            self._stop_playback()
            self.play_button.config(text="▶ استكمال الحركة")
        idx = min(
            range(len(self.frames)),
            key=lambda i: abs(self.frames[i][0] - target_min),
        )
        self.frame_index = idx
        self.last_display_positions.clear()
        time_min, _ = self.frames[self.frame_index]
        self.time_var.set(f"الوقت: {time_min:.1f} / 180 دقيقة")
        self._draw_vehicles_at_current_frame()

    @staticmethod
    def _format_metric(value) -> str:
        return "—" if value is None else f"{float(value):.2f}"

    def _toggle_play(self) -> None:
        if self.is_playing:
            self._stop_playback()
            self.play_button.config(text="▶ استكمال الحركة")
        else:
            self._start_playback()
            self.play_button.config(text="❚❚ إيقاف الحركة")

    def _start_playback(self) -> None:
        if not self.frames:
            return
        self.is_playing = True
        self._play_next()

    def _stop_playback(self) -> None:
        self.is_playing = False
        if hasattr(self, "after_id"):
            self.root.after_cancel(self.after_id)

    def _play_next(self) -> None:
        if not self.is_playing or not self.frames:
            return
        if self.frame_index >= len(self.frames):
            self.frame_index = 0
            self.last_display_positions.clear()
        time_min, _positions = self.frames[self.frame_index]
        self.time_var.set(f"الوقت: {time_min:.1f} / 180 دقيقة")
        self._scrubbing = True
        try:
            self.timeline_var.set(time_min)
        finally:
            self._scrubbing = False
        self._draw_vehicles_at_current_frame()
        self.frame_index += 1
        speed = float(self.speed_var.get().replace("x", ""))
        self.after_id = self.root.after(max(30, int(150 / speed)), self._play_next)


def main() -> None:
    if tk is None:
        raise RuntimeError("Tkinter is required to launch the Interactive Road Simulator.")
    root = tk.Tk()
    RoadSimulatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
