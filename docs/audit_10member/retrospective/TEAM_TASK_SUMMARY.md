# Team Task Summary — Retrospective Work Packages

> Retrospective allocation of the **completed** project's existing implementation into
> ten academic responsibility areas (not a historical log — see
> `RETROSPECTIVE_10_MEMBER_TASK_DISTRIBUTION.md` for the full per-member breakdown).

| Member | Assigned Area | Main Tasks | Main Technologies | Project Deliverables |
|---|---|---|---|---|
| 1 | Simulation Engines & Core Modeling | SimPy discrete-event engine; bus/passenger/stop entities; BPR + signal-delay travel times; TASK-1 runtime validation; deterministic L4 timetable & poses; 17-KPI computation | Python, SimPy, heap event scheduler, analytic timetable math | L1–L3 engine + L4 model; `SimulationOutput` contract; seeded deterministic runs |
| 2 | Urban Network & Road Infrastructure | Corridor/profile datasets; L4 stop/route geometry; SUMO net parsing; pinned network profiles (SHA-256); decorative environment generation | JSON configuration, SUMO `.net.xml`, XML parsing, spatial clearance index | 3 verified network profiles; 182-edge default network; clearance-checked streetscape (284 buildings, 1,482 trees) |
| 3 | Traffic Signals & Adaptive Control | Webster + phase signal modes; L4 120 s four-phase plan; J14/J2 clearance supervisors; J5/J10 adaptive controller; detector generation | TraCI phase overrides, lane-area detectors, deterministic phase functions | Real adaptive supervision at J14/J2/J5/J10; fixed-time elsewhere; L4 signal-wait analytics |
| 4 | Vehicles, Routing & Traffic Demand | Segment travel/BPR inputs; scenario batch runner; TraCI live loop; snapshot/counter extraction; verified SUMO shutdown | SUMO/TraCI, threading, frozen snapshot dataclasses | Live snapshot contract; cumulative counters with conservation identity; supervised cleanup |
| 5 | Bus Operations & Passenger Management | Poisson generation (batch + continuous); FIFO queues & boarding; passenger tracker & reconciliation; personinfo parsing; cutoff specification | Poisson processes, state-machine tracking, XML generation/parsing | Passenger lifecycle L1–L5; conservation-gated accounting; waiting/journey derivations |
| 6 | Visualization & Rendering | Corridor playback interpolation; decorative traffic; L5 cached static scene; dynamic item reuse; camera transforms & LOD; render-performance tuning | Tkinter Canvas, item recorders, affine preview transforms, state-based LOD | Interactive maps at 5 levels (~7,300-item static scene with reuse); smooth pan/zoom |
| 7 | User Interface & Application Development | Single-root shell & navigation; Home/Simulation Center pages; embedded SUMO viewer chrome; demand controls; Live Monitor; lifecycle & post-stop contracts | Tkinter/ttk, fake-root embedding, trace-bound variables | Unified desktop app (`run_platform.py`); exact-run Results navigation; close-suppression discipline |
| 8 | Dashboard, Statistics & Analytics | KPI catalogues; genuine-vs-artefact classification; Results view-model; hero-KPI cards, charts & findings; JSON/CSV exports; analytics libraries | Tk Canvas charts, derived-metric labelling, artefact recomputation | Run Results dashboard; honest Unavailable/zero semantics; verbatim JSON + card CSV exports |
| 9 | Data Management & System Integration | SQLite run store; finish observers per level; L5 finish merge; launchers & setup docs; integration coordination | SQLite (JSON-blob records), env-var store override, observer pattern | Persistent run history; orphan recovery; artefact discoverability via `run_directory` |
| 10 | Testing, Validation & Quality Assurance | Hermetic main suite; viewer/supervisor suites; baseline hash governance; live validation campaigns; evidence standards | pytest/unittest, fake TraCI, tmp-store isolation, SHA-256 manifests | 305-test main suite + 28-test viewer suite; P2.4.1 validation harness; recorded acceptance evidence |

**Balance note:** complexity concentrates in Members 1/5/6/8 (engine semantics, passenger
accounting, rendering, metric honesty); breadth and gates sit with Members 2/3/4/7/9/10.
Shared files have named split ownership (`pages.py`: 7 shell ↔ 8 Results content;
`run_results.py`: 8 view-model ↔ 9 export formats; worker loop: 3 supervisor logic ↔ 4 loop safety).
