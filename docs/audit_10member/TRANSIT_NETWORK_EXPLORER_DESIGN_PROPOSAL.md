# Transit Network Explorer — Product Design Proposal

> **Status:** proposal for Team Leader approval. Design only — no code, configuration,
> route, stop, network, or simulation change is made or authorised by this document.
> All route/station facts are the verified findings of the preceding read-only
> investigation (current tree, default profile unless stated).
> Reference mockup: `transit_explorer_mockup.png` (static, generated from the real
> stop coordinates of the default profile).

## 1. Purpose and scope

**Goal:** let a user understand the district's bus network *before* starting a
simulation — in the visual language of a metro map, but drawn on the actual district
geometry. The user should be able to answer, within a minute: *Which lines exist?
Where does each one go, in what order? Where can I change lines? How many buses run
each line, and when does each first leave the depot?*

**In scope:** a read-only explorer page fed by the existing routes file, stops file,
and network parser for the **active profile** (default / E3-E4-J baseline / R14 variant).

**Out of scope (explicit non-goals):** no timetable invention, no live positions
(the Live view owns the running simulation), no network editing, no new station names,
no demand/passenger data. The explorer never launches SUMO.

## 2. Verified data basis (nothing invented)

- **Three loop routes** in one shared routes file used for every profile:
  B1 bidirectional loop via J4/J11 roundabouts (20 edges), B2 one-way loop (12 edges),
  B3 one-way loop (8 edges). Each line has exactly **2 buses** with configured first
  departures: B1_1 @0s, B1_2 @450s · B2_1 @0s, B2_2 @480s · B3_1 @456s, B3_2 @936s.
  These are **initial departure offsets (configuration data), not a timetable** — loop
  times depend on traffic and are not published anywhere in static data.
- **23 stops BS01–BS23**, each defined in the stops file with a verbatim descriptive
  name (e.g. "Central Core EB (B1_OB, B2)"), a lane, and a 15 m stop length.
  Ordered sequences: B1 BS01→…→BS10; B2 BS11→BS12→BS03→BS13→BS14→BS15→BS16→BS10→BS17→BS18;
  B3 BS19→BS20→BS21→BS04→BS22→BS12→BS09→BS23 (each returning to its start).
- **Five interchanges:** BS03 (B1+B2), BS04 (B1+B3), BS09 (B1+B3), BS10 (B1+B2), BS12 (B2+B3) —
  single physical stops on one lane serving both lines in the same direction.
- **Per-profile geometry:** stop positions come from the parser for the active profile;
  R14 shares IDs/names/lanes but its coordinates differ, so nothing may be hardcoded
  from the default profile.

## 3. Screen layout specification (1326×663 reference)

The page follows the existing shell: left rail unchanged, content area split into a
**map zone (~62%)** and a **details panel (~38%)**, both on the dark graphite theme.

```
┌────────────┬───────────────────────────────────┬──────────────────────────┐
│ Rail       │  Transit Network Explorer         │  LINE DETAILS            │
│ (existing) │  subtitle: <profile label>        │  [B1] [B2] [B3]  chips   │
│            │ ┌───────────────────────────────┐ │  B1 — Bidirectional loop │
│            │ │  route polylines (3 colours)  │ │  2 buses · dep 0s/450s*  │
│            │ │  ● stops   ◉ interchanges     │ │  BS01 SW Gateway Term.   │
│            │ │  ⇄ shared: 5 stations         │ │  BS02 West Core NB       │
│            │ └───────────────────────────────┘ │  BS03 ⇄ B2 Central Core… │
│            │  [All lines] [B1] [B2] [B3]       │  … ordered list …        │
│            │  ○ Geographic  ○ Schematic*       │  ──────────────────────  │
│            │                                   │  STATION (BS03 selected) │
│            │                                   │  Central Core EB (B1_OB,B2)│
│            │                                   │  Road R01 · J5 → J6      │
│            │                                   │  Served by B1, B2        │
└────────────┴───────────────────────────────────┴──────────────────────────┘
* Schematic mode is a possible later phase (needs authored layout data — see §7).
```

Layout rules:
- Header inside the page: title "Transit Network Explorer", subtitle = active profile
  label, and a right-aligned note "Network preview — no simulation running".
- Map zone has its own small toolbar (line filter chips + fit button); no other chrome.
- Details panel is a fixed column (min 320px); line cards stack vertically; the station
  detail card docks to the panel bottom and never overlays the map.
- At narrower widths the panel collapses below the map (scroll column), preserving the
  same order: map first, then lines, then station.

## 4. Visual style (consistent with the existing Tkinter application)

