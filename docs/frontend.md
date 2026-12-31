# Frontend Spec: Planning Factory

## 1. Visual reference

![Planning Factory reference](./assets/planning-factory.png)

The image above (1344×756, 16:9) is the **map**. Use it as the background and don't redraw it. All game behavior is an overlay on top.

Copy it to `apps/web/public/planning-factory.png`.

## 2. Anatomy of the reference

| Element | Position | Behavior |
|---|---|---|
| **Title plate** "PLANNING FACTORY" | top center | Static; brand |
| **5 stars** | top center, right of title | Live quality score (0-5); see `plan.md` §9 |
| **Project Progress** bar | top center, right | Phase completion, animated fill |
| **Current Quest** card | bottom-left ("Grill the PM") | Updates from `quest.updated` events |
| **Rooms** (7) | isometric cluster | Highlight when their phase is active |
| **Numbered robot badges** | on each worker | Clickable station hotspots |
| **Center lobby** (Router) | center | Visual hub; route branch indicator |
| **APPROVE badges** | Grill Room, Client Lounge, Dev Bay | Gate indicators (gold when pending) |

## 3. Rooms ↔ phases ↔ stations

| Room (color) | Phase | Stations |
|---|---|---|
| **Mailroom** (blue) | 1 Understand | 1 Intake, 2 Extractor *(2b glossary inside)* |
| **Grill Room** (teal) | 2 Gaps + PM Grill | 3 Gap Analyst, 4 Griller, 5 Integrator |
| **Lobby** (wood) | Router | 6 Router |
| **Research Lab** (purple) | 3 Market Research (optional) | 7 Sanitizer *(new)*, 8 Scout, 9 Explorer, 10 Synthesizer |
| **Idea Studio** (orange) | 4 Innovation (optional) | 11 Abstractor, 12 Ideator, 13 Critic, 14 Originality Guard |
| **Writing Room** (green) | 5 Synthesis + Verification | 15 Merger, 16 Question Strategist, 17 Writer, 18 Checker, 19 QA |
| **Client Lounge** (yellow) | 6 Client Answers + Iteration | 20 Answer Integrator, 21 Archivist |
| **Dev Handoff Bay** (red) | 7 Development Handoff | 22 PRD Composer, 23 Slicer, 24 Handoff QA |

Known image quirks:
- The Slicer badge reads "30". It's station **23**.
- Station **7** has no robot in the image. Render a small badge and a subtle "booth" glow near the left monitors of the Research Lab.
- Optional rooms (Research Lab, Idea Studio) are dimmed with a "Skipped" ribbon when the router bypasses them.

## 4. Map implementation

```
<MapStage>                         // aspect-ratio: 16/9; position: relative; max-width: 100%
  <img src="/planning-factory.png" />          // object-fit: contain, no-drag
  <RoomTints />                    // SVG polygons per room (opacity 0 → 0.25 when active)
  <CratesLayer />                  // animated crates travelling between station anchors
  <HotspotsLayer />                // 24 station hotspots + 4 gate hotspots
  <Hud />                          // top plate, stars, progress, quest
  <StationDrawer />                // right-side panel
  <GateModal />                    // per-gate dialogs
</MapStage>
```

All overlay positions are **percentages of the stage** (`left = x/1344*100%`, `top = y/756*100%`), so everything scales with the image. Keep every coordinate in **one file**: `src/lib/hotspots.ts`. Don't scatter magic numbers.

### Station anchors (px on the 1344×756 reference; approximate, calibrate with debug mode)

| # | Station | x | y |
|---|---|---|---|
| 1 | Intake | 215 | 345 |
| 2 | Extractor | 298 | 280 |
| 3 | Gap Analyst | 415 | 170 |
| 4 | Griller | 443 | 228 |
| 5 | Integrator | 603 | 163 |
| 6 | Router | 633 | 372 |
| 7 | Sanitizer *(new)* | 735 | 215 |
| 8 | Scout | 862 | 152 |
| 9 | Explorer | 866 | 244 |
| 10 | Synthesizer | 979 | 162 |
| 11 | Abstractor | 1090 | 264 |
| 12 | Ideator | 1073 | 342 |
| 13 | Critic | 1157 | 375 |
| 14 | Originality Guard | 1226 | 335 |
| 15 | Merger | 345 | 460 |
| 16 | Question Strategist | 393 | 545 |
| 17 | Writer | 447 | 520 |
| 18 | Checker | 487 | 602 |
| 19 | QA | 556 | 569 |
| 20 | Answer Integrator | 825 | 554 |
| 21 | Archivist | 745 | 545 |
| 22 | PRD Composer | 925 | 432 |
| 23 | Slicer | 1015 | 451 |
| 24 | Handoff QA | 1100 | 483 |

