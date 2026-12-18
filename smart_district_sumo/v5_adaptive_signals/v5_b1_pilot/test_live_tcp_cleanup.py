"""Controlled live SUMO TCP disconnection & subprocess cleanup verification (R1)."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

PILOT_DIR = Path(__file__).resolve().parent
V5_ROOT = PILOT_DIR.parent
HARDENING_DIR = V5_ROOT / "v5_b0_hardening"
OUT_DIR = PILOT_DIR / "outputs"
DISP_DIR = PILOT_DIR / "disposable_tcp_test"

for p in (str(PILOT_DIR), str(HARDENING_DIR), r"C:\Program Files\SUMO\tools"):
    if p not in sys.path:
        sys.path.insert(0, p)

import traci  # noqa: E402
from j14_clearance_supervisor_hardened import J14ClearanceSupervisor  # noqa: E402
from sumo_traci_runner import _make_sumo_env, run_supervised_sumo  # noqa: E402

NETCONVERT_BIN = Path(r"C:\Program Files\SUMO\bin\netconvert.exe")
SUMO_BIN = Path(r"C:\Program Files\SUMO\bin\sumo.exe")


def build_disposable_network() -> tuple[Path, Path, Path]:
    """Build a minimal 4-node 3-arm junction named J14 strictly for disposable TCP tests."""
    DISP_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    nod = DISP_DIR / "disp.nod.xml"
    nod.write_text(
        "<nodes>\n"
        '    <node id="N1" x="0.0" y="0.0" type="priority"/>\n'
        '    <node id="J14" x="200.0" y="0.0" type="traffic_light" tl="J14" tlType="static"/>\n'
        '    <node id="N2" x="400.0" y="0.0" type="priority"/>\n'
        '    <node id="N3" x="200.0" y="200.0" type="priority"/>\n'
        "</nodes>\n",
        encoding="utf-8",
    )
    edg = DISP_DIR / "disp.edg.xml"
    edg.write_text(
        "<edges>\n"
        '    <edge id="R18_J12_J14" from="N2" to="J14" numLanes="1" speed="11.11"/>\n'
        '    <edge id="R19_J14_J13" from="J14" to="N1" numLanes="1" speed="11.11"/>\n'
        '    <edge id="R19_J13_J14" from="N1" to="J14" numLanes="1" speed="11.11"/>\n'
        '    <edge id="R18_J14_J12" from="J14" to="N2" numLanes="1" speed="11.11"/>\n'
        '    <edge id="R12_J10_J14" from="N3" to="J14" numLanes="1" speed="11.11"/>\n'
        '    <edge id="R12_J14_J10" from="J14" to="N3" numLanes="1" speed="11.11"/>\n'
        "</edges>\n",
        encoding="utf-8",
    )
    con = DISP_DIR / "disp.con.xml"
    con.write_text(
        "<connections>\n"
        '    <connection from="R18_J12_J14" to="R12_J14_J10" fromLane="0" toLane="0"/>\n'
        '    <connection from="R18_J12_J14" to="R19_J14_J13" fromLane="0" toLane="0"/>\n'
        '    <connection from="R19_J13_J14" to="R18_J14_J12" fromLane="0" toLane="0"/>\n'
        '    <connection from="R19_J13_J14" to="R12_J14_J10" fromLane="0" toLane="0"/>\n'
        '    <connection from="R12_J10_J14" to="R19_J14_J13" fromLane="0" toLane="0"/>\n'
        '    <connection from="R12_J10_J14" to="R18_J14_J12" fromLane="0" toLane="0"/>\n'
        "</connections>\n",
        encoding="utf-8",
    )
    tll = DISP_DIR / "disp.tll.xml"
    tll.write_text(
        "<tlLogics>\n"
        '    <tlLogic id="J14" type="static" programID="0" offset="0">\n'
        '        <phase duration="14" state="rrGGrr"/>\n'
        '        <phase duration="4"  state="rryyrr"/>\n'
        '        <phase duration="3"  state="rrrrrr"/>\n'
        '        <phase duration="10" state="GGrrrr"/>\n'
        '        <phase duration="3"  state="yyrrrr"/>\n'
        '        <phase duration="2"  state="rrrrrr"/>\n'
        '        <phase duration="9"  state="rrrrGG"/>\n'
        '        <phase duration="3"  state="rrrryy"/>\n'
        '        <phase duration="2"  state="rrrrrr"/>\n'
        "    </tlLogic>\n"
        "</tlLogics>\n",
        encoding="utf-8",
    )
    net = DISP_DIR / "disp.net.xml"
    nc = subprocess.run(
        [
            str(NETCONVERT_BIN),
            "-n", str(nod), "-e", str(edg), "-x", str(con), "-i", str(tll),
            "-o", str(net), "--no-turnarounds", "true",
        ],
        env=_make_sumo_env(),
        capture_output=True,
        text=True,
    )
    assert nc.returncode == 0, f"Disposable netconvert failed:\n{nc.stderr}"

    rou = DISP_DIR / "disp.rou.xml"
    rou.write_text(
        "<routes>\n"
        '    <vType id="smart_bus" vClass="bus" length="12.0" accel="1.2" decel="3.5" maxSpeed="11.11"/>\n'
        '    <vehicle id="bus_disp" type="smart_bus" depart="0">\n'
        '        <route edges="R19_J13_J14 R12_J14_J10"/>\n'
        "    </vehicle>\n"
        "</routes>\n",
        encoding="utf-8",
    )
    add = DISP_DIR / "disp_det.add.xml"
    add.write_text(
        "<additional>\n"
        f'    <laneAreaDetector id="det_J14_app_R19" lane="R19_J13_J14_0" pos="120.0" endPos="185.0" vTypes="smart_bus" period="1.0" file="{DISP_DIR / "det.xml"}"/>\n'
        f'    <laneAreaDetector id="det_J14_exit_R12" lane="R12_J14_J10_0" pos="0.0" endPos="3.0" vTypes="smart_bus" period="1.0" file="{DISP_DIR / "det.xml"}"/>\n'
        "</additional>\n",
        encoding="utf-8",
    )
    return net, rou, add


class TestLiveTCPCleanup(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.net, cls.rou, cls.add = build_disposable_network()
        cls.records: list[dict] = []

    @classmethod
    def tearDownClass(cls) -> None:
        (OUT_DIR / "live_tcp_cleanup_results.json").write_text(
            json.dumps({"results": cls.records}, indent=2),
            encoding="utf-8",
        )

    def _base_cmd(self, end_s: int = 30) -> list[str]:
        return [
            str(SUMO_BIN),
            "--net-file", str(self.net),
            "--route-files", str(self.rou),
            "--additional-files", str(self.add),
            "--begin", "0", "--end", str(end_s), "--step-length", "1.0",
            "--no-step-log", "true",
        ]

    def test_01_normal_clean_run_and_termination_verified(self):
        sup_holder: dict = {}

        def on_step(t, conn, proc):
            if "sup" not in sup_holder:
                sup_holder["sup"] = J14ClearanceSupervisor(conn_proxy(conn))
                sup_holder["alive_mid"] = (proc.poll() is None)
            sup_holder["sup"].step(t)

        res = run_supervised_sumo(self._base_cmd(25), 25.0, on_step)
        self.assertTrue(sup_holder["alive_mid"])
        self.assertTrue(res.cleanup.terminated_verified)
        self.assertEqual(res.cleanup.returncode, 0)
        self.assertFalse(res.cleanup.used_kill)
        self.records.append({
            "case": "normal_clean_run",
            "sim_time_reached": res.sim_time_reached,
            "pid": res.cleanup.pid,
            "returncode": res.cleanup.returncode,
            "terminated_verified": res.cleanup.terminated_verified,
            "used_terminate": res.cleanup.used_terminate,
            "used_kill": res.cleanup.used_kill,
            "cleanup_elapsed_s": res.cleanup.cleanup_elapsed_s,
            "close_error": res.cleanup.close_error,
        })

    def test_02_forced_live_socket_disconnect_cleanup(self):
        sup_holder: dict = {}

        def on_step(t, conn, proc):
            if "sup" not in sup_holder:
                sup_holder["sup"] = J14ClearanceSupervisor(conn_proxy(conn))
            sup = sup_holder["sup"]
            if int(t) == 10:
                sup_holder["alive_before_cut"] = (proc.poll() is None)
                conn._socket.close()  # Force real OS TCP client socket disconnect!
            sup.step(t)

        with self.assertRaises(Exception) as ctx:
            run_supervised_sumo(self._base_cmd(60), 60.0, on_step)

        exc = ctx.exception
        cleanup = getattr(exc, "cleanup_result", None)
        self.assertIsNotNone(cleanup)
        self.assertTrue(sup_holder["alive_before_cut"])
        self.assertTrue(sup_holder["sup"].connection_lost)
        self.assertTrue(cleanup.terminated_verified)
        self.assertIsNotNone(cleanup.returncode)
        self.assertTrue(cleanup.used_terminate or cleanup.used_kill)
        self.records.append({
            "case": "forced_live_socket_disconnect",
            "exception_class": type(exc).__name__,
            "exception_msg": str(exc),
            "supervisor_connection_lost": sup_holder["sup"].connection_lost,
            "supervisor_losses": sup_holder["sup"].stats["traci_connection_losses"],
            "pid": cleanup.pid,
            "returncode": cleanup.returncode,
            "terminated_verified": cleanup.terminated_verified,
            "used_terminate": cleanup.used_terminate,
            "used_kill": cleanup.used_kill,
            "close_error": cleanup.close_error,
            "cleanup_elapsed_s": cleanup.cleanup_elapsed_s,
        })

    def test_03_killed_sumo_process_live_disconnect(self):
        sup_holder: dict = {}

        def on_step(t, conn, proc):
            if "sup" not in sup_holder:
                sup_holder["sup"] = J14ClearanceSupervisor(conn_proxy(conn))
            sup = sup_holder["sup"]
            if int(t) == 10:
                sup_holder["alive_before_kill"] = (proc.poll() is None)
                proc.kill()
                proc.wait(timeout=2.0)
            sup.step(t)

        with self.assertRaises(Exception) as ctx:
            run_supervised_sumo(self._base_cmd(60), 60.0, on_step)

        exc = ctx.exception
        cleanup = getattr(exc, "cleanup_result", None)
        self.assertIsNotNone(cleanup)
        self.assertTrue(sup_holder["alive_before_kill"])
        self.assertTrue(sup_holder["sup"].connection_lost)
        self.assertTrue(cleanup.terminated_verified)
        self.assertIsNotNone(cleanup.returncode)
        self.records.append({
            "case": "killed_sumo_process_disconnect",
            "exception_class": type(exc).__name__,
            "exception_msg": str(exc),
            "supervisor_connection_lost": sup_holder["sup"].connection_lost,
            "supervisor_losses": sup_holder["sup"].stats["traci_connection_losses"],
            "pid": cleanup.pid,
            "returncode": cleanup.returncode,
            "terminated_verified": cleanup.terminated_verified,
            "used_terminate": cleanup.used_terminate,
            "used_kill": cleanup.used_kill,
            "close_error": cleanup.close_error,
            "cleanup_elapsed_s": cleanup.cleanup_elapsed_s,
        })


def conn_proxy(conn):
    """Wrap traci.Connection cleanly alongside traci exception classes."""
    class _ConnProxy:
        TraCIException = traci.TraCIException
        FatalTraCIError = traci.FatalTraCIError
        trafficlight = conn.trafficlight
        lane = conn.lane
        vehicle = conn.vehicle
        lanearea = conn.lanearea
    return _ConnProxy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
