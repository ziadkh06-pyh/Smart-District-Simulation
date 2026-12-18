"""Launch the new PySide6 Smart District desktop shell (Phase 1 foundation).

Additive alongside the legacy Tkinter launcher (``run_platform.py``),
which remains the default. This phase starts no simulation.
"""

from platform_qt.shell import launch_qt_platform


if __name__ == "__main__":
    raise SystemExit(launch_qt_platform())
