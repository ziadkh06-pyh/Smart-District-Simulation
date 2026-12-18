# Transit Network Explorer — UI Simplification & Passenger-Friendly Station Naming Proposal

> **Nature:** proposal only. No code, data, route, stop, network, or baseline change is
> made or authorised by this document. All proposed names are derived exclusively from the
> *existing* descriptive labels in the stops data (no invented landmarks). Implementation
> requires explicit Team Leader approval, including a separately approved stops-data
> amendment (with profile-hash re-pinning) if friendly names are adopted in data.
> Until then the Explorer keeps showing the current verbatim names.

## 1. Text audit — every visible element, with before/after

Classification key: **Keep** (already minimal) · **Shorten** · **Remove** (duplication) ·
**Move** (demote to secondary/small/muted).

| # | Element (where) | Current text ("Before") | Class | Proposed ("After") | Why |
|---|---|---|---|---|---|
| 1 | Page title | "Transit Network Explorer" | Keep | — unchanged | Clear, short |
| 2 | Page subtitle | "Bus network preview · no simulation running" | Shorten | "Bus network preview" | The "no simulation" fact is repeated by #3 |
| 3 | Header note (right) | "Preview only — Start a run in Simulation Center" | Shorten | "Preview — start runs in Simulation Center" | Same meaning, fewer words; keep one such note only |
| 4 | Profile label | "Profile:" | Keep | — | Necessary control label |
| 5 | Fallback profile names | "V5-B1.6 Accepted (J2 + Adaptive J5/J10 + J14)" etc. | Keep | — (system labels, not user-facing copy to rewrite here) | Profile IDs are protected identifiers |
| 6 | Line chips | "All lines", "B1", "B2", "B3" | Keep | — | Minimal already |
| 7 | Interchange legend | "◉ interchange (5)" | Keep | — | Explains the ring symbol in 3 words |
| 8 | Map footer | "Geographic layout from the active network profile · loop arrows show direction of travel" | Shorten | "Actual roads · arrows show direction" | One idea per clause; the profile name is already in the header |
| 9 | Default panel heading | "All three bus lines" | Keep | — | Plain and clear |
| 10 | Default instruction | "Select a line above, or click a route / stop on the map." | Shorten | "Select a line or a station." | Shorter; "above" is layout-dependent |
| 11 | Default per-line rows | "B1 — Bidirectional loop · 2 buses · 10 stops" (×3) | Shorten | "B1 · Bidirectional · 2 buses" | Stop count repeats in the line detail (§3); kind word shortened |
| 12 | Line detail title | "Line B1 — Bidirectional loop" | Shorten | "B1 · Bidirectional loop" | "Line" is redundant with context |
| 13 | Bus/departure line | "2 buses · configured departures B1_1 @ 0 s · B1_2 @ 450 s" | Shorten | "2 buses — B1_1 at 0s · B1_2 at 450s" | Drops the bureaucratic "configured departures" from the main line |
| 14 | Departure caption | "Configured departures — configuration data, not a timetable." | Shorten + Move | Small muted line: "Departure offsets are settings, not a timetable." | Keep the honesty, demote the wording |
| 15 | Stop-list rows | `1. BS01  SW Gateway Terminal (B1_OB)` | Shorten | `1. Southwest Gateway` + muted `BS01` (see §2 naming) | Name first, ID secondary; direction code removed from list view |
| 16 | Interchange badges in stop list | `⇄ B2` / `⇄ B1, B3` | Keep | — | Compact and universal |
| 17 | Interchange heading | "INTERCHANGE STATIONS (5)" | Keep | — (title case in implementation: "Interchange stations (5)") | Already minimal |
| 18 | Interchange rows | `BS03  Central Core EB (B1_OB, B2) — B1 ⇄ B2` | Shorten | `BS03 · Central Core — B1 ⇄ B2` | Parenthetical codes repeat the chips at right |
| 19 | Station card caption | "SELECTED STATION" | Remove | — (card heading is self-evident) | Pure repetition |
| 20 | Station title | `BS03 · Central Core EB (B1_OB, B2)` | Shorten | `Central Core Eastbound` (name primary) + muted `BS03`, see §2 | Code suffix is internal jargon |
| 21 | Station road line | `Road R01 · J5 → J6 (eastbound)` | Move (secondary) | Small muted line: "R01 · J5 → J6" | Junction/road codes are detail, not headline |
| 22 | Served-by / position line | `Served by B1, B2 · Stop 3 of 10 on B1 · Stop 3 of 10 on B2` | Shorten | `B1 · B2 — Stop 3 of 10 on both` (generalised per stop) | Same information, half the words |
| 23 | Live-view button | "Show in Live View" | Keep | — | Clear action verb |
| 24 | Map stop labels | `BS01`…`BS23` | Keep | — (IDs stay primary **on the map**; friendly names appear in panel/selection only) | Map legibility at small sizes |
| 25 | Selected-stop map callout | `Central Core EB (B1_OB, B2)` (verbatim) | Shorten | Friendly name only (e.g. "Central Core Eastbound") | Matches §2; ID already on the dot label |
| 26 | Empty/default state | Heading + instruction + 3 summary rows + interchange list | Keep structure | — (with shortened texts above) | Default state is already informative, not empty |

