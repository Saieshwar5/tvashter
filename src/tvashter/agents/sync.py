"""Auto-sync shared instructions, MCP configs, and skills across Claude, Codex, and Antigravity CLIs."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from ..registry import get_design_rules
from ..yaml_io import load_yaml_file


def _resolve_tvashter_command() -> tuple[str, list[str]]:
    """Return an executable command and args for invoking ``tvashter mcp`` reliably."""
    exe = shutil.which("tvashter")
    if exe:
        return exe, ["mcp"]
    return sys.executable, ["-m", "tvashter.cli", "mcp"]


def _build_handbook(project_name: str, rules: dict[str, list[str]]) -> str:
    global_block = "\n".join(f"- {r}" for r in rules.get("global", [])) or "- (None)"
    proj_block = "\n".join(f"- {r}" for r in rules.get("project", [])) or "- (None)"
    return f"""# {project_name} — Tvashter Product Engineering Handbook

This repository is a **Tvashter** physical product workspace shared between humans and AI CLI agents (**Claude CLI**, **Codex CLI**, and **Antigravity CLI**).

## Communication Style (Creative Co-Founder)
- Speak in plain, clear language and explain physical trade-offs simply without unnecessary jargon.
- Always respect `locked_by_human: true` parameters; if a request conflicts with a locked dimension, explain the exact trade-off and offer 1-click alternatives.

## Single Source of Truth
- `specs/requirements.yaml` — Hard product constraints (size limits, mass budget, minimum wall thickness, clearances).
- `specs/params.yaml` — Shared parametric dimensions and **Human Lock** flags (`locked_by_human: true`).
- `specs/interfaces.yaml` — Mechanical ↔ Electrical contract (PCB outline, USB-C port position, mounting holes).
- `mech/assembly.py` — Parametric 3D assembly script.
- `lab/workshop_profiles.yaml` — Real-world machine tolerances (online fabs & printer shrinkage offsets).

## My Design Rules (Global)
{global_block}

## My Design Rules (This Project)
{proj_block}

## Mandatory Engineering Loop (Closed-Loop Verification)
1. Call `tvashter_status` and `tvashter_get_pins` first to see active human 3D pins, Pencil sketches, and failing checks.
2. **Never modify parameters marked `locked_by_human: true`** without explicit human approval.
3. After any edit, run `tvashter_build`, `tvashter_verify`, and `tvashter_render` (up to 3 self-fix retries if a check fails).
4. **Always inspect the rendered PNGs** (`.tvashter/renders/iso.png` and `.tvashter/renders/cutaway.png`) before claiming a design change is complete.
5. Never invent off-the-shelf component dimensions or pinouts from memory — verify against the Parts Library or `elec/datasheets/`.
"""


def _build_skill_md() -> str:
    return """---
name: tvashter-studio
description: Design, build, visually inspect, and verify physical products inside a Tvashter workspace using deterministic Hardware CI and MCP tools.
---

# Tvashter Physical Product Engineering Skill

Use this workflow whenever modifying physical geometry, dimensions, clearances, or mechanical-electrical interfaces:

1. **Read Human Intent First**
   - Call `tvashter_status()` and `tvashter_get_pins()` to see open spatial comments pinned in the 3D Studio UI.
   - Check which parameters in `specs/params.yaml` are locked (`locked_by_human: true`). Never change locked parameters unless the human explicitly unlocks them.

2. **Make Parametric Edits Cleanly**
   - Prefer updating named parameters via `tvashter_update_params(...)` or editing `mech/assembly.py` rather than hardcoding magic numbers.
   - Keep `specs/interfaces.yaml` synchronized whenever PCB or port positions change.

3. **Close the Physical Verification Loop**
   - Run `tvashter_build()` to regenerate `.tvashter/build/assembly.glb`, `enclosure.stl`, and `assembly.meta.json`.
   - Run `tvashter_verify()` and ensure **0 collisions**, **lid clearance >= requirement**, **wall strength**, **mass budget**, and **envelope budget** all report `PASS`.
   - Run `tvashter_render()` and visually inspect `.tvashter/renders/iso.png` and `.tvashter/renders/cutaway.png`.

