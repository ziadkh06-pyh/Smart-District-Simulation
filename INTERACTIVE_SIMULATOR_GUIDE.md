# Interactive Road Simulator

## Start

From the project folder, run:

```powershell
python run_interactive.py
```

The window needs Python's built-in Tk interface and the project dependencies in `requirements.txt`.

## Recommended Workflow (BEFORE vs AFTER Decision Support)

1. **Run a Baseline**: Choose your starting settings and click **Run Simulation** (`تشغيل المحاكاة`). The first successful run is automatically pinned as the session **Baseline**.
2. **Modify settings**: Adjust one parameter (e.g., bus fleet, traffic volume, dedicated bus lane, or signal green ratio). Keep **Passenger Demand** and **Random Seed** unchanged for a controlled comparison.
3. **Run an Experiment**: Click **Run Simulation** again. The pinned Baseline is preserved and never silently overwritten.
4. **Compare BEFORE vs AFTER**: Open the **BEFORE vs AFTER** tab to inspect changed vs. unchanged settings, comparison fairness warnings, and the side-by-side KPI table (buses, departures, arrived/completed/waiting passengers, waiting time, journey time, per-segment bus delay, and load factor).
5. **Read the Impact Explanation**: Open the **Impact Explanation** (`تفسير الأثر`) tab for a deterministic summary derived strictly from the actual parameter differences and calculated KPI deltas.
6. **Pin or Reset Baseline**: Use **Pin Current as Baseline** (`تثبيت الحالي كأساس`) to promote the latest run, or **Reset Baseline** (`إعادة ضبط الأساس`) with confirmation to clear it.

## Controls & Modeling Disclosures

- **Corridor & Traffic (`أ. الممر والمرور`)**:
  - **Road layout**: Five schematic geometries (`straight`, `urban signal corridor`, `T junction`, `grid`, `oval`) that set synthetic effective segment capacities (`1000`, `650`, `500`, `400`, `850` vehicles/hour/direction). They do not simulate intersection turning, route choice, or geographic networks.
  - **Traffic volume**: Primary BPR input in `vehicles/hour/direction`.
  - **Dedicated Bus Lane**: Adds `+200` vehicles/hour/direction to effective segment capacity and visually separates buses from decorative cars in playback. It does **not** implement Traffic Signal Priority (TSP).
  - **Visual-only cars**: Controls illustrative cars in the animation. Displayed cars are **not** individual simulated agents and do not contribute to reported KPIs.
- **Fleet & Signals (`ب. الأسطول والإشارات`)**:
  - **Number of buses & speed**: Changes `fleet_size`, `operating_speed_kmh`, and the derived staggered `departure_schedule_min` (`[(i // 2) * 10]`), which is displayed below the slider.
  - **Signal count & green ratio**: Adds bidirectional signal controls (`1.5 min` cycle, `8%` amber) with real phase waits when `route_data.signal_control == "phase"`.
- **Demand & Experiment (`ج. الطلب والتجربة`)**:
  - **Passenger arrival rate & Random seed**: Controls terminal Poisson arrivals (`ST01` outbound, `ST20` inbound) and run seed. Changing either triggers a comparison fairness warning.
- **Playback & Timeline**: Controls animation playback speed (`0.5x`–`4x`) and timeline scrubbing (`0–180 min`) without altering simulation outputs.

Each run exports canonical JSON and CSV results to `outputs/interactive_runs/run_NNN/`. Note that `avg_bus_delay_min` reports average delay **per segment traversal**, not total end-to-end trip delay.
