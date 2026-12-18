# Smart District — Urban Traffic and Public Transport Simulation

Smart District is a desktop urban traffic and public-transport simulation
platform. It combines a PySide6 desktop application and live city viewer with
SUMO/TraCI-based traffic and bus simulation, a SimPy-based simulation engine
and supporting transport models, scenario definitions, analytics, result
views, and automated tests.

> **Project status:** This is an evolving academic/software project. Some
> modules represent earlier project stages and are retained for compatibility
> and reference. Not every historical experiment or visualization is the
> default application workflow.

## Main application

From the repository root:

```powershell
python run_platform_qt.py
```

`run_platform.py` is the legacy Tkinter entry point, retained for reference.
Other demonstration entry points are documented in
`INTERACTIVE_SIMULATOR_GUIDE.md` and `VISUALIZATION_V2_GUIDE.md`.

## Scenarios

The current scenario interface exposes three entries:

- **F3 — Normal Day** (baseline): the accepted full-day traffic, passenger
  demand, and bus service.
- **High Passenger Demand**: increases passenger arrivals while keeping
  private-car demand and the F3 routes at baseline.
- **High Car Demand**: increases private-car arrivals while keeping passenger
  demand and the F3 routes at baseline.

The two configurable demand scenarios are built on the same F3 baseline
assets (network, stops, car routes, and bus routes). Route files named
S1–S4 in the repository are legacy/internal inputs from earlier experiments;
they are **not** current user-facing scenarios.

## Requirements

- **Python 3.14** is the audited environment for this snapshot. Compatibility
  with other Python versions (e.g. 3.12) has not been verified.
- **PySide6** is required (see `requirements.txt`).
- **SUMO 1.29.0** (Eclipse SUMO) with its Python tools, including TraCI, is
  required for the live SUMO simulation. SUMO is installed separately from
  the Python packages.

Install the Python dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### SUMO setup (known limitation)

The live worker currently references the SUMO executable by a hard-coded
Windows path in `smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_live_worker.py`:

```text
C:\Program Files\SUMO\bin\sumo.exe
```

If SUMO is installed elsewhere, that path (and the related TraCI/tools
configuration) must be updated in the worker code before launching the live
simulation. Arbitrary SUMO installation locations are not automatically
discovered.

The SUMO network, route, additional, and configuration files required by the
supported scenarios are retained in `smart_district_sumo/`. Generated run
outputs are excluded from this repository (see `.gitignore`) and are recreated
by simulation runs.

## Tests

Run the automated test suite from the repository root:

```powershell
python -m pytest
```

Some tests require PySide6 (a headless run may need
`QT_QPA_PLATFORM=offscreen`) and the in-repository SUMO network assets.
Review test output rather than assuming every test is environment-independent.

## Repository layout

| Path | Purpose |
|---|---|
| `platform_qt/` | PySide6 application and Qt pages |
| `platform_shell/` | Legacy Tkinter application shell |
| `simulation/`, `models/`, `analysis/` | Simulation logic and analysis |
| `smart_district_sumo/` | SUMO networks, routes, signal logic, and live-viewer integration |
| `scenarios/`, `data/` | Scenario and input data |
| `visualization/`, `analytics_viz/` | Visualization modules |
| `tests/`, `integration/` | Automated and integration tests |
| `docs/`, `artifacts/` | Project documentation and selected visual references |
| `outputs/assumption_demo/` | Small illustrative output sample |

Runtime databases, logs, Python caches, virtual environments, and generated
SUMO run folders are local/generated files and are not committed
(see `.gitignore`).

## Validation status of this snapshot

This preparation copy has been validated in place: automated tests completed with 551 passed, 28 subtests passed, 0 failed, and 0 skipped; GUI startup was verified; and a minimal SUMO/TraCI smoke run completed successfully.

## Licensing and third-party dependencies

This project is released under the MIT License (see `LICENSE`).

Smart District depends on third-party software that it does **not** own:

- **Qt / PySide6** (The Qt Company) — desktop GUI framework.
- **Eclipse SUMO** — traffic simulation suite, including the TraCI Python
  interface used by the live simulation.

Refer to those projects' own licenses and documentation for their terms.
SUMO must be installed separately; it is not vendored in this repository.

## Notes

- Do not commit API keys, passwords, `.env` files, personal run databases, or
  generated simulation output.
- Keep the SUMO network and route inputs required to reproduce the supported
  scenarios (F3 baseline and the two demand scenarios above).