**Net effect:** every string above is shorter or explicitly secondary; nothing that helps a
user identify a route, direction, stop, or interchange is removed. IDs remain visible
(muted/secondary) everywhere they appear today.

## 2. Passenger-friendly station names — proposal for all 23 stops

Rules applied: IDs and coordinates unchanged; names shortened from the existing verbatim
labels only (no invented landmarks); directional suffixes (EB/WB/NB/SB) dropped **unless**
needed to distinguish a paired opposite-direction stop (BS02/BS09, BS03/BS08, BS04/BS07),
where the full word (Eastbound/Westbound/Northbound/Southbound) replaces the code.
"Terminal/Approach" wording is kept only where it distinguishes the stop's role.

| ID | Current name (verbatim) | Proposed name | Reason | Confidence / review flag |
|---|---|---|---|---|
| BS01 | SW Gateway Terminal (B1_OB) | **Southwest Gateway** | Shortens abbreviation; paired concept with BS10 approach | High |
| BS02 | West Core NB (B1_OB) | **West Core Northbound** | Pair of BS09 (opposite carriageway, ~14 m apart) — direction genuinely needed | Medium — Leader to confirm full-word direction style |
| BS03 | Central Core EB (B1_OB, B2) | **Central Core Eastbound** | Interchange; paired with BS08 westbound stop nearby | Medium — same style question as BS02 |
| BS04 | NE Core NB (B1_OB, B3) | **Northeast Core Northbound** | Pair of BS07 on the return carriageway | Medium |
| BS05 | NE Gateway Approach (B1_OB) | **Northeast Gateway Approach** | Keeps Approach/Terminal distinction vs BS06 | High |
| BS06 | NE Gateway Terminal (B1_IB) | **Northeast Gateway Terminal** | Terminus of B1 outbound→inbound turn at J4 | High |
| BS07 | NE Core SB (B1_IB) | **Northeast Core Southbound** | Pair of BS04 | Medium |
| BS08 | Central Core WB (B1_IB) | **Central Core Westbound** | Pair of BS03 | Medium |
| BS09 | West Core SB (B1_IB, B3) | **West Core Southbound** | Pair of BS02 | Medium |
| BS10 | SW Gateway Approach (B1_IB, B2) | **Southwest Gateway Approach** | Approach to BS01 terminal; distinct from BS01 | High |
| BS11 | NW Residential Terminal (B2) | **Northwest Terminal** | "Residential" is land-use jargon, not a place name | High |
| BS12 | North Collector Shared (B2, B3) | **North Collector** | "Shared" is replaced by the interchange ring/badge | High |
| BS13 | East Central Res (B2) | **East Central Residential** | Expands abbreviation; kept distinct from BS21 "East Core" | Medium — Leader may prefer "East Central" alone |
| BS14 | East Perimeter (B2) | **East Perimeter** | Already short and unique | High |
| BS15 | SE Residential WB (B2) | **Southeast Residential** | Direction code dropped (no pair); keeps BS20 distinct via "Connector" | Medium — SE pair needs Leader check |
| BS16 | South Core WB (B2) | **South Core** | Direction dropped; unique in the south | High |
| BS17 | West Park Connector (B2) | **West Park Connector** | Already clear; kept to distinguish from BS18 | High |
| BS18 | NW Park Ring (B2) | **Northwest Park Ring** | "Ring" distinguishes it from BS17's connector road | High |
| BS19 | South Collector Terminal (B3) | **South Collector Terminal** | Loop origin/terminus role is meaningful here | Medium — shorten to "South Collector" if Leader prefers uniform brevity |
| BS20 | SE Connector NB (B3) | **Southeast Connector** | Direction dropped; "Connector" distinguishes from BS15 | Medium (SE pair, see BS15) |
| BS21 | East Core NB (B3) | **East Core** | Direction dropped; distinct from BS13 "East Central…" | High |
| BS22 | North Cross Collector (B3) | **North Crossing** | Shortens collector jargon; unique in the north | Medium — "North Cross" alternative if shorter preferred |
| BS23 | SW Connector SB (B3) | **Southwest Connector** | Direction dropped; distinct from BS10 approach & BS01 terminal | High |

