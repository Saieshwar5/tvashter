# Tvashter — Master Product & Architecture Plan

**Tagline:** *Where humans and AI agents shape real-world physical products together — locally on Linux.*  
**Repository:** https://github.com/Saieshwar5/tvashter  
**Core Stack:** Python + TypeScript + Open-Source Linux Engineering Tools + Pluggable AI CLIs (`claude`, `codex`, `agy`)

---

## 1. Vision & Meaning

Named after **Tvashtar**, the ancient Vedic divine craftsman and shaper of physical forms, **Tvashter** is a local-first Linux studio for designing, verifying, and manufacturing real physical products through tight collaboration between **humans** and **AI CLI agents**.

### The Core Philosophy: "Workshop on Linux, Frontier Brains on Demand"
- **No heavy local LLM GPUs required.** Tvashter does not rebuild an LLM runtime. Instead, it connects seamlessly to **Claude Code CLI (`claude`)**, **OpenAI Codex CLI (`codex`)**, and **Antigravity CLI (`agy`)** using your existing accounts and frontier multimodal models.
- **100% local, open engineering engines.** Every 3D geometry build, collision check, circuit export, 3D print slice, and stress simulation runs natively on your Linux machine with zero proprietary cloud CAD lock-in.
- **Hardware-as-Code + Hands-On Visual Craft.** Every product lives in a normal Git repository of clean, readable parametric files (`params.yaml`, `interfaces.yaml`, Python CAD recipes, KiCad schematics). Humans design visually (dragging sliders, clicking 3D faces, placing real parts, opening Blender/FreeCAD/KiCad anytime), while AI agents read those exact files, inspect rendered photos, and run deterministic physical tests.

---

## 2. How Humans & AI Agents Collaborate (The 5 Toolboxes)

1. **Idea & Sketch Pad**
   - *Human:* Freehand concept sketches, reference photos, plain-English goals (size, weight, budget).
   - *Agent:* Turns rough sketches into editable parametric 3D starting models and generates 3–4 visual variants side by side.
2. **Hands-On 3D Building**
   - *Human:* Push/pull handles, live `params.yaml` sliders, drag-and-drop real parts shelf (M2/M3 screws, heat-set inserts, USB-C ports, batteries, switches), cutaway X-ray slice plane, digital calipers, and one-click "Open in FreeCAD / Blender".
   - *Agent:* Mirrors fasteners, generates mounting standoffs & vent grids, watches live as a "physics spellchecker" catching clearances/collisions, and keeps manual edits clean in code.
3. **Electronics & Inside-Outside Co-Design**
   - *Human:* Visual functional block canvas + interactive PCB component placement + one-click "Open in KiCad".
   - *Agent:* Reads real local PDF datasheets (never guessing pinouts), updates KiCad/`atopile` schematics, exports 3D `pcb.step` directly into the mechanical shell, and keeps buttons/ports aligned between case and board.
4. **Virtual Test Bench (Hardware CI)**
   - *Human:* One-click physical checks (collisions, 3D printability, structural/thermal heatmaps).
   - *Agent:* Diagnoses failures in plain English and proposes concrete, previewable fixes with 3D green/red diffs.
5. **Real-World Workshop Bridge**
   - *Human:* One-click exports (3D print `.3mf`/G-code, CNC `.step`/`.dxf`, PCB Gerber/BOM zips) + physical prototype measurement log after holding the printed part.
   - *Agent:* Learns real machine quirks (e.g., printer hole shrinkage stored in `lab/workshop_profiles.yaml`) and translates feel feedback ("grip feels boxy", "lid snaps too tight") into exact geometry updates.

### Three Collaboration Guardrails
- **Human Lock Pins:** Humans can lock outer surfaces or key dimensions so agents optimize internal mechanics without ruining aesthetic design.
- **3D Suggested Edits:** Agents work in isolated Git worktrees and submit green/red 3D diffs for human Accept / Tweak / Reject.
- **One Shared Source of Truth:** Moving a UI slider and an agent editing code mutate the exact same `params.yaml` / recipe files.

---

## 3. System Architecture (4 Clean Layers)

1. **Layer 1 — Studio Workbench UI (`apps/studio-web`, TypeScript + React + Three.js + xterm.js)**
   - Live auto-reloading 3D assembly viewport with cutaway plane, face-click spatial pins, parameter sliders, 3D visual diff mode, Hardware CI pass/fail strip, and `tmux`-backed embedded terminal tabs for `claude`, `codex`, and `agy`.
2. **Layer 2 — Studio Core Daemon & Unified MCP Hub (`packages/tvashter`, Python + FastAPI + FastMCP)**
   - Watches project files, runs incremental Hardware DAG builds, exposes **ONE curated local MCP server** (10–15 high-level tools instead of 100 noisy primitives), auto-syncs CLI configs (`.mcp.json`, `.codex/config.toml`, `.agents/mcp_config.json`, `AGENTS.md`, `CLAUDE.md`, `SKILL.md`), and manages isolated Git worktrees for multi-agent parallel variants.