- **Tokens only from the existing palette** (`design_system.py`): canvas `#151A20`,
  surface `#202A34`, elevated `#26323D`, border `#35414C`, ink `#F4F6F8`, secondary
  `#A4AFBA`. No new colours are introduced by this feature.
- **Route colours are the existing live liveries**, mapped by line:
  B1 gold `#f59e0b`, B2 cyan `#06b6d4`, B3 purple `#e879f9`
  (from `BUS_LINE_STYLES` in the renderer — the same colours already used for buses and
  the Results bus-line chart, so the explorer teaches the colour code the rest of the
  app already uses).
- **Stops:** filled dots in route colour on the map; **interchanges are ringed dots**
  (white ring, dark centre) so sharing reads at a glance. Direction is shown with small
  arrowheads on each loop at segment midpoints.
- **Type:** Segoe UI throughout (toolkit-consistent); tabular-feel numerals via the
  existing mono font for counts/offsets. Stop labels show the **ID** (BS03) at map scale,
  with the verbatim descriptive name in the details panel — never invented names.

## 5. Station naming — display rule and approval workflow

**Display rule for this feature (no data change):** primary label = existing ID
(`BS03`); secondary label = the verbatim stops-file name minus its line-code suffix
shown separately as served-by chips (e.g. "Central Core EB" · lines B1 B2). The raw
suffix codes (B1_OB/B1_IB) are an implementation detail and are **not** shown to users.

**Naming workflow (future, separately approved — not part of this feature):**
1. Proposal list: candidate passenger-friendly names per stop, mapped 1:1 to existing IDs.
2. Team Leader review for clarity/duplication (names must stay unique and ≤ ~24 chars).
3. Apply as an explicit name field in the stops data (new approved data change), regenerate
   profile hashes, re-verify E3/E4-J baseline protection with the owner of Member 2's area.
4. Explorer and Live view then read the approved name; IDs never change.
Until step 3 is approved, the explorer ships with ID-primary labelling as above.

## 6. Interaction flow

**Selecting a line** (chip in map toolbar or card in panel):
- That route draws at full opacity/width; the other two dim to 25% and their labels hide.
- Panel shows: line type (Loop / Bidirectional loop), bus count with IDs and configured
  departure offsets (labelled "Configured departures — not a timetable"), and the ordered
  stop list with interchange badges.
- Map auto-fits that route's bounds. Clicking the chip again (or "All lines") restores.

**Selecting a station** (dot on map or row in the stop list):
- The stop pulses/highlights; its card shows ID, verbatim name, road segment
  (`R01 · J5 → J6` style), serving lines as chips, and its position in each serving
  line's sequence ("Stop 3 of 10 on B1").
- If it is an interchange, both routes re-highlight so the transfer reads visually.
- "Show in Live view" button (only when a Level 5 session is mounted) focuses the live
  camera on that stop — the single sanctioned bridge to the live surface.

**Keyboard/accessibility:** line chips and stop list are focusable; `1/2/3` select lines,
`0` resets to all lines, arrows move within the stop list. All state is also reachable
without hover.

**Connection to the Live view (no duplication):** the Explorer owns *static network
comprehension* (pre-simulation, profile-driven); the Live view owns *running simulation*
(vehicles, signals, passengers). They share the parser/geometry cache and the bus-stop
click behaviour; the Explorer adds no simulation controls and the Live view gains no
schematic drawing. Opening the Explorer while a run is live is allowed — it reads the
same profile, it just doesn't show positions.

## 7. Implementation dependencies and risks

| # | Dependency / risk | Impact | Mitigation in design |
|---|---|---|---|
| D1 | Per-profile geometry (R14 differs) | Hardcoded coordinates would misplace R14 stops | Resolve everything through the existing parser for the active profile at page-open |
| D2 | Roundabout/connector edges (`J4_c_*`, `J11_c_*`, stub edges `*_J4t/J11t`) have no stops | Naive polyline through stop positions cuts corners at roundabouts | Draw route polylines along the real edge shapes from the routes file (not stop-to-stop chords) |
| D3 | No schematic layout data exists | A true metro diagram needs authored coordinates | Phase 1 ships geographic mode only; schematic is a later, separately-approved data task |
| D4 | Station names are technical labels with line codes | Showing raw suffixes looks like leaking internals | Strip suffix → chips (display rule §5); friendly names only via the approval workflow |
| D5 | Departure offsets could be misread as a timetable | User confusion / false claims | Mandatory caption "Configured departures — not a timetable" on every bus listing |
| D6 | Demand sequences vs vehicle routes are separate artifacts | Explorer must show *service* order (vehicles), not demand order | Derive order from routes-file lane chain; demand lists only as cross-check |
| D7 | Shared-stop semantics | Paired directional stops (BS05/BS06) must not be drawn as interchanges | Interchange = same stop ID in ≥2 lines' lane chains (computed, not assumed) |
| D8 | Feature must not start/require SUMO | Launch cost + environment dependence | Parser-only data path (already used at mount); verified by design review |
| D9 | Tkinter Canvas performance at full network | ~7,300-item static scene already exists in Live; explorer reuses same renderer approach | Draw simplified route layer only (edges of 3 routes + stops), not the full decorative scene |

