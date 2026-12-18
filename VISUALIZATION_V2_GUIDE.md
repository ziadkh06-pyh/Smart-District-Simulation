# Top-Down 2D Bus Simulation Visualization V2

## Launch

Run the default illustrative baseline (`S0`, seed `142`) with phase-controlled signals:

```powershell
python run_visualization_v2.py
```

Or replay any recorded `simulation_output.json` file:

```powershell
python run_visualization_v2.py --input outputs/interactive_runs/run_033/simulation_output.json
```

The original simulator (`python run_interactive.py`) remains preserved as a separate fallback.

## Top Control Toolbar (Laptop-Friendly)

Located directly below the title bar:
- **Layout**: switches between 5 schematic visual presets (`Straight`, `Urban Signal Corridor`, `T-Junction`, `Serpentine Grid`, `Oval Loop`).
- **Buses (2–12)**, **Signals (0–6)**, and **Traffic (0–1000 veh/h/dir)**: update the actual simulation configuration and route data.
- **Run Simulation**: executes `simulation.engine.run_simulation` with the updated settings and refreshes the visualization.
- **Restart**: resets playback to `0.00 min`.

## Signal & Motion Fidelity

- **Bidirectional Signals**: Directionless signal entries in `route_data["signals"]` are expanded to both `outbound` and `inbound` lanes with white stop bars and R/A/G heads.
- **Exact Traversal-Based Signal Waits**: `BusTrackInterpolator` uses the verified `segment_traversals` timing (`entry_time_min`, `travel_time_min`, `signal_delay_min`, `exit_time_min`) so buses stop directly at the signal midpoint during `[signal_arrival, signal_release)` and resume immediately when the signal turns green.
- **Clear Stopping Reasons**:
  - Waiting at a red signal displays a red halo and `Red Signal` badge.
  - Dwelling at a bus stop displays a `Stop STxx` badge aligned with the curb-side bus bay.
  - Terminal layover displays `Layover ST01` / `Layover ST20`.
- **Decorative Cars (Visual-Only)**: Clearly labeled in the legend; they are not simulated traffic agents and do not affect bus timing or KPIs.
