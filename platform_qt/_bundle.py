"""Load shared backend modules by file path without executing the
``platform_shell`` package ``__init__`` (which imports Tkinter).

The Qt shell must stay free of tkinter imports; the shared modules
(registry, terminology, transit loader) are themselves Tk-free, so they
are loaded directly from their source files.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
import types
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_PACKAGE_DIR = _REPO_ROOT / "platform_shell"
_VIEWER_DIR = (
    _REPO_ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
)


def _ensure_sys_path_dirs(*dirs: Path) -> None:
    """Insert only the given dirs (narrowly scoped, documented).

    Viewer modules import each other as top-level names (the existing
    Tk viewer does the same at its module top), and
    ``visualization.urban_model`` imports the root ``models`` package.
    Only the viewer directory and the project root are added here;
    ``sumo_live_worker's`` own top-level path inserts (supervisor dirs
    + SUMO tools, required for its ``traci``/supervisor imports) are
    part of that original module's import behavior and are not
    duplicated or altered by this loader.
    """
    for d in reversed(dirs):
        s = str(d)
        if s not in sys.path:
            sys.path.insert(0, s)


def load_viewer_module(name: str):
    """Import a top-level viewer module (e.g. ``sumo_network_parser``).

    Uses the standard import system so module identity is the single
    ``sys.modules[name]`` entry shared with any other importer. Import
    only — this never constructs a controller, creates threads, opens
    a GUI, or connects TraCI (``sumo_live_worker`` imports the ``traci``
    library module only; connections happen inside the worker thread
    at run time). Genuine import errors propagate unmasked.
    """
    _ensure_sys_path_dirs(_VIEWER_DIR, _REPO_ROOT)
    return importlib.import_module(name)


def load_viewport_module():
    """Import ``visualization.urban_model`` (pure camera/geometry)."""
    _ensure_sys_path_dirs(_REPO_ROOT)
    return importlib.import_module("visualization.urban_model")


def ensure_platform_shell_package() -> types.ModuleType:
    """Register a bare ``platform_shell`` package stub (documented).

    Why: importing any ``platform_shell.<submodule>`` normally executes
    ``platform_shell/__init__.py``, which imports ``design_system`` and
    therefore loads ``tkinter`` into ``sys.modules`` — breaking the Qt
    package's Tk-free guarantee even though the submodule itself is
    Tk-free. Registering a package module whose ``__path__`` points at
    the real directory lets Python resolve submodules (including their
    relative imports) by the normal finder *without* executing
    ``__init__``. The stub has no behaviour of its own, imports are
    never masked (real errors propagate), module identity is the
    standard ``sys.modules['platform_shell.<name>']`` entry (no
    duplicates), and if the real package is already imported this is a
    no-op returning it unchanged. Deterministic: same stub every call.
    """
    existing = sys.modules.get("platform_shell")
    if existing is not None:
        return existing
    stub = types.ModuleType("platform_shell")
    stub.__path__ = [str(_PACKAGE_DIR)]  # type: ignore[attr-defined]
    stub.__package__ = "platform_shell"
    sys.modules["platform_shell"] = stub
    return stub


def load_platform_module(name: str):
    """Import ``platform_shell.<name>`` via the stub package (Tk-free)."""
    ensure_platform_shell_package()
    return importlib.import_module(f"platform_shell.{name}")


def load_source_module(name: str, relative_path: str):
    path = _REPO_ROOT / relative_path
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise ImportError(f"cannot load {name} from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses resolve cls.__module__ via sys.modules
    spec.loader.exec_module(module)
    return module
