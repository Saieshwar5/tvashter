# Tvashter

> **Where humans and AI agents shape real-world physical products together — locally on Linux.**

Named after **Tvashtar**, the ancient Vedic divine craftsman and shaper of physical forms, **Tvashter** is a local-first Linux product design & engineering studio built to work seamlessly with your favorite AI CLI agents:

- **Claude Code CLI (`claude`)**
- **OpenAI Codex CLI (`codex`)**
- **Antigravity CLI (`agy`)**

No heavy local LLM GPUs required: your Linux laptop runs the fast, deterministic physical engineering workshop (parametric 3D builds, collision & clearance checks, multi-angle photo rendering, STL/GLB export, and the visual 3D studio), while `claude`, `codex`, and `agy` plug in as frontier-grade engineering teammates through one shared **MCP (Model Context Protocol)** tool bridge.

---

## Why Tvashter?

Normal AI chat fails at physical products because AI is sculpting blindfolded. Tvashter closes the loop:

1. **Product-as-Code + Hands-On Controls:** Every product is a clean Git repository (`specs/params.yaml`, `specs/requirements.yaml`, `specs/interfaces.yaml`, `mech/`, `tests/`). Drag sliders or drop 3D pins in the visual Studio UI, or let an agent edit the exact same files.
2. **Eyes for Your Agents:** Every build renders crisp multi-angle and cutaway PNG previews (`iso.png`, `front.png`, `top.png`, `cutaway.png`) so vision-capable CLIs literally *see* what they built.
3. **Deterministic Hardware CI:** Real millimeter math checks part collisions, inner clearances, wall thickness, envelope size, mass budget, and USB-C port alignment before you ever touch a 3D printer.
4. **Human Lock Guardrails:** Lock any dimension (`locked_by_human: true`) in the UI or YAML so AI agents optimize internals without ruining the outer shape you chose.
5. **One Unified MCP Bridge:** `tvashter sync-agents` wires `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.mcp.json`, `.codex/config.toml`, `.agents/mcp_config.json`, and domain `SKILL.md` playbooks automatically.

---

## Quickstart (Linux)

```bash
# 1. Install in editable mode
pip install -e .

# 2. Scaffold a new physical product workspace
tvashter init ./my-smart-monitor --name "Smart Air Monitor"
cd ./my-smart-monitor

# 3. Build 3D assembly (.glb + .stl + semantic metadata), render agent preview PNGs, and run Hardware CI
tvashter build
tvashter render
tvashter verify

# 4. Launch the interactive local 3D Studio Workbench
tvashter dev --port 7421
```

Now launch **any** of your AI CLIs inside `./my-smart-monitor`:

```bash
claude    # reads CLAUDE.md + .mcp.json + .claude/skills/
codex     # reads AGENTS.md + .codex/config.toml + .codex/skills/
agy       # reads AGENTS.md + .agents/mcp_config.json + .agents/skills/
```

All three agents immediately have access to the exact same `tvashter_*` MCP tools:
- `tvashter_status` — inspect project state, parameters, latest checks, and open 3D pins
- `tvashter_build` — rebuild 3D `.glb`, `.stl`, and `assembly.meta.json`
- `tvashter_verify` — run deterministic physical checks (collisions, clearance, wall strength, mass, envelope, port alignment)
- `tvashter_render` — render `iso`, `front`, `top`, and `cutaway` PNG previews
- `tvashter_measure` — measure exact millimeter gap or overlap volume between any two parts
- `tvashter_get_pins` / `tvashter_resolve_pin` — read and resolve 3D spatial comments dropped by humans
- `tvashter_update_params` — update unlocked parameters (automatically blocks edits to human-locked dimensions!)

---

## CLI Commands

| Command | What It Does |
|---|---|
| `tvashter init <dir>` | Creates a new product workspace + syncs Claude, Codex & Antigravity configs |
| `tvashter build` | Compiles parametric assembly to `.glb`, `.stl`, and `assembly.meta.json` |
| `tvashter verify` | Runs deterministic Hardware CI checks (exits non-zero on failure) |
| `tvashter render` | Renders 4-angle + cutaway PNG previews into `.tvashter/renders/` |
| `tvashter measure <a_id> <b_id>` | Measures exact clearance or collision overlap between two parts |
| `tvashter pin add|list|resolve` | Creates and manages spatial 3D review pins |
| `tvashter variant create|list|remove` | Creates isolated Git worktrees for parallel multi-agent exploration |
| `tvashter sync-agents` | Re-syncs configs, MCP server paths, and skills for `claude`, `codex`, and `agy` |
| `tvashter mcp` | Runs the unified JSON-RPC 2.0 stdio MCP server |
| `tvashter dev` | Starts the local Studio Workbench server & interactive 3D web UI |

---

## Documentation

- [Architecture Plan](docs/ARCHITECTURE.md)
- [v0.1 Implementation Blueprint & Roadmap](docs/ROADMAP.md)

## Running Tests

```bash
pytest
```

## License

Apache-2.0 — see [LICENSE](LICENSE).
