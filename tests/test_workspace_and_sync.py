"""Tests for workspace initialization, multi-CLI sync, and Human Lock guardrails."""

import json
from pathlib import Path

import pytest

from tvashter.workspace import find_project_root, init_project, set_param_lock, update_params


def test_init_scaffolds_workspace_and_all_three_clis(tmp_path: Path) -> None:
    proj = tmp_path / "air-monitor"
    res = init_project(proj, name="Air Monitor")

    assert res["project_name"] == "Air Monitor"
    assert find_project_root(proj / "mech") == proj.resolve()

    # Core specs
    assert (proj / "tvashter.yaml").exists()
    assert (proj / "specs" / "params.yaml").exists()
    assert (proj / "specs" / "requirements.yaml").exists()
    assert (proj / "specs" / "interfaces.yaml").exists()
    assert (proj / "mech" / "assembly.py").exists()

    # Claude CLI config
    assert (proj / "CLAUDE.md").exists()
    assert (proj / ".claude" / "skills" / "tvashter-studio" / "SKILL.md").exists()
    claude_mcp = json.loads((proj / ".mcp.json").read_text(encoding="utf-8"))
    assert "tvashter" in claude_mcp["mcpServers"]

    # Codex CLI config
    assert (proj / "AGENTS.md").exists()
    assert (proj / ".codex" / "skills" / "tvashter-studio" / "SKILL.md").exists()
    codex_toml = (proj / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert "[mcp_servers.tvashter]" in codex_toml

    # Antigravity CLI config
    assert (proj / "GEMINI.md").exists()
    assert (proj / ".agents" / "skills" / "tvashter-studio" / "SKILL.md").exists()
    agy_mcp = json.loads((proj / ".agents" / "mcp_config.json").read_text(encoding="utf-8"))
    assert "tvashter" in agy_mcp["mcpServers"]


def test_human_lock_blocks_agent_but_allows_human(tmp_path: Path) -> None:
    proj = tmp_path / "locked-case"
    init_project(proj, name="Locked Case")

    set_param_lock(proj, "case_length_mm", True)

    with pytest.raises(PermissionError, match="case_length_mm"):
        update_params(proj, {"case_length_mm": 85.0}, actor="agent")

    # Humans can still adjust locked parameters directly in the Studio UI
    res = update_params(proj, {"case_length_mm": 85.0}, actor="human")
    assert res["applied"]["case_length_mm"] == 85.0

    # Unlocking allows the agent to update it again
    set_param_lock(proj, "case_length_mm", False)
    res2 = update_params(proj, {"case_length_mm": 82.0}, actor="agent")
    assert res2["applied"]["case_length_mm"] == 82.0