## 8. Acceptance criteria for a future implementation phase (for approval)

1. Explorer opens from the shell with **no SUMO process started** and shows whichever
   profile is active in Level 5 details.
2. All 3 routes, 23 stops, and exactly the 5 verified interchanges render; stop order
   matches §2 exactly for the default profile.
3. Selecting each line/station produces the states described in §6; departure offsets
   are always captioned as configuration, never as a timetable.
4. No existing file, profile, hash, or simulation behaviour changes; Live view and
   Results render byte-identically (regression screenshots).
5. New tests cover: route derivation from files, interchange computation, per-profile
   position resolution, and selection-state rendering headlessly.

## 10. Revision R2 — Response to Visual Review (APPROVE WITH REVISIONS)

After a visual review of the first mockup (verdict: *Approve with revisions*), the design
and mockup were revised as follows. No application code, data, or simulation behaviour changed.

| Review finding | Correction applied in R2 |
|---|---|
| W1 — stop-to-stop chords cut across blocks; not real roads | Routes are now drawn as **per-edge polylines from the parser's lane shapes** for the active profile (20/12/8 edges for B1/B2/B3), so roundabouts (J4/J11) and curved streets follow the real geometry |
| W2 — label collisions (esp. SW cluster BS01/BS02/BS09/BS10) | Systematic placement rule (see below): ordered candidate offsets scored against placed labels, stop dots, and route segments; first collision-free candidate wins |
| W3 — paired directional stops collapse (BS03/BS08, BS02/BS09) | Paired stops are drawn as **separate dots offset perpendicular to their road** (±6–8 px screen offset); underlying network coordinates are unchanged — offset is render-only |
| W4 — dimmed routes too faint to trace | Non-selected routes render at **58% opacity** (selected at 100% and greater width), so all three loops remain traceable in the reference state |
| W5 — token direction arrows; dead panel space | **Two+ direction arrows per route**, placed on long segments ≥34 px from stops; panel gains an **Interchanges (5)** mini-list between the stop list and the station card, filling the void |
| — (mandatory) road underlay | All normal+internal edges drawn faint (`#33414F`) beneath the routes for geographic orientation |
| — (mandatory) selected-label readability | Selected station's expanded name gets a **solid backing rectangle** (`surface` fill + border) so no line strikes through text |

**Label-placement rule (normative for implementation).** For each stop (in ID order):
try candidate offsets in fixed priority order — right, left, above-right, above-left,
below, above, far diagonals. A candidate is accepted only if its label rectangle
(clearance-expanded by 3 px) intersects no already-placed label, no stop dot
(6 px box), and no route segment (centre distance ≥ 9 px). If none passes, the first
candidate is used (graceful degradation, still readable). Paired-stop dots are offset
perpendicular before placement; their labels then follow the same rule. BS05/BS06
(terminal pair near J4) additionally prefer below/above candidates respectively.

**Remaining mockup limitations (disclosed honestly).**
- The R2 mockup **does** use actual parsed edge polylines (decimated to ≤6 points/edge
  for the underlay only; route edges use full lane shapes), so W1 is genuinely fixed —
  not merely restyled. Production must use full shapes without decimation.
- Label placement in the mockup is a faithful implementation of the rule above in
  browser JS; the Tkinter implementation must re-implement the same candidate scoring
  on Canvas (no browser geometry APIs available there).
- Schematic (metro-diagram) mode remains future work requiring authored layout data (§7/D3).
- The mockup shows the default profile only; per-profile resolution (D1) is a runtime
  requirement, not demonstrated visually.

## 9. Mockup

`transit_explorer_mockup.png` (same folder, 1326×663) — **R2 revised mockup**: routes drawn
along the real edge polylines of the active (default) profile with a faint road underlay,
the five interchanges ringed, BS03 selected (label on a solid backing), B1 selected with
B2/B3 at 58% opacity, paired stops BS02/BS09 and BS03/BS08 drawn as separate offset dots,
and the Interchanges list filling the details panel. It is a design reference only;
production rendering would use the existing Canvas renderer and parser at runtime. See §10
for the revision record and remaining mockup limitations.
