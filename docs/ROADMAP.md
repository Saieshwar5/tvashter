# Tvashter v0.1 — Technical Implementation Blueprint

**Goal:** Ship a working, testable, Linux-first v0.1 of **Tvashter** in `https://github.com/Saieshwar5/tvashter` that immediately works with **Claude CLI (`claude`)**, **Codex CLI (`codex`)**, and **Antigravity CLI (`agy`)**, complete with a live local Studio UI, real parametric 3D assembly building, deterministic physical verification tests, and a unified MCP tool server.

---

## 1. Repository Layout (`Saieshwar5/tvashter`)

```text
tvashter/
├── README.md                         # Plain-English overview, quickstart, architecture
├── LICENSE                           # Apache-2.0
├── pyproject.toml                    # Python package `tvashter` + CLI entry point
├── docs/
│   ├── ARCHITECTURE.md               # Master architecture & design principles
│   └── ROADMAP.md                    # 4-phase milestone roadmap
├── src/tvashter/
│   ├── __init__.py
│   ├── cli.py                        # `tvashter init|build|verify|render|sync-agents|mcp|dev|pin`
│   ├── schema.py                     # Pydantic/dataclass models for manifest, params, interfaces, pins
│   ├── workspace.py                  # Project discovery, initialization, template scaffolding
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── geometry.py               # Parametric assembly builder (build123d/CadQuery + pure-Python fallback)
│   │   ├── exporters.py              # Exports GLB/OBJ/STEP + semantic `assembly.meta.json`
│   │   ├── renderer.py               # Offscreen multi-angle + cutaway PNG snapshots (agent eyes!)
│   │   └── verifier.py               # Deterministic Hardware CI checks (collisions, clearance, wall, mass, envelope)
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── sync.py                   # Auto-syncs CLAUDE.md, AGENTS.md, .mcp.json, .codex/config.toml, .agents/
│   │   └── worktree.py               # Safe Git worktree isolation for parallel multi-agent variants
│   ├── mcp_server.py                 # Unified local MCP server exposing clean studio tools (stdio + HTTP)
│   └── server.py                     # Local FastAPI Studio Daemon + WebSocket live reload + built-in Web UI
├── web/
│   └── index.html                    # Clean self-contained interactive 3D Studio Workbench UI served by `tvashter dev`
├── templates/
│   └── smart-enclosure/              # Starter physical product template (case + PCB + battery + USB-C)
└── tests/
    ├── test_workspace.py             # Tests `tvashter init` & config sync for Claude/Codex/Antigravity
    ├── test_engine.py                # Tests build, collision detection, clearance checks, PNG render, GLB export
    └── test_mcp_and_api.py           # Tests MCP tool calls & local Studio HTTP/WebSocket API
```

---

## 2. Unified MCP Tool Surface (Shared by Claude, Codex & Antigravity)

Every CLI connects to ONE local MCP endpoint (`tvashter mcp`) and gets these crisp, token-efficient tools:

1. `tvashter_status` — Returns project metadata, git branch, active parameters, latest verification pass/fail summary, and open human 3D pins.
2. `tvashter_build` — Compiles the parametric assembly from `specs/params.yaml`, `specs/interfaces.yaml`, and `mech/`, exporting mesh/STEP + `assembly.meta.json`.
3. `tvashter_verify` — Runs deterministic physical checks (part-to-part collision overlap in mm³, inner clearance, min wall thickness, bounding box envelope, mass budget) and returns structured failures with exact coordinates.
4. `tvashter_render` — Renders multi-angle (`iso`, `front`, `top`, `cutaway`) PNG previews into `.tvashter/renders/` so vision-enabled CLIs can inspect geometry visually.
5. `tvashter_measure` — Measures exact distance, clearance, overlap volume, bounding box, and mass for any named part or pair of parts.
6. `tvashter_get_pins` — Reads active human spatial pins dropped in the 3D Studio UI (part ID, semantic tag, clicked XYZ point, human note, and camera snapshot path).
7. `tvashter_update_params` — Safely updates unlocked parameters in `specs/params.yaml` (rejecting edits to human-locked parameters!), triggers rebuild + verification, and returns the new pass/fail state.

---

## 3. CLI Agent Auto-Wiring (`tvashter sync-agents`)

Running `tvashter init` or `tvashter sync-agents` inside any product project automatically configures all three supported CLIs from one canonical source:

| CLI Agent | Instructions File | MCP Config | Domain Skills |
|---|---|---|---|
| **Claude Code (`claude`)** | `CLAUDE.md` | `.mcp.json` | `.claude/skills/` |
| **OpenAI Codex (`codex`)** | `AGENTS.md` | `.codex/config.toml` | `.codex/skills/` |
| **Antigravity (`agy`)** | `AGENTS.md` + `GEMINI.md` | `.agents/mcp_config.json` | `.agents/skills/` |

---

## 4. Human Lock Guardrails (`specs/params.yaml`)

Each parameter supports bounds and a human ownership lock:

```yaml
parameters:
  case_width_mm:
    value: 74.0
    min: 50.0
    max: 120.0
    locked_by_human: true     # Agents cannot change width without human approval
  case_height_mm:
    value: 24.0
    min: 14.0
    max: 45.0
    locked_by_human: false    # Agents may adjust height to resolve battery clearance
```

---

## 5. Verification Strategy for v0.1

- Unit & integration `pytest` suite covering workspace scaffolding, multi-CLI config generation, collision/clearance verification (both failing and passing cases), PNG preview rendering, GLB export, human-lock enforcement, MCP tools, and FastAPI endpoints.
- End-to-end smoke test: scaffold a fresh product project, swap battery from `lipo` to `18650`, verify collision check catches exact mm overlap, update unlocked height parameter, rebuild, render PNGs, and confirm all Hardware CI checks pass.
