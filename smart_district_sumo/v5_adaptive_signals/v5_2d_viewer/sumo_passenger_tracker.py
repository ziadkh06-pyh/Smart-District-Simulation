"""Standalone, deterministic Level 5 passenger state tracker and personinfo XML parser.

Stage P2.1 — Completely independent of Tkinter, SUMO, TraCI, and the production
simulation worker. Accepts normalized observations via ``PassengerStepObservation``
and emits immutable ``LivePassengerSnapshot`` summaries.

Design invariants:
- Strictly distinguishes known zero (``0`` / empty tuple) from unavailable
  (``None``) and not-yet-observed states.
- Never invents individual boarding or alighting identities when only aggregate
  bus occupancy counts (``vehicle.getPersonNumber``) are supplied.
- Never double-counts aggregate bus occupancy alongside individually identified
  onboard passengers.
- Reports ``reconciliation_complete=True`` only when all categories in
  ``Departed = Walking + Waiting + Onboard + Completed + Failed/Removed``
  are authoritatively observable and balance exactly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
from pathlib import Path
import statistics
from typing import Mapping
import xml.etree.ElementTree as ET


class PassengerState(str, Enum):
    """Logical lifecycle states for an observed passenger."""

    WALKING_TO_STOP = "WALKING_TO_STOP"
    WAITING_AT_STOP = "WAITING_AT_STOP"
    ONBOARD_BUS = "ONBOARD_BUS"
    WALKING_EGRESS = "WALKING_EGRESS"
    COMPLETED = "COMPLETED"
    FAILED_OR_REMOVED = "FAILED_OR_REMOVED"
    UNKNOWN = "UNKNOWN"


@dataclass
class PassengerRecord:
    """Mutable internal per-passenger lifecycle record owned by PassengerTracker."""

    person_id: str
    state: PassengerState
    depart_time_s: float | None = None
    current_stop_id: str | None = None
    wait_start_time_s: float | None = None
    bus_id: str | None = None
    boarding_time_s: float | None = None
    alighting_time_s: float | None = None
    completion_time_s: float | None = None
    verified_wait_duration_s: float | None = None
    failure_reason: str | None = None


@dataclass(frozen=True)
class PassengerStepObservation:
    """Normalized single-step observation injected into PassengerTracker.

    Any field set to ``None`` means that observation channel was unavailable on
    this step (distinct from an empty tuple/dict, which means observed zero).
    """

    sim_time_s: float
    departed_person_ids: tuple[str, ...] | None = None
    arrived_person_ids: tuple[str, ...] | None = None
    active_person_ids: tuple[str, ...] | None = None
    waiting_by_stop: Mapping[str, tuple[str, ...]] | None = None
    bus_occupancy_counts: Mapping[str, int] | None = None
    onboard_by_bus: Mapping[str, tuple[str, ...]] | None = None
    walking_person_ids: tuple[str, ...] | None = None
    failed_removed_events: Mapping[str, str] | None = None


@dataclass(frozen=True)
class LivePassengerSnapshot:
    """Immutable snapshot of instantaneous and cumulative passenger accounting."""

    sim_time_s: float
    departed_total: int | None
    active_pax: int | None
    walking_pax: int | None
    waiting_pax: int | None
    onboard_pax: int | None
    known_onboard_pax: int | None
    unknown_onboard_pax: int | None
    completed_total: int | None
    failed_removed_total: int
    waiting_by_stop: dict[str, int] | None
    onboard_by_bus: dict[str, int] | None
    live_avg_wait_s: float | None
    live_max_wait_s: float | None
    completed_avg_journey_s: float | None
    completed_avg_wait_s: float | None
    reconciliation_complete: bool
    data_quality_notes: tuple[str, ...] = ()
    # Stage 5.3-D.2 (additive, read-only aggregates accumulated live):
    # verified total waits of completed passengers + per-boarding-stop waits.
    completed_wait_observations_s: tuple[float, ...] = ()
    per_stop_waiting_s: dict[str, dict] = field(default_factory=dict)


@dataclass(frozen=True)
class FinalizedPassengerSummary:
    """Shutdown summary preserving incomplete active states without fabricating completions."""

    final_sim_time_s: float | None
    departed_total: int | None
    completed_total: int | None
    failed_removed_total: int
    still_waiting_at_end: int | None
    still_onboard_at_end: int | None
    still_walking_at_end: int | None
    reconciliation_complete: bool
    completed_avg_journey_s: float | None
    completed_avg_wait_s: float | None
    data_quality_notes: tuple[str, ...] = ()


class PassengerTracker:
    """Deterministic passenger state tracker operating purely on injected observations."""

    def __init__(self) -> None:
        self._records: dict[str, PassengerRecord] = {}
        self._departed_ids: set[str] = set()
        self._completed_ids: set[str] = set()
        self._failed_ids: set[str] = set()
        self._ever_observed_departures: bool = False
        self._ever_observed_arrivals: bool = False
        self._last_sim_time_s: float | None = None
        self._last_snapshot: LivePassengerSnapshot | None = None
        # Additive live aggregates (Stage 5.3-D.2): per-boarding-stop leg waits,
        # appended at the moment a waiting passenger boarded (stop still known).
        self._wait_by_stop: dict[str, list[float]] = {}

    @property
    def records(self) -> Mapping[str, PassengerRecord]:
        return self._records

    @property
    def last_snapshot(self) -> LivePassengerSnapshot | None:
        return self._last_snapshot

    def update(self, obs: PassengerStepObservation) -> LivePassengerSnapshot:
        """Process one normalized observation step and return an immutable snapshot."""
        t = float(obs.sim_time_s)
        notes: list[str] = []
        has_inconsistency = False

        if self._last_sim_time_s is not None and t < self._last_sim_time_s:
            notes.append(
                f"out_of_order_timestamp: received t={t:.2f}s < previous t={self._last_sim_time_s:.2f}s; step ignored"
            )
            if self._last_snapshot is not None:
                return LivePassengerSnapshot(
                    **{
                        **self._last_snapshot.__dict__,
                        "reconciliation_complete": False,
                        "data_quality_notes": tuple(notes),
                    }
                )
            return LivePassengerSnapshot(
                sim_time_s=t,
                departed_total=None,
                active_pax=None,
                walking_pax=None,
                waiting_pax=None,
                onboard_pax=None,
                known_onboard_pax=None,
                unknown_onboard_pax=None,
                completed_total=None,
                failed_removed_total=len(self._failed_ids),
                waiting_by_stop=None,
                onboard_by_bus=None,
                live_avg_wait_s=None,
                live_max_wait_s=None,
                completed_avg_journey_s=None,
                completed_avg_wait_s=None,
                reconciliation_complete=False,
                data_quality_notes=tuple(notes),
            )
        self._last_sim_time_s = t

        # 1. Detect same-step conflicting terminal events (failed + arrived for same person)
        failed_input = dict(obs.failed_removed_events) if obs.failed_removed_events is not None else {}
        arrived_input_set = set(obs.arrived_person_ids) if obs.arrived_person_ids is not None else set()
        terminal_conflicts = set(failed_input.keys()) & arrived_input_set
        if terminal_conflicts:
            has_inconsistency = True
            for pid in sorted(terminal_conflicts):
                notes.append(f"conflicting_terminal_event:{pid}")

        # Explicit failed / removed events (deterministic: conflicting persons stay FAILED_OR_REMOVED)
        if obs.failed_removed_events is not None:
            for pid, reason in obs.failed_removed_events.items():
                if pid in self._completed_ids:
                    has_inconsistency = True
                    notes.append(f"ignored_failure_for_completed_person:{pid}")
                    continue
                self._failed_ids.add(pid)
                rec = self._records.get(pid)
                if rec is None:
                    rec = PassengerRecord(person_id=pid, state=PassengerState.FAILED_OR_REMOVED)
                    self._records[pid] = rec
                rec.state = PassengerState.FAILED_OR_REMOVED
                rec.current_stop_id = None
                rec.wait_start_time_s = None
                rec.bus_id = None
                rec.failure_reason = str(reason)

        # 2. Newly departed persons
        if obs.departed_person_ids is not None:
            self._ever_observed_departures = True
            for pid in obs.departed_person_ids:
                if pid in self._departed_ids:
                    notes.append(f"duplicate_departure:{pid}")
                    continue
                self._departed_ids.add(pid)
                rec = self._records.get(pid)
                if rec is None:
                    self._records[pid] = PassengerRecord(
                        person_id=pid,
                        state=PassengerState.WALKING_TO_STOP,
                        depart_time_s=t,
                    )
                elif rec.depart_time_s is None:
                    rec.depart_time_s = t

        # 3. Newly arrived (completed) persons
        arrived_set: set[str] = set()
        if obs.arrived_person_ids is not None:
            self._ever_observed_arrivals = True
            for pid in obs.arrived_person_ids:
                if pid in terminal_conflicts:
                    # Do not silently promote a conflicting failed person to completed
                    continue
                if pid in self._completed_ids:
                    notes.append(f"duplicate_arrival:{pid}")
                    continue
                arrived_set.add(pid)
                self._completed_ids.add(pid)
                self._failed_ids.discard(pid)
                rec = self._records.get(pid)
                if rec is None:
                    has_inconsistency = True
                    notes.append(f"arrival_without_prior_departure:{pid}")
                    rec = PassengerRecord(
                        person_id=pid,
                        state=PassengerState.COMPLETED,
                        depart_time_s=None,
                        completion_time_s=t,
                    )
                    self._records[pid] = rec
                else:
                    if rec.state == PassengerState.ONBOARD_BUS and rec.alighting_time_s is None:
                        rec.alighting_time_s = t
                    rec.state = PassengerState.COMPLETED
                    rec.current_stop_id = None
                    rec.wait_start_time_s = None
                    rec.bus_id = None
                    rec.completion_time_s = t

        # Precompute authoritative active set (when provided) to validate stop/bus membership
        active_set: set[str] | None = None
        if obs.active_person_ids is not None:
            active_set = {
                pid for pid in obs.active_person_ids if pid not in self._completed_ids and pid not in self._failed_ids
            }

        # 4. Authoritative individual onboard IDs (ONLY when explicitly provided)
        known_onboard_ids: set[str] = set()
        known_onboard_by_bus: dict[str, set[str]] = {}
        if obs.onboard_by_bus is not None:
            for bus_id, pids in obs.onboard_by_bus.items():
                bus_set: set[str] = set()
                for pid in pids:
                    if pid in self._completed_ids or pid in self._failed_ids:
                        continue
                    if active_set is not None and pid not in active_set:
                        has_inconsistency = True
                        notes.append(f"non_active_onboard_person:{pid}")
                        continue
                    if pid in known_onboard_ids:
                        has_inconsistency = True
                        notes.append(f"duplicate_onboard_person:{pid}")
                        continue
                    bus_set.add(pid)
                    known_onboard_ids.add(pid)
                    rec = self._records.get(pid)
                    if rec is None:
                        rec = PassengerRecord(person_id=pid, state=PassengerState.ONBOARD_BUS)
                        self._records[pid] = rec
                    if rec.state == PassengerState.WAITING_AT_STOP and rec.wait_start_time_s is not None:
                        leg_wait = max(0.0, t - rec.wait_start_time_s)
                        rec.verified_wait_duration_s = (
                            leg_wait
                            if rec.verified_wait_duration_s is None
                            else rec.verified_wait_duration_s + leg_wait
                        )
                        if rec.current_stop_id is not None:
                            self._wait_by_stop.setdefault(rec.current_stop_id, []).append(leg_wait)
                    if rec.state != PassengerState.ONBOARD_BUS:
                        rec.boarding_time_s = t
                    rec.state = PassengerState.ONBOARD_BUS
                    rec.bus_id = bus_id
                    rec.current_stop_id = None
                    rec.wait_start_time_s = None
                known_onboard_by_bus[bus_id] = bus_set

            # Authoritative alighting: previously ONBOARD_BUS, no longer in known_onboard_ids, not completed/failed
            for pid, rec in self._records.items():
                if (
                    rec.state == PassengerState.ONBOARD_BUS
                    and pid not in known_onboard_ids
                    and pid not in self._completed_ids
                    and pid not in self._failed_ids
                ):
                    rec.alighting_time_s = t
                    rec.bus_id = None
                    rec.state = PassengerState.WALKING_EGRESS

        # 5. Authoritative waiting queues by bus stop (onboard takes precedence to prevent double counting)
        waiting_ids: set[str] = set()
        waiting_counts_by_stop: dict[str, int] | None = None
        if obs.waiting_by_stop is not None:
            waiting_counts_by_stop = {}
            for stop_id, pids in obs.waiting_by_stop.items():
                valid_pids: set[str] = set()
                for pid in pids:
                    if pid in self._completed_ids or pid in self._failed_ids or pid in known_onboard_ids:
                        continue
                    if active_set is not None and pid not in active_set:
                        has_inconsistency = True
                        notes.append(f"non_active_waiting_person:{pid}")
                        continue
                    if pid in waiting_ids:
                        has_inconsistency = True
                        notes.append(f"duplicate_waiting_person:{pid}")
                        continue
                    valid_pids.add(pid)
                    waiting_ids.add(pid)
                    rec = self._records.get(pid)
                    if rec is None:
                        rec = PassengerRecord(person_id=pid, state=PassengerState.WAITING_AT_STOP)
                        self._records[pid] = rec
                    if rec.state != PassengerState.WAITING_AT_STOP or rec.current_stop_id != stop_id:
                        rec.wait_start_time_s = t
                    rec.state = PassengerState.WAITING_AT_STOP
                    rec.current_stop_id = stop_id
                    rec.bus_id = None
                waiting_counts_by_stop[stop_id] = len(valid_pids)

            # Persons who left a waiting queue without authoritative onboard IDs transition to UNKNOWN
            # (NEVER guess individual boarding or bus_id!)
            for pid, rec in self._records.items():
                if (
                    rec.state == PassengerState.WAITING_AT_STOP
                    and pid not in waiting_ids
                    and pid not in known_onboard_ids
                    and pid not in self._completed_ids
                    and pid not in self._failed_ids
                ):
                    rec.current_stop_id = None
                    rec.wait_start_time_s = None
                    rec.state = PassengerState.UNKNOWN

        # 6. Explicit walking IDs if observed
        explicit_walking_ids: set[str] | None = None
        if obs.walking_person_ids is not None:
            explicit_walking_ids = set()
            for pid in obs.walking_person_ids:
                if pid in self._completed_ids or pid in self._failed_ids:
                    continue
                if pid in waiting_ids or pid in known_onboard_ids:
                    continue
                if active_set is not None and pid not in active_set:
                    has_inconsistency = True
                    notes.append(f"non_active_walking_person:{pid}")
                    continue
                explicit_walking_ids.add(pid)
                rec = self._records.get(pid)
                if rec is None:
                    rec = PassengerRecord(person_id=pid, state=PassengerState.WALKING_TO_STOP)
                    self._records[pid] = rec
                elif rec.alighting_time_s is not None:
                    rec.state = PassengerState.WALKING_EGRESS
                else:
                    rec.state = PassengerState.WALKING_TO_STOP

        # 7. Active person reconciliation (detect silent disappearance -> FAILED_OR_REMOVED)
        if active_set is not None:
            for pid in list(self._departed_ids):
                if pid in self._completed_ids or pid in self._failed_ids:
                    continue
                if pid not in active_set:
                    self._failed_ids.add(pid)
                    rec = self._records[pid]
                    rec.state = PassengerState.FAILED_OR_REMOVED
                    rec.current_stop_id = None
                    rec.wait_start_time_s = None
                    rec.bus_id = None
                    rec.failure_reason = rec.failure_reason or "disappeared_without_arrival"
                    notes.append(f"disappeared_without_arrival:{pid}")

        # 8. Aggregate onboard accounting (never double-count known + aggregate occupancy)
        onboard_by_bus_counts: dict[str, int] | None = None
        known_onboard_pax: int | None = None
        unknown_onboard_pax: int | None = None
        onboard_pax: int | None = None

        if obs.onboard_by_bus is not None or obs.bus_occupancy_counts is not None:
            onboard_by_bus_counts = {}
            all_buses = set(known_onboard_by_bus.keys()) | set((obs.bus_occupancy_counts or {}).keys())
            known_total = 0
            unknown_total = 0
            for bid in sorted(all_buses):
                k_cnt = len(known_onboard_by_bus.get(bid, ()))
                if obs.bus_occupancy_counts is not None and bid in obs.bus_occupancy_counts:
                    agg_cnt = int(obs.bus_occupancy_counts[bid])
                    if agg_cnt < 0:
                        has_inconsistency = True
                        notes.append(f"negative_bus_occupancy:{bid}")
                        agg_cnt = 0
                    if agg_cnt < k_cnt:
                        has_inconsistency = True
                        notes.append(f"occupancy_less_than_known_ids:{bid}")
                    unk_cnt = max(0, agg_cnt - k_cnt)
                    tot_cnt = max(k_cnt, agg_cnt)
                else:
                    unk_cnt = 0
                    tot_cnt = k_cnt
                onboard_by_bus_counts[bid] = tot_cnt
                known_total += k_cnt
                unknown_total += unk_cnt
            known_onboard_pax = known_total
            unknown_onboard_pax = unknown_total
            onboard_pax = known_total + unknown_total

        waiting_pax: int | None = len(waiting_ids) if obs.waiting_by_stop is not None else None
        active_pax: int | None = len(active_set) if active_set is not None else None

        # 9. Walking count: explicit observation OR exact residual only when all inputs are present & valid
        walking_pax: int | None = None
        if explicit_walking_ids is not None:
            walking_pax = len(explicit_walking_ids)
        elif active_pax is not None and waiting_pax is not None and onboard_pax is not None:
            residual = active_pax - waiting_pax - onboard_pax
            if residual >= 0:
                walking_pax = residual
            else:
                has_inconsistency = True
                notes.append(
                    f"inconsistent_active_residual: active={active_pax} < waiting={waiting_pax} + onboard={onboard_pax}"
                )
        else:
            notes.append("walking_pax_unavailable: requires explicit walking_person_ids or complete active/waiting/onboard")

        # 10. Conservation check (requires current-step departure & arrival channels + zero inconsistencies)
        departed_total: int | None = len(self._departed_ids) if self._ever_observed_departures else None
        completed_total: int | None = len(self._completed_ids) if self._ever_observed_arrivals else None
        failed_total = len(self._failed_ids)

        current_channels_complete = (
            obs.departed_person_ids is not None
            and obs.arrived_person_ids is not None
            and departed_total is not None
            and completed_total is not None
            and walking_pax is not None
            and waiting_pax is not None
            and onboard_pax is not None
        )
        reconciliation_complete = False
        if not current_channels_complete:
            notes.append("reconciliation_incomplete: one or more current-step observation channels unavailable")
        elif has_inconsistency:
            notes.append("reconciliation_incomplete: observation inconsistencies detected")
        else:
            rhs = walking_pax + waiting_pax + onboard_pax + completed_total + failed_total
            if rhs == departed_total:
                reconciliation_complete = True
            else:
                notes.append(
                    f"conservation_mismatch: departed={departed_total} != "
                    f"walking({walking_pax})+waiting({waiting_pax})+onboard({onboard_pax})"
                    f"+completed({completed_total})+failed({failed_total})={rhs}"
                )

        # 11. Time metrics (instantaneous current wait; cumulative completed metrics only when complete)
        live_avg_wait_s: float | None = None
        live_max_wait_s: float | None = None
        if obs.waiting_by_stop is not None and waiting_ids:
            waits = [
                max(0.0, t - self._records[pid].wait_start_time_s)
                for pid in waiting_ids
                if pid in self._records and self._records[pid].wait_start_time_s is not None
            ]
            if len(waits) == len(waiting_ids):
                live_avg_wait_s = round(statistics.fmean(waits), 3)
                live_max_wait_s = round(max(waits), 3)

        completed_avg_journey_s: float | None = None
        completed_avg_wait_s: float | None = None
        wait_vals: list[float] = []
        if self._completed_ids:
            journey_vals: list[float] = []
            wait_vals: list[float] = []
            all_have_journey = True
            all_have_wait = True
            for pid in self._completed_ids:
                rec = self._records[pid]
                if rec.depart_time_s is not None and rec.completion_time_s is not None and rec.completion_time_s >= rec.depart_time_s:
                    journey_vals.append(rec.completion_time_s - rec.depart_time_s)
                else:
                    all_have_journey = False
                if rec.verified_wait_duration_s is not None:
                    wait_vals.append(rec.verified_wait_duration_s)
                else:
                    all_have_wait = False
            if all_have_journey and journey_vals:
                completed_avg_journey_s = round(statistics.fmean(journey_vals), 3)
            if all_have_wait and wait_vals:
                completed_avg_wait_s = round(statistics.fmean(wait_vals), 3)
        # Additive live aggregates for provisional dashboards (read-only):
        # completed passengers' verified total waits + per-boarding-stop leg waits.
        completed_wait_observations_s = tuple(wait_vals)
        per_stop_waiting_s: dict[str, dict] = {
            stop_id: {
                "mean_s": round(statistics.fmean(vals), 3),
                "n": len(vals),
                "max_s": round(max(vals), 3),
            }
            for stop_id, vals in sorted(self._wait_by_stop.items())
            if vals
        }

        snap = LivePassengerSnapshot(
            sim_time_s=t,
            departed_total=departed_total,
            active_pax=active_pax,
            walking_pax=walking_pax,
            waiting_pax=waiting_pax,
            onboard_pax=onboard_pax,
            known_onboard_pax=known_onboard_pax,
            unknown_onboard_pax=unknown_onboard_pax,
            completed_total=completed_total,
            failed_removed_total=failed_total,
            waiting_by_stop=waiting_counts_by_stop,
            onboard_by_bus=onboard_by_bus_counts,
            live_avg_wait_s=live_avg_wait_s,
            live_max_wait_s=live_max_wait_s,
            completed_avg_journey_s=completed_avg_journey_s,
            completed_avg_wait_s=completed_avg_wait_s,
            reconciliation_complete=reconciliation_complete,
            data_quality_notes=tuple(notes),
            completed_wait_observations_s=completed_wait_observations_s,
            per_stop_waiting_s=per_stop_waiting_s,
        )
        self._last_snapshot = snap
        return snap

    def finalize(self) -> FinalizedPassengerSummary:
        """Finalize state at simulation end without inventing completed journeys."""
        snap = self._last_snapshot
        if snap is None:
            return FinalizedPassengerSummary(
                final_sim_time_s=None,
                departed_total=None,
                completed_total=None,
                failed_removed_total=0,
                still_waiting_at_end=None,
                still_onboard_at_end=None,
                still_walking_at_end=None,
                reconciliation_complete=False,
                completed_avg_journey_s=None,
                completed_avg_wait_s=None,
                data_quality_notes=("no_observations_recorded",),
            )
        return FinalizedPassengerSummary(
            final_sim_time_s=snap.sim_time_s,
            departed_total=snap.departed_total,
            completed_total=snap.completed_total,
            failed_removed_total=snap.failed_removed_total,
            still_waiting_at_end=snap.waiting_pax,
            still_onboard_at_end=snap.onboard_pax,
            still_walking_at_end=snap.walking_pax,
            reconciliation_complete=snap.reconciliation_complete,
            completed_avg_journey_s=snap.completed_avg_journey_s,
            completed_avg_wait_s=snap.completed_avg_wait_s,
            data_quality_notes=snap.data_quality_notes,
        )


# ── Verified SUMO 1.29.0 <personinfo> XML Parser ─────────────────────────────

@dataclass(frozen=True)
class WalkStageRecord:
    depart_s: float | None
    arrival_s: float | None
    duration_s: float | None
    route_length_m: float | None


@dataclass(frozen=True)
class RideStageRecord:
    vehicle_id: str | None
    depart_s: float | None
    arrival_s: float | None
    duration_s: float | None
    waiting_time_s: float | None
    route_length_m: float | None


@dataclass(frozen=True)
class PersonJourneyRecord:
    """Verified completed person journey parsed from SUMO tripinfo.xml <personinfo>."""

    person_id: str
    depart_s: float
    arrival_s: float | None
    duration_s: float | None
    waiting_time_s: float | None
    travel_time_s: float | None
    time_loss_s: float | None
    walk_stages: tuple[WalkStageRecord, ...]
    ride_stages: tuple[RideStageRecord, ...]
    completed: bool


@dataclass(frozen=True)
class PersonInfoParseResult:
    records: tuple[PersonJourneyRecord, ...]
    incomplete_count: int
    duplicate_ids: tuple[str, ...]
    parse_errors: tuple[str, ...]


def _parse_opt_float(raw: str | None) -> float | None:
    if raw is None or raw.strip() == "":
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def parse_personinfo_xml(source: Path | str) -> PersonInfoParseResult:
    """Parse SUMO 1.29.0 <personinfo> records from a tripinfo.xml file or string.

    Never fabricates missing fields and never marks incomplete journeys as
    completed. Handles empty files, missing optional attributes, duplicate IDs,
    and malformed/truncated XML cleanly.
    """
    if isinstance(source, Path):
        if not source.is_file():
            return PersonInfoParseResult((), 0, (), (f"file_not_found:{source}",))
        xml_text = source.read_text(encoding="utf-8", errors="replace")
    else:
        xml_text = str(source)

    if not xml_text.strip():
        return PersonInfoParseResult((), 0, (), ("empty_xml",))

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return PersonInfoParseResult((), 0, (), (f"xml_parse_error:{exc}",))

    records: list[PersonJourneyRecord] = []
    seen_ids: set[str] = set()
    duplicates: list[str] = []
    incomplete_count = 0
    errors: list[str] = []

    for elem in root.findall("personinfo"):
        pid = str(elem.attrib.get("id", "")).strip()
        if not pid:
            errors.append("personinfo_missing_id")
            continue
        if pid in seen_ids:
            duplicates.append(pid)
            continue
        seen_ids.add(pid)

        depart_s = _parse_opt_float(elem.attrib.get("depart"))
        if depart_s is None or depart_s < 0.0:
            incomplete_count += 1
            errors.append(f"personinfo_invalid_depart:{pid}")
            continue

        duration_s = _parse_opt_float(elem.attrib.get("duration"))
        waiting_s = _parse_opt_float(elem.attrib.get("waitingTime"))
        travel_s = _parse_opt_float(elem.attrib.get("traveltime"))
        time_loss_s = _parse_opt_float(elem.attrib.get("timeLoss"))

        walk_stages: list[WalkStageRecord] = []
        ride_stages: list[RideStageRecord] = []
        last_stage_arrival: float | None = None
        has_unfinished_stage = False

        for child in elem:
            tag = child.tag
            if tag == "walk":
                w_dep = _parse_opt_float(child.attrib.get("depart"))
                w_arr = _parse_opt_float(child.attrib.get("arrival"))
                w_dur = _parse_opt_float(child.attrib.get("duration"))
                w_len = _parse_opt_float(child.attrib.get("routeLength"))
                if w_arr is None or w_arr < 0.0 or w_dur is None or w_dur < 0.0:
                    has_unfinished_stage = True
                else:
                    last_stage_arrival = w_arr
                walk_stages.append(WalkStageRecord(w_dep, w_arr, w_dur, w_len))
            elif tag == "ride":
                veh = child.attrib.get("vehicle")
                if veh is not None and veh.strip() in ("", "NULL"):
                    veh = None
                r_dep = _parse_opt_float(child.attrib.get("depart"))
                r_arr = _parse_opt_float(child.attrib.get("arrival"))
                r_dur = _parse_opt_float(child.attrib.get("duration"))
                r_wait = _parse_opt_float(child.attrib.get("waitingTime"))
                r_len = _parse_opt_float(child.attrib.get("routeLength"))
                if veh is None or r_arr is None or r_arr < 0.0 or r_dur is None or r_dur < 0.0:
                    has_unfinished_stage = True
                else:
                    last_stage_arrival = r_arr
                ride_stages.append(RideStageRecord(veh, r_dep, r_arr, r_dur, r_wait, r_len))

        # Arrival time verified from explicit attribute or final completed stage
        explicit_arr = _parse_opt_float(elem.attrib.get("arrival"))
        arrival_s = explicit_arr if (explicit_arr is not None and explicit_arr >= 0.0) else last_stage_arrival
        has_any_stage = bool(walk_stages or ride_stages)
        is_completed = (
            duration_s is not None
            and duration_s >= 0.0
            and arrival_s is not None
            and arrival_s >= depart_s
            and has_any_stage
            and not has_unfinished_stage
        )
        if not is_completed:
            incomplete_count += 1

        records.append(
            PersonJourneyRecord(
                person_id=pid,
                depart_s=depart_s,
                arrival_s=arrival_s if is_completed else None,
                duration_s=duration_s if is_completed else None,
                waiting_time_s=waiting_s,
                travel_time_s=travel_s if is_completed else None,
                time_loss_s=time_loss_s,
                walk_stages=tuple(walk_stages),
                ride_stages=tuple(ride_stages),
                completed=is_completed,
            )
        )

    return PersonInfoParseResult(
        records=tuple(records),
        incomplete_count=incomplete_count,
        duplicate_ids=tuple(duplicates),
        parse_errors=tuple(errors),
    )


__all__ = [
    "FinalizedPassengerSummary",
    "LivePassengerSnapshot",
    "PassengerRecord",
    "PassengerState",
    "PassengerStepObservation",
    "PassengerTracker",
    "PersonInfoParseResult",
    "PersonJourneyRecord",
    "RideStageRecord",
    "WalkStageRecord",
    "parse_personinfo_xml",
]
