# P2.6.1-Y — Stitch Design: Smart District Passenger Analytics Dashboard

High-fidelity desktop design mockups (1326×663) rendered pixel-exact from HTML/CSS
(`screen1_first_viewport.html`, `screen2_lower_analytics.html`) so every value, axis
and label is exact. **Design only — not yet implemented in the Tkinter app.**
Sample values are the brief's reference values (n=38 cohort); the app binds real run data.

## Screens
1. `screen1_first_viewport.png` — compact header (title, Level 5 subtitle, Stopped—Partial
   pill, sim-time/coverage, Browse + Back actions); editorial hero (dominant 6.7 min average
   waiting with n=38, then hairline-separated Completed 38/38 teal, Journey 9.7 min blue,
   P95 10.9 min amber); primary chart **"Where Do Passengers Wait the Longest?"** — top-6 stops,
   amber magnitude bars on a 0–10 min grid, exact values, separate `n=` sample badges
   (n≤2 flagged discreetly, bar colour never encodes sample size), "View all stops →".
2. `screen2_lower_analytics.png` — Passenger Service Detail: waiting-time distribution
   histogram (amber, count + %), boardings by bus line (blue horizontal bars with share %),
   journey-duration histogram (teal); one concise Key Findings panel and a discreet
   Export / Technical-details area. No KPI tables, outcomes/traffic panels, collisions,
   or diagnostic dumps anywhere in the main composition.

## Palette tokens (brief-exact)
| Token | Value | Use |
|---|---|---|
| Main background | #151A20 | canvas |
| Header/panel | #202A34 | panels |
| Elevated | #26323D | buttons, badges, rail active |
| Border | #35414C | hairlines, panel edges |
| Primary text | #F4F6F8 | numerals, titles |
| Secondary text | #A4AFBA | captions, nav |
| Teal | #37B69D | completion, journey-duration chart |
| Amber | #E5A94E | waiting magnitude, P95, status |
| Blue | #82ADE2 | journey hero, bus-line chart |

## Tkinter implementation mapping (for the next approved phase)
- Tokens map onto `platform_shell/design_system.py` PALETTE (canvas/surface/surface_elevated/
  border/ink/ink_muted/accent/amber/blue already exist; values differ slightly and would be
  adopted or kept per approval).
- Data binding is unchanged: P2.6.1-W/X view-model (`passenger_service`, `bus_performance`),
  with the by-stop chart showing top 6–8 stops by default + "View all stops" expansion to the
  full sorted list; all series/draws synchronous-at-creation (existing lesson retained).
- Left rail, navigation lifecycle, exact-run post-stop open, and Back behaviour untouched.