**Display rule accompanying these names:** map labels stay `BSxx` (legibility); the friendly
name appears in the stop list, station card, and selected-stop callout, always with the ID
visually secondary (muted). If friendly names are later adopted **in data**, that is a
separate approved change to the stops definitions with profile-hash re-pinning — this
proposal does not authorise it.

## 3. The five interchanges — recommended presentation

BS03 — B1 ⇄ B2 · BS04 — B1 ⇄ B3 · BS09 — B1 ⇄ B3 · BS10 — B1 ⇄ B2 · BS12 — B2 ⇄ B3.

- **On the map:** white-ringed dot (existing treatment) — identical for all five; no colour
  mixing inside the dot (would imply a fourth line colour).
- **In the panel list:** friendly name first, ID muted, then line chips in line colours:
  e.g. `BS12 · North Collector — B2 ⇄ B3`.
- **When selected:** station card headline uses the friendly name (BS03 → "Central Core
  Eastbound"), chips show both lines, and the position line reads
  "Stop 3 of 10 on B1 · Stop 3 of 10 on B2" (shortened per §1 #22).
- Directional pairs BS03/BS08 and BS04/BS07 are **not** interchanges (single line each,
  opposite carriageways) — the ring treatment must never be applied to them; their names
  carry the direction word instead.

## 4. Unresolved decisions for Team Leader approval

1. **Directional wording style** for paired stops: full words (Northbound/Westbound…)
   as proposed, or single-letter suffixes retained for just those four stops?
2. **"Residential" descriptor:** keep for BS13/BS15 (distinctiveness) or drop everywhere
   for maximum brevity (then BS13/BS21 and BS15/BS20 pairs need another distinguisher)?
3. **"Terminal" consistency:** keep on terminus stops only (BS01, BS06, BS11, BS19 per
   proposal) or drop everywhere for uniformity?
4. **Name length cap** for panel/callout display (proposal assumes ≤ ~26 characters;
   "Northeast Gateway Approach" at 26 is the longest).
5. **Data adoption path:** friendly names as display-only mapping in the Explorer
   (no data change, mapping table reviewed here) vs amending stops definitions later
   (hash re-pinning + baseline re-verification). Recommend display-only first.
6. **Implementation gate:** the text changes in §1 are presentation-only and can proceed
   independently of the naming decision — approve §1 separately if §2 needs more deliberation.
