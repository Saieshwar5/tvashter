# 04 — Tvashter: Master Build Roadmap (v0.1 → v1.0) & Complete Discovery Record

**GitHub Repository:** `https://github.com/Saieshwar5/tvashter`  
**Current Milestone:** **v0.1 Shipped** (`PR #1: feat/v0.1-studio-foundation → main`, 28 files, 10/10 passing tests, ~20% of full studio vision).

---

## 1. Current Baseline — What Is Already Built (`v0.1`, PR #1)

- Working Python CLI (`tvashter init|build|verify|render|measure|pin|variant|sync-agents|mcp|dev`).
- Canonical product folder template (`tvashter.yaml`, `specs/`, `mech/`, `tests/`, `lab/`) with strict `locked_by_human: true` enforcement.
- Built-in fast box-solid parametric engine exporting real binary `.glb`, printable `.stl`, and semantic `assembly.meta.json`.
- 7 deterministic Hardware CI checks (validity, 0 collisions, lid clearance, wall strength, envelope, mass, USB-C alignment) + exact `measure_parts`.
- Headless Pillow multi-angle & cutaway PNG renderer (`iso`, `cutaway`, `front`, `top`) with collision highlights.
- Unified JSON-RPC 2.0 stdio MCP server (8 tools) + auto-sync configs for `claude`, `codex`, and `agy` + Git worktree variant helper.
- Starter FastAPI local daemon, offline 3D web preview, 10 passing `pytest` tests, and GitHub Actions CI.

---

## 2. Phased Build Roadmap (`v0.2` → `v1.0`)

### Phase 1 (`v0.2` — PRs #2–#4): The Clean 3-Panel Studio & T3-Code Provider Control Plane
*Goal: Deliver the exact calm, AI-first UX we designed—making human + AI CLI collaboration effortless.*
- **PR #2 — T3-Code-Style CLI Provider & Chat Engine:**
  - `Settings → Providers` backend & UI: detect `claude`, `codex`, `agy` install/login status, 1-click Install, 1-click official Sign-In, `[Fast | Balanced | Deep]` effort mapping, Safe Auto-Work permissions, Automatic Handoff Brief when switching CLIs mid-chat, `Settings → My Design Rules` (Global + Per-Project), and 1-click `Second Opinion` audit.
  - Automatic Git visual snapshot on every agent edit (`Restore This Version` + `Compare in 3D`).
  - Push-to-Talk Voice Mic input (local Whisper / browser speech API).
- **PR #3 — Clean 3-Panel Studio UI & Three.js Product-Studio Viewport:**
  - **Obsidian Forge** & **Neutral Matte Studio** themes + Visual Studio Home Gallery.
  - Collapsible Projects sidebar, swappable Left/Right Chat, contextual `[3D] [Circuit] [Parts & Cost] [Checks]` top pills, instant `watchfiles` WebSocket live reload.
  - True **Three.js WebGL PBR viewport** loading real `.glb` with studio shadows, `[Wireframe]` / `[X-Ray]` toggles, interactive **3D ViewCube**, numbered cm/mm grid + 1-click **Scale Ref** (Hand/Phone/Mug/Person), collapsible `Parts` Hide/Lock list, Cutaway & Explode sliders, and **Side-by-Side Synced 3D Compare**.
- **PR #4 — The 6 Human Visual Guidance Tools:**
  - Smart Select (`Part` / `Face` / `Edge`), Freehand **Pencil / Rough Diagram** drawing directly over 3D, Multi-Angle Numbered Pins (`#1`, `#2`, `#3`) batched as thumbnail chips in chat, Area Highlighter, **Move Ghost** drag handles, context-only 2–4 part sliders + Material Swatches, and hard Human Lock trade-off cards.

### Phase 2 (`v0.3` — PRs #5–#7): Real Industrial CAD (`build123d`), Parts Library & Printability (`OrcaSlicer`)
*Goal: Upgrade from prototype boxes to real curved, manufacturable physical products.*
- **PR #5 — OpenCascade B-Rep CAD Engine (`build123d` / `CadQuery`):**
  - Real curved fillets, chamfers, circular screw holes, snap-fit clips, internal ribs, vent grids, surface **Emboss / Deboss** (text & `.SVG` logos), exact curved collision math, and factory-ready **`.STEP`** export.
  - Drag-and-drop import of external `.STEP` / `.STL` / `.GLB` files as locked reference parts.