### Gate anchors

| Gate | Location | Anchor (x, y) |
|---|---|---|
| Gate 1: approve competitors | Research Lab, near Scout | 905, 120 |
| Gate 2: PM review | Writing Room, whiteboard/printer area | 515, 495 |
| Gate 3: baseline approval | Client Lounge, video-call screen "APPROVE" | 885, 540 |
| Gate 4: tech lead approval | Dev Handoff Bay, blueprint wall | 1060, 425 |
| Grill (PM) | Grill Room, the human at the desk | 520, 235 |

### Room tint polygons
Define one SVG polygon per room in `rooms.ts` (traced by eye over the image, calibrated with debug mode). They are used for the active-phase glow and the "Skipped" ribbon.

## 5. Station states (visual language)

| State | Hotspot visual |
|---|---|
| `idle` | Numbered chip, normal |
| `working` | Pulsing ring in the room color, tiny typing dots above the chip |
| `waiting_human` | Gold ring plus a ✋ bubble; the room gets a subtle spotlight |
| `done` | Green check on the chip |
| `retrying` | Orange circular arrow with `n/2` |
| `failed` | Red ring, shake once |
| `skipped` | Chip dimmed to 40% with a dashed outline |

Speech bubbles use the initials-plus-emoji convention (e.g. `RE: 🔍`) while a station is working.

## 6. Crates (state made visible)

- One small isometric crate per tracked item. Color is from status:
  green ✅ client confirmed · blue 🧑‍💼 internal · yellow 🟡 assumed · orange/red ⚠️❓❌ unresolved · teal 🔎 market evidence · purple 💡 suggestion · gold 🏅 approved scope.
- `crate.created` makes it pop in at a station. `crate.moved` animates along a straight or curved SVG path between station anchors (Framer Motion, 600-900 ms). `crate.status_changed` flips the color with a small flash.
- Crates are aggregated into **stacks with counters** (e.g. `✅ 7`) near each station to avoid clutter. A max of 5 individual crates are visible per station.
- A **Crate Legend** (bottom-right, collapsible) shows the colors and live counts. Clicking a color filters the Items view.
- **Sorting gate effect:** near Gate 3, teal and purple crates are diverted onto a "reference only" side path. Only green, blue-with-authority and gold crates pass.

## 7. HUD

**Top plate (centered):** `PLANNING FACTORY` · ★★★★★ · Project Progress.
- Stars: filled count from `score.updated`. Hover shows the 5-line breakdown. Earning a star plays a pop and sparkle.
- Progress: `phase.updated` pct. Skipped optional phases are excluded from the denominator.

**Current Quest (bottom-left):** icon + "Current Quest" + title. Examples: *Understand the request*, *Grill the PM*, *Approve the competitors*, *Review the draft brief*, *Wait for the client*, *Approve the baseline*, *Slice the PRD*. Clicking it focuses the camera on the active room (pan/zoom). Add a "Next:" subline.

**Top-right toolbar:** project switcher, View tabs, Run options (Research: Auto/On/Off), Sound toggle, Debug toggle.

## 8. Views (tabs; the map is the default)

| View | Content |
|---|---|
| **Factory** | The map and HUD |
| **Brief** | Rendered brief with status chips, quote popovers, version selector, v-diff |
| **Research** | Competitor cards, comparison table, flow diagram (observed/inferred badge), design tokens, screenshots. Banner: *Reference only, not requirements* |
| **Ideas** | Four buckets, hero idea, MVP/v2/Future, originality report |
| **Questions** | Grill log and client packet, with accept/defer/reject for ideas |
| **Backlog** | PRD and slice cards with traces, dependencies and acceptance criteria; exports |
| **Timeline** | Event log replay and a per-station run table (duration, tokens, cost) |

## 9. Station drawer (click a hotspot)

Right-side panel (about 420 px; full-screen sheet on mobile):
1. Header: number, game name, formal name, room color band, kind and tier badges.
2. Status and last run time/duration.
3. **What it does** (one paragraph from the registry).
4. **Inputs** and **Outputs** (collapsible JSON with friendly summaries).
5. **Items it produced** (crate chips, clickable).
6. **Checks** (for stations 14, 18, 19, 24: pass/fail list).
7. **Log** (last 20 events for this station).
8. Actions: *Re-run from here* (when allowed), *View prompt* (live mode only), *Copy JSON*.

## 10. Gate modals

