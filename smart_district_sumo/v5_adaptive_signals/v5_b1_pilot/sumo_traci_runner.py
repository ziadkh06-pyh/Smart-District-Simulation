"""Explicit-lifecycle SUMO/TraCI subprocess runner (R1 remediation)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

SUMO_TOOLS = Path(r"C:\Program Files\SUMO\tools")
if str(SUMO_TOOLS) not in sys.path:
    sys.path.insert(0, str(SUMO_TOOLS))

import traci  # noqa: E402


@dataclass
class CleanupResult:
    """Verified subprocess teardown outcome for one SUMO run."""

    pid: int
    returncode: int | None
    terminated_verified: bool
    used_terminate: bool
    used_kill: bool
    close_attempted: bool
    close_error: str | None
    cleanup_elapsed_s: float
    cleanup_error: str | None


@dataclass
class SupervisedRunResult:
    """Normal completion outcome returned when no run exception occurs."""

    sim_time_reached: float
    steps_executed: int
    run_elapsed_s: float
    cleanup: CleanupResult


def find_free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_sumo_env() -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("SUMO_HOME", r"C:\Program Files\SUMO")
    sumo_bin = r"C:\Program Files\SUMO\bin"
    if sumo_bin not in env.get("PATH", ""):
        env["PATH"] = sumo_bin + os.pathsep + env.get("PATH", "")
    return env


def cleanup_sumo_process(
    proc: subprocess.Popen[bytes] | subprocess.Popen[str],
    traci_label: str | None,
    normal_wait_s: float = 2.0,
    terminate_timeout_s: float = 3.0,
    kill_timeout_s: float = 3.0,
) -> CleanupResult:
    """Close TraCI safely and guarantee subprocess termination verification."""
    t0 = time.perf_counter()
    close_attempted = False
    close_error: str | None = None
    used_terminate = False
    used_kill = False
    cleanup_error: str | None = None

    # Only call traci.close() when an active connection label exists
    try:
        close_attempted = True
        conn = traci.getConnection(traci_label) if traci_label else traci.getConnection()
        conn.close(wait=False)
    except Exception as exc:
        close_error = f"{type(exc).__name__}: {exc}"

    # Allow brief graceful exit only if process is already winding down cleanly
    if proc.poll() is None and close_error is None:
        try:
            proc.wait(timeout=normal_wait_s)
        except subprocess.TimeoutExpired:
            pass

    if proc.poll() is None:
        used_terminate = True
        try:
            proc.terminate()
            proc.wait(timeout=terminate_timeout_s)
        except subprocess.TimeoutExpired:
            pass
        except OSError as exc:
            cleanup_error = f"terminate_failed: {type(exc).__name__}: {exc}"

    if proc.poll() is None:
        used_kill = True
        try:
            proc.kill()
            proc.wait(timeout=kill_timeout_s)
        except subprocess.TimeoutExpired as exc:
            cleanup_error = f"kill_wait_timeout: {exc}"
        except OSError as exc:
            cleanup_error = f"kill_failed: {type(exc).__name__}: {exc}"

    rc = proc.poll()
    terminated_verified = rc is not None
    if not terminated_verified and cleanup_error is None:
        cleanup_error = "process still running after kill()"

    elapsed = round(time.perf_counter() - t0, 4)
    return CleanupResult(
        pid=proc.pid,
        returncode=rc,
        terminated_verified=terminated_verified,
        used_terminate=used_terminate,
        used_kill=used_kill,
        close_attempted=close_attempted,
        close_error=close_error,
        cleanup_elapsed_s=elapsed,
        cleanup_error=cleanup_error,
    )


def run_supervised_sumo(
    sumo_cmd: list[str],
    end_time: float,
    on_step: Callable[[float, Any, subprocess.Popen[str]], None],
    port: int | None = None,
    label: str | None = None,
    num_retries: int = 20,
    stdout_path: Path | None = None,
    stderr_path: Path | None = None,
) -> SupervisedRunResult:
    """Launch SUMO as a tracked Popen subprocess, run TraCI loop, and guarantee cleanup."""
    use_port = port if port is not None else find_free_tcp_port()
    conn_label = label or f"sumo_{use_port}"
    full_cmd = list(sumo_cmd) + ["--remote-port", str(use_port)]

    # Never leave SUMO attached to an unread PIPE: a full OS pipe can block
    # the child process and freeze simulation time. Production passes log
    # paths; other callers safely discard output unless they opt into capture.
    out_fh = stdout_path.open("w", encoding="utf-8") if stdout_path else subprocess.DEVNULL
    err_fh = stderr_path.open("w", encoding="utf-8") if stderr_path else subprocess.DEVNULL

    t0 = time.perf_counter()
    proc: subprocess.Popen[str] | None = None
    sim_t = 0.0
    steps = 0
    orig_exc: BaseException | None = None
    cleanup: CleanupResult | None = None

    try:
        proc = subprocess.Popen(
            full_cmd,
            env=_make_sumo_env(),
            stdout=out_fh,
            stderr=err_fh,
            text=True,
        )
        traci.init(port=use_port, numRetries=num_retries, label=conn_label)
        conn = traci.getConnection(conn_label)
        while conn.simulation.getTime() < end_time:
            conn.simulationStep()
            sim_t = float(conn.simulation.getTime())
            steps += 1
            on_step(sim_t, conn, proc)
    except BaseException as exc:
        orig_exc = exc
    finally:
        if proc is not None:
            cleanup = cleanup_sumo_process(proc, conn_label)
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    try:
                        pipe.close()
                    except OSError:
                        pass
        for fh in (out_fh, err_fh):
            if hasattr(fh, "close"):
                try:
                    fh.close()
                except OSError:
                    pass

    assert cleanup is not None
    if orig_exc is not None:
        # Preserve original exception while attaching verified cleanup metadata
        setattr(orig_exc, "cleanup_result", cleanup)
        raise orig_exc

    if not cleanup.terminated_verified:
        raise RuntimeError(f"SUMO pid={cleanup.pid} failed cleanup verification: {cleanup.cleanup_error}")

    return SupervisedRunResult(
        sim_time_reached=sim_t,
        steps_executed=steps,
        run_elapsed_s=round(time.perf_counter() - t0, 4),
        cleanup=cleanup,
    )