- **PR #6 — Verified Parts Library & Pro Escape Hatches:**
  - Shared searchable `+ Add Part` catalog (M2/M3 screws, brass heat-set inserts, USB-C ports, batteries, switches, displays, motors, bearings) accessible to both humans and MCP agents.
  - 1-click `Open in FreeCAD`, `Open in Blender`, and `Open in KiCad` with live file-save round-trip.
- **PR #7 — Real Manufacturing & Slicer Worker (`OrcaSlicer` CLI + Online Fab DFM):**
  - Headless `OrcaSlicer` / `PrusaSlicer` printability assertions (real print time, filament grams, overhangs > 45°, support waste %) + CNC inner corner & screwdriver-reach checks + online fab rule profiles (JLCPCB / PCBWay / SLA / SLS / MJF / CNC) + `tvashter doctor` Arch/Linux health check.

### Phase 3 (`v0.4` — PRs #8–#10): Electronics Co-Design (`KiCad` + Block Maps + Datasheets)
*Goal: Make smart electronic/IoT products and robots seamless for beginners and pros alike.*
- **PR #8 — Visual Block Map & Fast Prototype Mode:**
  - Plain-English visual Block Diagram (`[Battery] → [USB-C] → [ESP32] → [Sensor + Screen]`) approval step + Fast Prototype Mode placing off-the-shelf dev modules inside the 3D shell with a clean wiring guide.
- **PR #9 — Custom PCB Worker (`KiCad` + `atopile` + `KiBot`) & Mechanical Sync:**
  - Compile real KiCad schematics & boards, run real `kicad-cli` ERC & DRC checks, auto-export real 3D `pcb.step` straight into mechanical collision checks, and keep buttons/ports synchronized between shell and board.
- **PR #10 — Local PDF Datasheet Search, Power Estimator & Firmware Co-Location:**
  - SQLite FTS5 indexing for `elec/datasheets/` (`tvashter_library_search`), battery-life & charging estimator, starter MCU firmware in `fw/` sharing the exact circuit pin map, and one-click JLCPCB/PCBWay Factory Upload Packs (Gerbers + CPL + BOM).

### Phase 4 (`v0.5` — PRs #11–#12): Virtual Physics, Photoreal Renders & Costed BOM
*Goal: Catch structural/thermal flaws before ordering prototypes and produce launch-ready visuals & cost breakdowns.*
- **PR #11 — Physics Simulation Workers (`Gmsh` + `CalculiX` / `Elmer` / `OpenFOAM` / `MuJoCo`):**
  - One-click structural squeeze/load tests rendered as blue-to-red 3D stress heatmaps, thermal/airflow checks, and rigid-body motion/clearance checks for robots & mechanisms.
- **PR #12 — Photoreal Studio Renders (`Blender`) & Real BOM (`InvenTree`):**
  - Headless `Blender --background` studio photography, color variants, and exploded assembly animations; `InvenTree` BOM/pricing/stock sync; physical prototype caliper calibration log (`lab/workshop_profiles.yaml`).

### Phase 5 (`v1.0` — PRs #13–#15): Native Linux App & Autonomous AI Organization Service
*Goal: Package Tvashter as a crisp native desktop app AND unlock remote multi-agent organization control.*
- **PR #13 — Streamable HTTP MCP Server & Scoped Org Access:**
  - Opt-in HTTPS / Tailscale remote mode with scoped API tokens (`Read-Only`, `Builder`, `Admin`), multi-project concurrency, and 3 autonomy modes (`Co-Pilot`, `Milestone Gates`, `Full Auto`) with async pause/resume approval gates.
- **PR #14 — Composable Delivery Manifest API & Containerized Workers:**
  - Flexible `tvashter_deliver` API letting external Org agents (Supply Chain, Marketing, PM) request either the full product dossier or any exact subset of artifacts; rootless Podman/Docker worker containers for safe remote multi-tenant execution.
- **PR #15 — Native Tauri Linux Desktop App & Installer:**
  - Lightweight native **Tauri** Arch/Linux package (`AUR` / AppImage / `.deb`) wrapping the exact same UI with minimal RAM footprint.

---

## 3. Appendix: Complete Product Discovery Record (Q1–Q62)