| Gate | UI |
|---|---|
| **Grill (station 4)** | Interview card: "Question n", why it matters, **recommended answer + evidence**, option chips, "depends on / unlocks". Buttons: **Answer · Don't know · Ask client · Skip · Stop**. A running list of decisions made sits at the side |
| **Gate 1** | Competitor cards (name, URL, category, one-liner). Approve, edit, remove, add by URL. Allow zero to five selections. Explain an empty result |
| **Gate 2** | Split view: editable brief on the left, question list (reorder, edit, delete) on the right, checks report on top. Buttons: *Approve and send*, *Send back to step…* |
| **Gate 3** | Baseline summary: confirmed items, named assumptions, open decisions. Choose *Client approved* or *Provisional (PM-approved)*; provisional requires listing assumptions. Gold seal animation and confetti on approval |
| **Gate 4** | Slice list with traces. Approve or request changes |

## 11. Client portal (separate light page)

`/client/[token]`: no factory map. It shows project name, the question packet (one card per question with options and a free-text field), idea cards (**Accept / Defer / Reject**), and a short brief summary. It must work well on mobile.

## 12. Design tokens (sampled from the reference)

```
--bg:            #F7EFDD   (cream)
--hud:           #2F4B6A   (navy plate)
--hud-text:      #FFFFFF
--star:          #F5B81C
--progress:      #4CAF50
--room-mailroom: #3F6EB5
--room-grill:    #2A9D8F
--room-research: #7B5EA7
--room-ideas:    #F39C34
--room-writing:  #6BAA4F
--room-client:   #F2C230
--room-dev:      #D9534F
--lobby-wood:    #C9945A
--gate-gold:     #E2B33C
Fonts: heading "Fredoka" or "Baloo 2" (rounded); body "Inter"; badges "Inter" 600
Radius: 12px cards, 999px chips. Soft shadows. No dark mode in v1.
```

## 13. Component tree and files

```
apps/web/src
├─ app/
│  ├─ page.tsx                        // project list + new project
│  ├─ projects/[id]/page.tsx          // Factory view (tabs)
│  └─ client/[token]/page.tsx         // client portal
├─ components/
│  ├─ map/ MapStage, HotspotsLayer, Hotspot, RoomTints, CratesLayer, Crate, CrateLegend, DebugOverlay
│  ├─ hud/ TopPlate, Stars, ProgressBar, QuestCard, Toolbar
│  ├─ drawer/ StationDrawer
│  ├─ gates/ GrillCard, Gate1Competitors, Gate2Review, Gate3Baseline, Gate4Backlog
│  ├─ views/ BriefView, ResearchView, IdeasView, QuestionsView, BacklogView, TimelineView
│  └─ ui/ (shadcn)
├─ lib/ hotspots.ts, rooms.ts, agents.ts, status.ts, api.ts, sse.ts
├─ store/ useRunStore.ts   // stations, crates, gates, quest, score, events
└─ styles/
```

`useRunStore` is reduced purely from the event log, so a replay of `/events` rebuilds the exact UI. Never mutate game state from anywhere else.

## 14. Motion and feedback

- Station start: ring pulse and bubble pop. Station complete: check pop and a small "ding".
- Crate move: eased path, slight bounce on arrival.
- Retry loops: crate travels back along the loop path with an orange trail.
- Gate open: gold ring expands, modal slides in. Gate resolved: stamp animation.
- Stars: scale-in with sparkle. Baseline approval: confetti and the vault seal.
- `prefers-reduced-motion`: disable travel animations and confetti. Use fades and static markers.

## 15. Accessibility and responsiveness

- Every hotspot is a real `<button>` with `aria-label="Station 4, Griller, working"`. Tab order follows station numbers. Enter opens the drawer.
- Status is never color-only (icons and text labels too).
- A **List mode** toggle renders the 24 stations as an accessible list/table for screen readers and small screens.
- Under 900 px width: the map becomes pannable and pinch-zoomable with the drawer as a bottom sheet. Below 600 px, default to List mode.
- Contrast AA on all text and chips.

## 16. Debug and calibration tools

`?debug=hotspots` shows hotspot rectangles with coordinates, room polygons, and a click-to-print-coordinates helper so anchors can be tuned quickly. `?replay=<runId>` replays a stored run at 1×/4×/16×.

## 17. Acceptance criteria (frontend)

- [ ] The reference image renders crisply at 16:9 and scales without overlay drift
- [ ] All 24 stations (+7) and the 4 gates are clickable and keyboard reachable
- [ ] The HUD matches the reference (title plate, 5 stars, progress, Current Quest)
- [ ] A mock run animates through every station with crates moving and colors changing
- [ ] Optional rooms are dimmed with a "Skipped" ribbon when bypassed
- [ ] The Grill card, Gate 1-4 modals and the client portal work end-to-end
- [ ] Refreshing mid-run restores the same map state
- [ ] List mode and reduced-motion mode work