3. **Layer 3 — Pluggable AI CLIs & Sandboxed Engineering Workers**
   - **AI CLIs:** `claude`, `codex`, `agy` — both interactive (embedded `tmux` PTY tabs) and headless background runs (parallel variant exploration + cross-agent independent review).
   - **Local Linux Workers (Podman/Docker or Nix):**
     - MCAD: `build123d` / `CadQuery` / `FreeCAD 1.0+`
     - Headless Rendering: `PyVista/VTK` / `Blender` (automatic 6-angle + cutaway PNGs so agents have eyes!)
     - CAM / Slicing: `OrcaSlicer` / `PrusaSlicer` CLI, `FreeCAD CAM`
     - ECAD: `KiCad` (`kicad-cli`), `atopile` / `tscircuit`, `ngspice`, `KiBot`
     - CAE Simulation: `Gmsh` + `CalculiX` / `Elmer` / `OpenFOAM` / `MuJoCo`
     - PLM / BOM: `InvenTree` / `Part-DB` + local SQLite PDF datasheet index
4. **Layer 4 — Canonical Product Repository (Git Monorepo)**
   - Standard layout: `tvashter.yaml`, `specs/` (`requirements.yaml`, `params.yaml`, `interfaces.yaml`), `mech/`, `elec/`, `fw/`, `sim/`, `tests/` (`pytest` Hardware CI), `lab/`, and `.tvashter/` build cache.

---

## 4. Programming Languages

| Role | Language | Why |
|---|---|---|
| Studio Daemon, MCP Server, 3D Recipes, Hardware CI Tests | **Python** | Native API for OpenCascade/`build123d`, FreeCAD, Blender, KiCad, Gmsh, pytest; frontier AI CLIs write Python accurately. |
| Studio Workbench UI, 3D Viewport, Embedded Terminals | **TypeScript (+ React / Three.js / xterm.js)** | Best ecosystem for fast interactive 3D visuals on Linux; easily wrapped in Tauri later. |
| Shared Specs, Parameters, Interfaces & Agent Handbooks | **YAML / JSON / Markdown** | Clean, human- and AI-readable single source of truth. |
| Native Math Engines (Used Under the Hood) | **C / C++ / Rust** | Already inside OpenCascade, KiCad, OrcaSlicer, CalculiX — driven from Python without writing C++. |

---

## 5. Phased Roadmap

### Phase 1 — Core Mechanical Loop + Unified CLI Integration (v0.1, Weeks 1–2)
- Build the `tvashter` Python CLI (`init`, `build`, `render`, `verify`, `sync-agents`, `mcp`, `dev`).
- Canonical product project template (`specs/params.yaml`, `specs/requirements.yaml`, `specs/interfaces.yaml`, parametric 3D assembly, `pytest` Hardware CI checks).
- Deterministic geometry engine with automatic exports (`.step`, `.glb`, `assembly.meta.json` with face/part metadata) + offscreen 6-angle/cutaway PNG renderer.
- Unified local MCP server (`tvashter mcp`) + automatic config generation for **Claude CLI**, **Codex CLI**, and **Antigravity CLI** (`CLAUDE.md`, `AGENTS.md`, `.mcp.json`, `.codex/config.toml`, `.agents/mcp_config.json`, domain `SKILL.md` playbooks).

### Phase 2 — Interactive Visual Studio Workbench UI (v0.2, Weeks 3–4)
- Local web app served by `tvashter dev` (React + TypeScript + Three.js + WebSocket live reload).
- Live 3D assembly viewer with cutaway slider, face/part click-to-pin (`pin_XXX.json` + camera snapshot), and live `params.yaml` sliders.
- Bottom Hardware CI pass/fail dashboard + right-hand `tmux`-backed `xterm.js` terminal tabs for `claude`, `codex`, and `agy` with one-click **"Send Pin to Agent"**.

### Phase 3 — Mechatronics Co-Design & Printability (v0.3, Month 2)
- Integrate **OrcaSlicer CLI** worker (print time, overhang warnings, support volume %).
- Integrate **KiCad (`kicad-cli`) + `atopile` + `KiBot`** worker exporting `elec/out/pcb.step` directly into mechanical collision checks.
- Local SQLite FTS5 PDF datasheet search (`tvashter_datasheet_search`) + verified standard hardware library (M2/M3 fasteners, heat-set inserts, USB-C, batteries).

### Phase 4 — Parallel Variants, Physics & Real Workshop Loop (v0.4+, Month 3+)
- Git Worktree multi-agent variant exploration + 3D green/red visual diff viewer.
- **Gmsh + CalculiX** structural/thermal FEA worker + **Blender** headless CMF renders + **InvenTree** BOM sync.
- Physical prototype build log & machine calibration (`lab/workshop_profiles.yaml`) + optional **Tauri** native Linux desktop packaging.