| Q# | Topic | Locked Decision |
|---|---|---|
| **Q1** | Physical Product Domains | Universal modular core covering all 5: Smart IoT/Electronics, 3D-Printed Mechanical, Robotics/Machines, Consumer Industrial Design, Precision CNC Metal |
| **Q2** | Target Users | Both **beginners/creative thinkers AND professional engineers** working solo (1 human + AI CLI teammates) via Progressive Depth |
| **Q3** | Core Frustrations Solved | Eliminate tool sprawl, steep CAD learning curves, blind AI 3D guesses, mechanical↔electrical fit mismatches, and slow prototyping loops |
| **Q4** | Product Ambition | The single best AI-first all-in-one studio to design & develop physical products (like Cursor / T3 Code did for coding) |
| **Q5** | Founder Lens | Creative product thinker collaborating visually with AI agents — simple, intuitive surface with full engineering precision underneath |
| **Q6** | AI Communication Style | Creative Co-Founder: plain English, smart design questions, simple physical trade-off explanations, proactive suggestions |
| **Q7** | Creative Inputs | Voice/text chat, hand sketch / photo upload, inspiration photos, templates, real parts picker |
| **Q8** | Stage 1 → Stage 3 Trajectory | Stage 1: Clean Linux Desktop Studio App → Stage 2–3: Expose exact same engine as a Product-Building Service via HTTPS/MCP for an external AI Organization Control System |
| **Q9** | Autonomy Levels | 3 switchable modes per task: `Co-Pilot`, `Milestone Gates` (Concept → Fit → Export), and `Full Auto` |
| **Q10** | Delivery Package | Complete bundle (3D STEP/STL/3MF, PCB/Gerbers/firmware, photoreal visuals, costed BOM, verification & assembly dossier) **+ flexible selective delivery** of whatever any calling agent requests |
| **Q11** | Primary Linux OS | Arch Linux / EndeavourOS / Manjaro / CachyOS |
| **Q12** | Dev Laptop Hardware | 8–16 GB RAM + integrated GPU |
| **Q13** | App Launch Format | Lightweight local Web App first → native Tauri Linux Desktop App once UI matures |
| **Q14** | Linux Tool Management | Hybrid: native Arch binaries + `uv` Python locally, optional Podman/Docker worker containers for heavy sims & server/org deployment |
| **Q15** | Supported AI CLIs | Claude Code (`claude`), OpenAI Codex (`codex`), Antigravity (`agy`) |
| **Q16** | Real Prototyping Path | Starting purely digital + ordering prototypes from online manufacturing services (JLCPCB, PCBWay, online 3D-print/CNC) |
| **Q17** | Storage & Sync | Local Linux Git repositories synced with GitHub |
| **Q18** | Heavy Compute Strategy | Do NOT cripple Tvashter for small laptops; full-power studio naturally scales onto stronger machines when running heavy sims |
| **Q19** | Units | Metric (`mm`, `g`, `°C`) internally everywhere, with optional UI display/input toggle for inches |
| **Q20** | Execution Sandboxing | Project-folder sandbox + timeouts locally; full container isolation when exposed as a remote HTTPS/Org server |
| **Q21** | Opening Screen | Visual Studio Home Gallery (3D thumbnail cards + CI status + `+ New Project` + Templates) |
| **Q22** | New Project Flow | Calm empty right workspace on `+ New Project`; explain in chat → live 3D appears immediately |
| **Q23** | First Concepts | Clean choice: "Explore 3–4 Concept Directions" OR "Build 1 Direct 3D Model" |
| **Q24–25** | Core Layout | Ultra-clean 3-panel studio (`Projects [collapsible]` \| `Chat [swappable Left/Right]` \| `Live 3D Workspace + Simple Toolbar`) |
| **Q26** | Multi-View Right Panel | Contextual top pills: `[3D]` `[Circuit]` `[Parts & Cost]` `[Checks]` (showing only tabs relevant to active project) |
| **Q27** | CLI Control Plane | **T3 Code** model: clean visual Chat UI + `Settings → Providers` to pick, 1-click install, and sign in to CLIs right through the UI |
| **Q28** | Chat Threads | 1 clean continuous chat thread per product project, switching CLIs anytime inside that chat |
| **Q29** | Undo & History | Automatic visual snapshot on every agent chat edit (`Restore This Version` + `Compare in 3D`) |
| **Q30** | Local vs. Remote | Local-only by default (`127.0.0.1`) + opt-in HTTPS / Tailscale remote mode |
| **Q31** | Studio Themes | **Obsidian Forge** (warm dark charcoal + ember-amber) AND **Neutral Matte Studio** (color-neutral graphite) |
| **Q32** | 3D Stage Look | Clean Product-Studio PBR look by default (soft shadow + realistic materials) + quick `[Wireframe]` and `[X-Ray]` toggles |
| **Q33** | 3D Camera Angles | Interactive 3D ViewCube (top-right) + drag/scroll orbit & zoom |
| **Q34** | Real-World Scale | Numbered cm/mm cutting-mat grid + 1-click `Scale Ref` prop toggle (Hand / Phone / Coffee Mug / Person) |
| **Q35** | Problem Highlights | Glowing red highlight directly on clashing/weak 3D spots + calm top status pill + plain-English "Fix with AI" card |
| **Q36** | 3D Comparison Mode | Side-by-Side Synced 3D (Old on left, New on right, rotating together in lockstep) |
| **Q37** | Internal Inspection | Both smooth **Explode / Assemble** slider AND **Cutaway** cross-section slicer |
| **Q38** | Parts List | Collapsible floating `Parts` button (top-left of 3D view) with Hide/Show eye & Lock icons |
| **Q39** | Live Agent Feedback | Clean step-by-step status checklist in chat + expandable `Details` dropdown |
| **Q40** | Dimension Sliders | Context-only floating card showing 2–4 sliders ONLY when a part is clicked |
| **Q41** | Human 3D Tools | 6 visual guidance tools: Smart Select (Part/Face/Edge), Freehand Pencil Diagram over 3D, Numbered Pins, Area Highlighter, Move Handle, Ruler/Cutaway |
| **Q42** | Multi-Angle Batching | Attach multiple pins & Pencil sketches across views as thumbnail chips in chat and send in one message |
| **Q43** | Dragging Parts | Show glowing **Move Ghost** at drop location + attach to chat so AI cleanly updates cutouts & PCB alignment |
| **Q44** | Materials & Colors | Visual Material Swatch picker on clicked part syncing both 3D finish and physical density/strength/cost |
| **Q45** | Standard Parts Shelf | Shared Verified Parts Library usable both via `+ Add Part` UI popup and via MCP by AI agents |
| **Q46** | External 3D Import | Drag-and-drop `.STEP`, `.STL`, and `.GLB` files as locked reference parts to design around |
| **Q47** | Text & Logos | Surface Emboss / Deboss tool for text, icons, and `.SVG` logos with depth control |
| **Q48** | Human Lock Trade-Offs | Hard block on silent edits + plain-English trade-off card in chat with 1-click choices (`Temporarily Unlock` vs. `Alternative Part`) |
| **Q49** | External Pro Apps | 1-click `Open in...` menu for **FreeCAD**, **Blender**, and **KiCad** |
| **Q50** | Voice Control | Push-to-Talk Mic button in chat bar (local Whisper STT or browser speech API) |
| **Q51** | Providers Setup UI | Live install/login badges + 1-click Install + 1-click Official Sign-In + optional custom API/binary overrides |
| **Q52** | Permission Default | Safe Auto-Work inside active product folder (asks before deletes, system installs, or out-of-project access) |
| **Q53** | Mid-Chat CLI Switch | Automatic Handoff Brief (recent decisions + active params/locks + Hardware CI + latest cutaway PNG) |
| **Q54** | Cross-CLI Audit | 1-click `Second Opinion` button for an alternate CLI to audit renders, clearances, and manufacturability |
| **Q55** | Speed / Effort Control | Clean `[Fast | Balanced | Deep]` pill next to the CLI switcher |
| **Q56** | Self-Fix Retry Limit | Up to 3 automatic self-fix retries before pausing to explain trade-offs clearly |
| **Q57** | Agent Visual Eyes | Auto-render `iso` + `cutaway` on geometry edits + allow agents to capture any custom angles/zooms on demand |
| **Q58** | Personal Design Rules | Plain-English `My Design Rules` page (Global + Per-Project) auto-synced to `claude`, `codex`, and `agy` |
| **Q59** | External Org Protocol | **MCP over Streamable HTTP + stdio** (one clean universal standard locally and remotely) |
| **Q60** | Remote Org Permissions | Scoped API Tokens (`Read-Only`, `Builder`, `Admin`) in `Settings → Access` |
| **Q61** | Electronics Intro Flow | Start with plain-English visual **Block Diagram** approval before generating detailed KiCad schematics |
| **Q62** | Modules vs. Custom PCB | Support **both** Fast Prototype Mode (off-the-shelf dev modules + wiring guide) and Custom PCB Mode (compact KiCad board) with clean upgrade path |
