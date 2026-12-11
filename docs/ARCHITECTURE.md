# 03 — Tvashter: Complete System & Engine Architecture

**Core Principle:** **Engine-First, Headless-Capable, Local-First Linux Architecture.**  
The Studio UI is simply one client of the core `tvashterd` engine—meaning the exact same physical design, verification, rendering, and delivery pipelines power:
1. Your local Linux Studio Desktop/Web App today.
2. Pluggable local AI CLIs (**Claude CLI**, **Codex CLI**, **Antigravity CLI**) over **stdio MCP**.
3. External AI agents and your future **AI Organization Control System** over **Streamable HTTP MCP** with scoped access tokens.

---

## 1. High-Level System Architecture

```text
+---------------------------------------------------------------------------------+
|                         CLIENTS & EXTERNAL CALLERS                              |
|                                                                                 |
|  [ Tvashter Local Web UI / Tauri Desktop ]    [ External AI Org Control System ]|
|  (React + TypeScript + Three.js + WS)         (PM / Supply Chain / Marketing)   |
+---------------------+-------------------------------------------+---------------+
                      | Local HTTP + WebSocket (127.0.0.1)        | Opt-in HTTPS
                      |                                           | Streamable MCP
                      v                                           v
+---------------------------------------------------------------------------------+
|                      TVASHTER CORE ENGINE (`tvashterd`)                         |
|                       Python 3.12 + FastAPI + asyncio                           |
|                                                                                 |
|  1. Project & Git Manager       Multi-project registry, auto snapshots, worktrees
|  2. Hardware Build DAG          Incremental cross-domain rebuilds (ECAD -> MCAD) |
|  3. Unified MCP Gateway         ONE curated tool surface (stdio + Streamable HTTP)
|  4. CLI Harness Controller      T3-Code-style provider detection, install, login,|
|                                 handoff briefs, Safe Auto-Work, effort tiers     |
|  5. Job & Autonomy Engine       Co-Pilot / Milestone Gates / Full Auto state     |
|  6. Scoped Auth & Audit         Read-Only / Builder / Admin API tokens           |
|  7. Composable Delivery API     Packs full bundle OR any custom requested subset |
+-----------+---------------------------------------------------------+-----------+
            |                                                         |
            | stdio MCP + Skills + Handoff Briefs                     | Hybrid Runner
            v                                                         v
+-----------------------------+                         +-------------------------+
|   PLUGGABLE FRONTIER CLIs   |                         |  LINUX HARDWARE WORKERS |
|  (User's own subscriptions) |                         |  (Native Arch/uv OR     |
|                             |                         |   Podman/Docker images) |
|  - Claude Code (`claude`)   |                         |  - MCAD: build123d /    |
|  - OpenAI Codex (`codex`)   |                         |    CadQuery / FreeCAD   |
|  - Antigravity (`agy`)      |                         |  - ECAD: KiCad / atopile|
|                             |                         |    KiBot / ngspice      |
|  Auto-synced configs, rules,|                         |  - CAM: OrcaSlicer CLI  |
|  design preferences & skills|                         |  - CAE: Gmsh / CalculiX |
|                             |                         |    Elmer / OpenFOAM     |
|                             |                         |  - Render: VTK / Blender|
|                             |                         |  - Data: SQLite FTS5    |
|                             |                         |    Datasheets + InvenTree
+-----------------------------+                         +-------------------------+
```

---

## 2. Technology Stack (Only 2 Main Languages to Build Tvashter)

| Layer | Language & Key Libraries | Rationale |
|---|---|---|
| **Core Engine (`tvashterd`), MCP Gateway, CAD Recipes & Hardware CI** | **Python 3.12** (`FastAPI`, `uvicorn`, `watchfiles`, `pytest`, `Pillow`, `sqlite3`, `build123d`) | Native scripting language for OpenCascade, FreeCAD, KiCad, Blender, Gmsh; frontier AI CLIs write Python with top accuracy. |
| **Studio Frontend UI** | **TypeScript + React + Three.js** (`@react-three/fiber` + `xterm.js`), wrapped later in **Tauri** | Lightweight, high-FPS interactive 3D PBR shading, raycast face picking, freehand drawing overlay, zero Electron RAM bloat. |
| **Shared Product Contracts** | **YAML + JSON + Markdown** | Plain-text, Git-diffable truth (`tvashter.yaml`, `params.yaml`, `requirements.yaml`, `interfaces.yaml`). Always **metric (`mm`, `g`, `°C`) internally**. |
| **Heavy Underlying Solvers** | **C / C++ / Rust** *(used via CLI/Python, never written manually)* | Raw native speed from OpenCascade, KiCad, OrcaSlicer, CalculiX, OpenFOAM, and Blender. |

---

## 3. Canonical Product Repository Schema (Git-Backed Truth)

Every product built in Tvashter is a standalone local Git repository synced cleanly to GitHub:

```text
my-product/
├── tvashter.yaml                 # Project manifest, active domain workers, autonomy defaults
├── AGENTS.md / CLAUDE.md / GEMINI.md   # Auto-synced handbook + user's global & project Design Rules
├── .mcp.json / .codex/config.toml / .agents/mcp_config.json  # Auto-wired to local Tvashter MCP
├── specs/
│   ├── requirements.yaml         # Envelope limits, mass budget, min wall, clearance, target cost
│   ├── params.yaml               # Shared named parameters + min/max bounds + locked_by_human flags
│   └── interfaces.yaml           # Mechanical <-> Electrical contract (PCB outline, holes, port XYZ)
├── mech/
│   ├── assembly.py               # Parametric B-rep recipe (build123d / CadQuery / custom parts)
│   └── imports/                  # Drag-and-dropped vendor .STEP / .STL / .GLB reference models
├── elec/
│   ├── block_diagram.yaml        # Plain-English approved system block map
│   ├── main.ato / kicad/         # atopile & KiCad schematic/PCB files (plain-text S-expressions)
│   └── datasheets/               # Local PDF datasheets indexed into SQLite FTS5
├── fw/                           # Embedded MCU firmware (ESP32 / RP2040 / STM32) sharing pin map
├── sim/                          # Gmsh + CalculiX / Elmer / OpenFOAM simulation definitions
├── tests/
│   └── test_hardware_ci.py       # Deterministic pytest physical verification suite
├── lab/
│   └── workshop_profiles.yaml    # Online fab tolerances (JLCPCB/PCBWay/SLA/SLS/CNC) & printer offsets
└── .tvashter/                    # Local gitignored cache: build/ (.glb/.stl/.step/meta.json),
                                  # renders/ (.png), pins/ (.json + snapshots), worktrees/, state.db
```

---

## 4. Unified MCP Tool Surface (`stdio` + `Streamable HTTP`)

Instead of exposing 100 noisy low-level CAD functions (which waste 40K+ tokens per turn), Tvashter exposes **one lean, high-leverage MCP tool catalog** shared by local CLIs and remote AI Organization agents:

| Tool | Role | Scope Required |
|---|---|---|
| `tvashter_status` | Project summary, params/locks, latest Hardware CI, open pins, available artifacts | `Read-Only` |
| `tvashter_get_pins` | Reads numbered human pins, Pencil-annotated screenshots, Move Ghosts & 3D coordinates | `Read-Only` |
| `tvashter_measure` | Exact millimeter clearance, wall thickness, bounding box, mass, or collision volume | `Read-Only` |
| `tvashter_library_search` | Searches Verified Parts Library (`.STEP` components) & local SQLite PDF datasheets | `Read-Only` |
| `tvashter_deliver` | Composable delivery packager — exports full bundle OR any custom artifact list requested | `Read-Only` |
| `tvashter_build` | Runs incremental Hardware DAG (ECAD → `pcb.step` → MCAD → `.STEP`/`.GLB`/`.STL`/`meta.json`) | `Builder` |
| `tvashter_verify` | Runs deterministic Hardware CI (collisions, clearances, wall strength, OrcaSlicer, ERC/DRC) | `Builder` |
| `tvashter_render` | Captures `iso`, `cutaway`, `front`, `top`, or any custom camera angle/zoom PNG for agent eyes | `Builder` |
| `tvashter_simulate` | Runs bounded structural (`CalculiX`) or thermal (`Elmer`/`OpenFOAM`) check + heatmap render | `Builder` |
| `tvashter_update_params` | Edits unlocked parameters in `params.yaml` (hard-blocks `locked_by_human: true`!) | `Builder` |
| `tvashter_resolve_pin` | Marks human spatial pin resolved with verified before/after metrics | `Builder` |
| `tvashter_manage_locks` | Unlocks/locks human parameters or adjusts autonomy approval gates | `Admin` |

---

## 5. Multi-CLI Orchestration & Safety Design

### T3-Code-Style Provider Harness (`Settings → Providers`)
- Auto-detects `claude`, `codex`, and `agy` on `$PATH` (or custom configured binary path) and checks live sign-in status.
- Supports **1-click Install** and **1-click Official Sign-In** without manual terminal config hacking.
- Maps the UI's simple **`[Fast | Balanced | Deep]`** effort selector cleanly to each CLI's native model/reasoning flags.
- **Automatic Handoff Brief:** When the user switches CLIs inside a project's single continuous chat, `tvashterd` generates a concise handoff packet (recent design decisions + active params/locks + latest Hardware CI + latest cutaway render PNG) so the newly active CLI resumes seamlessly.
- **Self-Fix Loop:** Agents automatically iterate up to **3 retries** (`build → verify → inspect render → fix`) before pausing to present a clear plain-English trade-off card to the user.
- **Second Opinion Audit:** 1-click invocation of an alternate CLI in read-only audit mode to critique geometry, clearances, ergonomics, and manufacturability.

### Hybrid Linux Execution & Sandboxing (Arch-First, Universal Linux)
- **Local Laptop Mode:** Runs fast native Arch/Linux binaries (`freecad`, `kicad-cli`, `orca-slicer`, `blender`, `gmsh`, `ccx`) and `uv`-isolated Python (`build123d`) directly inside the active project folder (or isolated Git worktree) with strict path checks and execution timeouts. `tvashter doctor` reports installed/missing optional workers cleanly.
- **Remote / AI Organization Mode:** Runs behind opt-in HTTPS / Tailscale with **scoped Bearer API tokens** (`Read-Only`, `Builder`, `Admin`), multi-project concurrency, and full **rootless Podman/Docker container isolation** per engineering worker job.
- **3 Autonomy Modes per Task:** `Co-Pilot` (hands-on), `Milestone Gates` (pause/approve at Concept → Fit → Export), and `Full Auto` (run end-to-end until all Hardware CI tests pass).
