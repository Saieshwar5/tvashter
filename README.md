# Tvashter — AI-First Physical Product Engineering Studio (v1.0)

**Tvashter** (*named after the Vedic celestial smith & master engineer*) is a **local-first Linux studio & autonomous hardware engineering engine** where humans and frontier AI CLI agents — **Claude Code CLI (`claude`)**, **OpenAI Codex CLI (`codex`)**, and **Antigravity CLI (`agy`)** — collaborate to design, verify, simulate, and manufacture physical products.

- **No local LLM downloads required.** Connects directly to your installed frontier CLIs with a T3-Code-style Provider Control Plane.
- **Engine-First Architecture.** Use the clean 3-panel Studio UI interactively, or connect an external AI Organization Control System over authenticated **Streamable HTTP MCP (`/mcp`)** with scoped tokens (`Read-Only`, `Builder`, `Admin`) and composable hardware dossier delivery.
- **Universal 5-Domain Core.** Ships with zero-collision parametric templates & verified parts across **Smart IoT / Electronics**, **Consumer Industrial Design**, **3D-Printed Mechanical / Drones**, **Robotics & Moving Machines**, and **Precision CNC Metal**.

---

## Key Capabilities

| Layer | What Tvashter Does |
|---|---|
| **3-Panel Studio UI** | Clean collapsible **Projects** rail + **1 Continuous Chat** (swappable Left/Right) + **Live 3D Workspace** (starts empty on `+ New Project`). **Obsidian Forge** & **Neutral Matte Studio** themes, metric (`mm`) + optional inch (`in`) toggle, 3D ViewCube, numbered grid, 1-click Scale Ref (`Hand`/`Phone`/`Mug`/`Person`), Side-by-Side Synced 3D Compare & 1-click Version Restore. |
| **6 Human Visual Guidance Tools** | **Smart Select**, **Freehand Pencil Overlay** (composite PNG vision), **Numbered Multi-Angle Pins**, **Area Highlighter**, **Move Ghost**, and **Ruler / Measure** — batched cleanly into Chat chips. |
| **Provider Control Plane** | Unified setup & live detection for `claude`, `codex`, `agy` + `[Fast \| Balanced \| Deep]` effort tiers, automatic Handoff Briefs, Global + Project **My Design Rules** synced to `CLAUDE.md`/`AGENTS.md`/`GEMINI.md`, and cross-agent **Second Opinion** audits. |
| **CAD, Importers, Parts & DFM** | Smooth triangulation for rounded boxes, cylinders, hollow tubes, cones; valid **ISO 10303-21 AP214 `.STEP`**, `.STL`, `.GLB` export; ASCII/Binary `.STL`, `.OBJ`, `.STEP` external importers; **28-Part Verified Hardware Library**; Manufacturing & Slicer DFM (`DEFAULT_FDM`, `JLCPCB_SLA`, `JLCPCB_MJF`, `PCBWAY_FDM`, `XOMETRY_CNC_3AXIS`). |
| **ECAD, Datasheets & Firmware** | Plain-English Block Diagrams (**Fast Prototype** + **Custom PCB** modes), synchronized **KiCad 8/9** `.kicad_sch` / `.kicad_pcb`, **JLCPCB/PCBWay Factory Pack** (`bom_jlcpcb.csv`, `cpl_jlcpcb.csv`, Gerbers), deterministic ERC/DRC catching 5V→3.3V & USB-C 5.1kΩ CC faults, **SQLite FTS5** datasheet search, battery runtime calculator, and synced `pin_map.h` firmware. |
| **Physics Simulation & Costed BOM** | Clamped-plate **Structural FEA + Blue-to-Red Stress Heatmap PNG**, **Thermal Enclosure Resistance Network + Thermal Heatmap PNG**, **3D Center-of-Mass / Tipping Stability & Swept Kinematics**, **Blender 4.x Studio Script + 1280×720 Hero Render**, **Qty 1 / 10 / 100 / 1000 Costed BOM + InvenTree JSON**, and digital caliper workshop calibration. |
| **AI Organization Service (`/mcp`)** | Authenticated **Streamable HTTP MCP (`/mcp`)** with SHA-256 hashed scoped tokens (`read_only`, `builder`, `admin`), immutable audit log, SQLite **3-Mode Autonomy Gate Engine** (`co_pilot`, `milestone_gates`, `full_auto` with 3-retry cap), and **Composable Delivery Manifest API** (`tvashter_deliver`). |

---

## Quick Start (Arch Linux / Ubuntu / Fedora)

```bash
# 1. Check installed frontier CLIs & Linux engineering tools
PYTHONPATH=src python3 -m tvashter doctor

# 2. Initialize a new workspace (smart-enclosure | desk-lamp | mini-drone-frame | robot-arm-link | cnc-bracket | --empty)
PYTHONPATH=src python3 -m tvashter init ./my-product --name "Air Monitor Pro"

# 3. Build CAD (GLB, STL, STEP), run Hardware CI & Physics Simulations, and generate Multi-Tier BOM
PYTHONPATH=src python3 -m tvashter build --root ./my-product
PYTHONPATH=src python3 -m tvashter verify --root ./my-product
PYTHONPATH=src python3 -m tvashter simulate --root ./my-product
PYTHONPATH=src python3 -m tvashter bom --root ./my-product

# 4. Launch the Local 3-Panel Studio & Streamable HTTP MCP Daemon
PYTHONPATH=src python3 -m tvashter dev --root ./my-product --port 7421

# 5. Run the Full 3-Product, 4-Agent AI Organization Simulation
PYTHONPATH=src python3 scripts/simulate_org_pipeline.py
```

## Containers & Native Desktop
- **Rootless Container Sandbox:** `containers/Dockerfile.worker` + `containers/compose.yaml` (Podman / Docker).
- **Native Linux Desktop Shell:** `desktop/` (Tauri v2 wrapper targeting Arch/Linux AppImage & `.deb`).

## Architecture & Master Docs
- [`docs/PRODUCT_VISION.md`](docs/PRODUCT_VISION.md)
- [`docs/UX_SPEC.md`](docs/UX_SPEC.md)
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- [`docs/ROADMAP.md`](docs/ROADMAP.md)
