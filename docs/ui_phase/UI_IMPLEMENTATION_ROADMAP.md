# UI Implementation Roadmap

**Document Version:** 1.0  
**Preparation Date:** 2026-12-07

---

## 1. Execution Phases & Milestones

| Phase | Milestone | Lead Team(s) | Key Deliverables | Exit / Approval Gate |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 0** | Contract & Dependency Approval | Project Lead | Approve `streamlit` dependency addition & freeze `UI_INTEGRATION_CONTRACT.md` | Stakeholder sign-off |
| **Phase 1** | Design System & Data Viz Core (Parallel) | Team A + Team C + Team B (scaffold) | Team A: Design System + Core Screens (`UI-A-01..10`); Team C: Loaders, KPIs, Legacy Charts (`UI-C-01..08`); Team B: `ui_streamlit/` scaffold & `services.py` (`UI-B-01..02, 08..09`) | **Gate 1:** Figma Design Review + `analytics_viz` unit tests passing |
| **Phase 2** | Level 4 Viz, Edge States & Core Pages | Team A + Team B + Team C | Team A: States & Handoff (`UI-A-11..17`); Team C: Route & Level 4 Charts (`UI-C-09..14`); Team B: Navigation, Level Select, Settings, Controls, Live View (`UI-B-03..07, 10, 14`) | **Gate 2:** All 14 Team C visualizations passing validation; Team B core navigation working |
| **Phase 3** | Full Analytics, Comparison & Export Wiring | Team B + Team C | Team B: Analytics, Scenario Comparison, Reports/Exports, Downloads, Error/Empty/Loading States (`UI-B-11..13, 15..18`) | **Gate 3:** Zero stale state across L1–L4 switches; all 6 legacy + 6 Level 4 downloads verified |
| **Phase 4** | Integration Testing & UAT | All Teams | Team B: App & E2E tests (`UI-B-19..20`); Team A: Visual QA against Figma; Full regression (`135 + new tests`) | **Gate 4:** Release Approval |

---

## 2. Priority Order & Critical Path

- **P0 (Critical Path — Must Complete First):**
  - Team A: `UI-A-17` (Design System), `UI-A-02` (Navigation), `UI-A-03` (Level Selection), `UI-A-06` (Live Sim), `UI-A-10` (Level 4 UI).
  - Team C: `UI-C-01` (KPI Cards), `UI-C-02` (Scenario Comparison), `UI-C-10..13` (Level 4 Signal/Trip/Headway/Route).
  - Team B: `UI-B-01..02` (Setup/Structure), `UI-B-08..09` (Engine Integration & Session State), `UI-B-14` (Level 4 Isolation).
- **P1 (Core Feature Delivery):**
  - Team A: `UI-A-01, 04, 05, 07, 08, 09, 14, 16`.
  - Team B: `UI-B-03..07, 10..13, 15`.
  - Team C: `UI-C-03..09, 14`.
- **P2 (Polish, Resilience & Sign-off):**
  - Team A: `UI-A-11..13, 15`.
  - Team B: `UI-B-16..20`.

---

## 3. Pending Decisions Requiring Approval Before Phase 1
1. **New Python Dependencies:** Approve adding `streamlit` to `requirements.txt` (matplotlib is already installed, so Team C can deliver `matplotlib` figures with zero extra charting dependencies unless `plotly` is explicitly approved).
2. **Live Simulation Canvas in Streamlit:** Confirm whether Team B's `Live Simulation` page renders frame snapshots via `matplotlib` corridor/X-junction plots or launches/embeds an interactive canvas (existing Tkinter app cannot embed inside a browser tab).
3. **Batch 10-Seed Execution UX:** Running all 6 scenarios × 10 seeds (`60` SimPy runs) takes ~5–8 seconds; confirm whether `Scenario Comparison` defaults to single-seed (`142`) with an opt-in "Run Full 10-Seed Benchmark (142–151)" button.