4. **Resolve & Report**
   - When a human 3D pin is addressed and all checks pass, call `tvashter_resolve_pin(pin_id, note)` with exact before/after measurements.
"""


def sync_agent_configs(project_root: Path) -> dict[str, list[str]]:
    """Generate and synchronize rules, MCP registrations, and skills for all 3 CLIs."""
    manifest = load_yaml_file(project_root / "tvashter.yaml")
    project_name = str(manifest.get("project", {}).get("name", project_root.name))

    rules = get_design_rules(project_root)
    handbook = _build_handbook(project_name, rules)
    skill_md = _build_skill_md()
    cmd, args = _resolve_tvashter_command()
    mcp_args = [*args, "--root", str(project_root.resolve())]

    written: dict[str, list[str]] = {"claude": [], "codex": [], "antigravity": []}

    # 1. Shared + Claude Code CLI (`CLAUDE.md`, `.mcp.json`, `.claude/skills/...`)
    claude_md = project_root / "CLAUDE.md"
    claude_md.write_text(handbook, encoding="utf-8")

    mcp_json_path = project_root / ".mcp.json"
    mcp_payload = {
        "mcpServers": {
            "tvashter": {
                "command": cmd,
                "args": mcp_args,
            }
        }
    }
    mcp_json_path.write_text(json.dumps(mcp_payload, indent=2) + "\n", encoding="utf-8")

    claude_skill = project_root / ".claude" / "skills" / "tvashter-studio" / "SKILL.md"
    claude_skill.parent.mkdir(parents=True, exist_ok=True)
    claude_skill.write_text(skill_md, encoding="utf-8")
    written["claude"] = [
        str(p.relative_to(project_root)) for p in (claude_md, mcp_json_path, claude_skill)
    ]

    # 2. OpenAI Codex CLI (`AGENTS.md`, `.codex/config.toml`, `.codex/skills/...`)
    agents_md = project_root / "AGENTS.md"
    agents_md.write_text(handbook, encoding="utf-8")

    codex_cfg = project_root / ".codex" / "config.toml"
    codex_cfg.parent.mkdir(parents=True, exist_ok=True)
    args_toml = ", ".join(json.dumps(a) for a in mcp_args)
    codex_cfg.write_text(
        "# Auto-generated by `tvashter sync-agents`\n"
        "[mcp_servers.tvashter]\n"
        f"command = {json.dumps(cmd)}\n"
        f"args = [{args_toml}]\n",
        encoding="utf-8",
    )

    codex_skill = project_root / ".codex" / "skills" / "tvashter-studio" / "SKILL.md"
    codex_skill.parent.mkdir(parents=True, exist_ok=True)
    codex_skill.write_text(skill_md, encoding="utf-8")
    written["codex"] = [
        str(p.relative_to(project_root)) for p in (agents_md, codex_cfg, codex_skill)
    ]

    # 3. Antigravity CLI (`GEMINI.md`, `.agents/mcp_config.json`, `.agents/skills/...`)
    gemini_md = project_root / "GEMINI.md"
    gemini_md.write_text(handbook, encoding="utf-8")

    agy_mcp = project_root / ".agents" / "mcp_config.json"
    agy_mcp.parent.mkdir(parents=True, exist_ok=True)
    agy_mcp.write_text(json.dumps(mcp_payload, indent=2) + "\n", encoding="utf-8")

    agy_skill = project_root / ".agents" / "skills" / "tvashter-studio" / "SKILL.md"
    agy_skill.parent.mkdir(parents=True, exist_ok=True)
    agy_skill.write_text(skill_md, encoding="utf-8")
    written["antigravity"] = [
        str(p.relative_to(project_root)) for p in (gemini_md, agy_mcp, agy_skill)
    ]

    return written
