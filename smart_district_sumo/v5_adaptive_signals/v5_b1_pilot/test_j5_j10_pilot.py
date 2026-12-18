"""Unit and static-network validation tests for J5/J10 V5-B1 pilot (no SUMO run)."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from j5_j10_adaptive_pilot import GREEN_PHASES, J5J10AdaptivePilot, J5_SPECS, J10_SPECS

PILOT_DIR = Path(__file__).resolve().parent
SUMO_ROOT = PILOT_DIR.parent.parent
E4J_NET = SUMO_ROOT / "v5_adaptive_signals" / "v5_visual_preview" / "inputs" / "smart_district_e4j.net.xml"
BUS_STOPS = SUMO_ROOT / "v5_adaptive_signals" / "v5_visual_preview" / "inputs" / "busStops.add.xml"
DET_TPL = PILOT_DIR / "j5_j10_detectors_template.add.xml"

J5_PHASES = [
    (30, "rrrGGGrrrrrr"), (4, "rrryyyrrrrrr"), (2, "rrrrrrrrrrrr"),
    (20, "rrrrrrrrrGGG"), (3, "rrrrrrrrryyy"), (2, "rrrrrrrrrrrr"),
    (30, "rrrrrrGGGrrr"), (4, "rrrrrryyyrrr"), (2, "rrrrrrrrrrrr"),
    (20, "GGGrrrrrrrrr"), (3, "yyyrrrrrrrrr"), (2, "rrrrrrrrrrrr"),
]
J10_PHASES = [
    (30, "rrrrrrrrrGGG"), (4, "rrrrrrrrryyy"), (2, "rrrrrrrrrrrr"),
    (20, "rrrGGGrrrrrr"), (3, "rrryyyrrrrrr"), (2, "rrrrrrrrrrrr"),
    (30, "GGGrrrrrrrrr"), (4, "yyyrrrrrrrrr"), (2, "rrrrrrrrrrrr"),
    (20, "rrrrrrGGGrrr"), (3, "rrrrrryyyrrr"), (2, "rrrrrrrrrrrr"),
]


class MockTraCIException(Exception):
    pass


class MockFatalTraCIError(Exception):
    pass


@dataclass
class MockPilotTraCI:
    TraCIException = MockTraCIException
    FatalTraCIError = MockFatalTraCIError

    phases: dict[str, int] = field(default_factory=lambda: {"J5": 0, "J10": 0})
    timers: dict[str, int] = field(default_factory=lambda: {"J5": 0, "J10": 0})
    overrides: dict[str, float | None] = field(default_factory=lambda: {"J5": None, "J10": None})
    programs: dict[str, str] = field(default_factory=lambda: {"J5": "adaptive", "J10": "adaptive"})
    det_num: dict[str, int] = field(default_factory=dict)
    det_jam: dict[str, float] = field(default_factory=dict)
    det_occ: dict[str, float] = field(default_factory=dict)
    calls: list[tuple] = field(default_factory=list)
    fail_on_call: dict[tuple[str, str], Exception] = field(default_factory=dict)

    def __post_init__(self):
        self.trafficlight = _TL(self)
        self.lanearea = _LA(self)

    def step_clock(self) -> None:
        table = {"J5": J5_PHASES, "J10": J10_PHASES}
        for jid in ("J5", "J10"):
            self.timers[jid] += 1
            lim = self.overrides[jid] if self.overrides[jid] is not None else table[jid][self.phases[jid]][0]
            if self.timers[jid] >= lim:
                self.phases[jid] = (self.phases[jid] + 1) % 12
                self.timers[jid] = 0
                self.overrides[jid] = None


class _TL:
    def __init__(self, r: MockPilotTraCI):
        self.r = r

    def _chk(self, fn: str, jid: str):
        exc = self.r.fail_on_call.pop((fn, jid), None)
        if exc is not None:
            raise exc

    def getPhase(self, jid: str) -> int:
        self.r.calls.append(("getPhase", jid))
        self._chk("getPhase", jid)
        return self.r.phases[jid]

    def setPhase(self, jid: str, ph: int) -> None:
        self.r.calls.append(("setPhase", jid, ph))
        self._chk("setPhase", jid)
        self.r.phases[jid] = ph
        self.r.timers[jid] = 0
        self.r.overrides[jid] = None

    def setPhaseDuration(self, jid: str, dur: float) -> None:
        self.r.calls.append(("setPhaseDuration", jid, dur))
        self._chk("setPhaseDuration", jid)
        self.r.overrides[jid] = float(dur) + self.r.timers[jid]

    def setProgram(self, jid: str, prog: str) -> None:
        self.r.calls.append(("setProgram", jid, prog))
        self.r.programs[jid] = prog


class _LA:
    def __init__(self, r: MockPilotTraCI):
        self.r = r

    def getLastStepVehicleNumber(self, d: str) -> int:
        return self.r.det_num.get(d, 0)

    def getJamLengthMeters(self, d: str) -> float:
        return self.r.det_jam.get(d, 0.0)

    def getLastStepOccupancy(self, d: str) -> float:
        return self.r.det_occ.get(d, 0.0)


class TestJ5J10Pilot(unittest.TestCase):
    def test_01_static_conflict_matrices_j3_j14_preserved_and_stop_isolation(self):
        rt = ET.parse(E4J_NET).getroot()
        for jid in ("J5", "J10"):
            tl = rt.find(f"tlLogic[@id='{jid}']")
            junc = rt.find(f"junction[@id='{jid}']")
            reqs = [r.attrib["foes"] for r in sorted(junc.findall("request"), key=lambda x: int(x.get("index")))]
            for p in tl.findall("phase"):
                st = p.get("state")
                act = [i for i, ch in enumerate(st) if ch in ("G", "g", "y")]
                for i in act:
                    for j in act:
                        if i != j:
                            self.assertEqual(reqs[i][-1 - j], "0", f"Conflict in {jid} {st}")

        # J3 unchanged: 95s / offset 50
        tl_j3 = rt.find("tlLogic[@id='J3']")
        self.assertEqual(tl_j3.get("offset"), "50")
        self.assertEqual(sum(int(float(p.get("duration"))) for p in tl_j3.findall("phase")), 95)

        # J14 unchanged: 50s / 6 links
        tl_j14 = rt.find("tlLogic[@id='J14']")
        self.assertEqual(sum(int(float(p.get("duration"))) for p in tl_j14.findall("phase")), 50)
        self.assertEqual(len([c for c in rt.findall("connection") if c.get("tl") == "J14"]), 6)

        # All J5/J10 approach detectors strictly downstream of any busStop on the same lane
        stops_by_lane = {}
        for bs in ET.parse(BUS_STOPS).getroot().findall("busStop"):
            stops_by_lane.setdefault(bs.get("lane"), []).append((bs.get("id"), float(bs.get("endPos"))))
        det_root = ET.parse(DET_TPL).getroot()
        dets = det_root.findall("laneAreaDetector")
        self.assertEqual(len(dets), 24)
        for d in dets:
            if "_app_" in d.get("id"):
                ln = d.get("lane")
                pos = float(d.get("pos"))
                for bsid, endp in stops_by_lane.get(ln, []):
                    self.assertGreater(pos, endp, f"{d.get('id')} overlaps {bsid} on {ln}")

    def test_02_min_green_gapout_and_immutable_yellow_allred(self):
        mock = MockPilotTraCI()
        # Keep J5 ph0 empty to trigger exact gap-out at G_min=10, while ph3 has waiting car
        mock.det_num["det_J5_app_R07_0"] = 2
        mock.det_jam["det_J5_app_R07_0"] = 12.0
        pilot = J5J10AdaptivePilot(mock)
        seen_ph = []
        for t in range(1, 20):
            if t > 1:
                mock.step_clock()
            pilot.step(float(t))
            seen_ph.append((t, mock.phases["J5"]))
        # t=1..9 stays in ph 0 (G_min=10), t=10 triggers yellow (ph 1) after 10s!
        self.assertEqual([ph for t, ph in seen_ph if 1 <= t <= 9], [0] * 9)
        self.assertEqual([ph for t, ph in seen_ph if 10 <= t <= 13], [1] * 4)  # 4s yellow
        self.assertEqual(seen_ph[13][1], 2)  # t=14: all-red sec 1 held (after)
        self.assertEqual(seen_ph[14][1], 3)  # t=15: 2s all-red complete -> switches to ph 3

    def test_03_max_green_cap_and_no_j3_j14_calls(self):
        mock = MockPilotTraCI()
        mock.det_num["det_J5_app_R01_0"] = 5
        mock.det_num["det_J5_app_R07_0"] = 1
        pilot = J5J10AdaptivePilot(mock)
        for t in range(1, 42):
            if t > 1:
                mock.step_clock()
            pilot.step(float(t))
        # Must cap ph0 at exact G_max=40 -> triggers yellow at t=40
        self.assertEqual(mock.phases["J5"], 1)
        touched_jids = {c[1] for c in mock.calls}
        self.assertEqual(touched_jids, {"J5", "J10"})

    def test_04_starvation_max_wait_75s_preemption(self):
        mock = MockPilotTraCI()
        mock.det_num["det_J10_app_R02_0"] = 3
        mock.det_num["det_J10_app_R12_0"] = 1
        pilot = J5J10AdaptivePilot(mock)
        for t in range(1, 100):
            if t > 1:
                mock.step_clock()
            pilot.step(float(t))
            # After ph 9 waits 75s it enters q_overdue and MUST be served within 1 transition
            if mock.phases["J10"] == 9:
                served_at = t
                break
        else:
            self.fail("Minor phase 9 was never served despite MaxWait=75s")
        self.assertLessEqual(served_at, 95)

    def test_05_spillback_cutoff(self):
        mock = MockPilotTraCI()
        mock.det_num["det_J5_app_R01_0"] = 5
        pilot = J5J10AdaptivePilot(mock)
        for t in range(1, 16):
            if t > 1:
                mock.step_clock()
            if t == 11:
                mock.det_occ["det_J5_exit_R03_0"] = 85.0  # >80% spillback!
            pilot.step(float(t))
        self.assertEqual(pilot.j5.events[-1]["reason"], "SPILLBACK")
        self.assertEqual(mock.phases["J5"], 2)  # yellow -> allred cleanly

    def test_06_recoverable_fault_reverts_to_static_and_fatal_propagates(self):
        mock = MockPilotTraCI()
        pilot = J5J10AdaptivePilot(mock)
        mock.fail_on_call[("getPhase", "J5")] = MockTraCIException("transient")
        res = pilot.step(1.0)
        self.assertEqual(res["J5"], "FIXED_FALLBACK")
        self.assertEqual(mock.programs["J5"], "0")
        self.assertFalse(pilot.j10.fixed_fallback)

        mock.fail_on_call[("getPhase", "J10")] = MockFatalTraCIError("socket dead")
        with self.assertRaises(MockFatalTraCIError):
            pilot.step(2.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
