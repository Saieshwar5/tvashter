"""Tests for Studio Registry, My Design Rules sync, CLI Provider Control Plane, and Doctor."""

from pathlib import Path

from tvashter.agents.providers import (
    build_cli_invocation,
    build_handoff_brief,
    list_providers,
    run_second_opinion_audit,
    set_provider_override,
)
from tvashter.agents.sync import sync_agent_configs
from tvashter.cli import main as cli_main
from tvashter.doctor import run_doctor
from tvashter.registry import (
    get_design_rules,
    list_registered_projects,
    load_studio_config,
    save_design_rules,
    update_appearance,
)
from tvashter.workspace import init_project, set_param_lock, update_params


def test_registry_multi_project_and_design_rules_sync(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "studio_home"))

    p1 = tmp_path / "smart-lamp"
    p2 = tmp_path / "mini-drone"
    init_project(p1, name="Smart Lamp")
    init_project(p2, name="Mini Drone", empty_workspace=True)

    listed = list_registered_projects()
    assert len(listed) == 2
    assert {item["name"] for item in listed} == {"Smart Lamp", "Mini Drone"}

    # Update appearance preferences
    app = update_appearance({"theme": "neutral_matte", "units_display": "in", "chat_side": "right"})
    assert app["theme"] == "neutral_matte"
    assert app["units_display"] == "in"
    assert app["chat_side"] == "right"
    assert load_studio_config()["appearance"]["theme"] == "neutral_matte"

    # Save Global + Per-Project Design Rules and verify they sync into CLAUDE.md, AGENTS.md, GEMINI.md
    save_design_rules(
        global_rules=["Always prefer M3 brass heat-set inserts."],
        project_rules=["Keep outer corners rounded with >= 3 mm fillet."],
        project_root=p1,
    )
    sync_agent_configs(p1)

    rules = get_design_rules(p1)
    assert "Always prefer M3 brass heat-set inserts." in rules["global"]
    assert "Keep outer corners rounded with >= 3 mm fillet." in rules["project"]

    for fname in ("CLAUDE.md", "AGENTS.md", "GEMINI.md"):
        text = (p1 / fname).read_text(encoding="utf-8")
        assert "Always prefer M3 brass heat-set inserts." in text
        assert "Keep outer corners rounded with >= 3 mm fillet." in text


def test_provider_control_plane_handoff_audit_and_doctor(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "studio_home"))
    proj = tmp_path / "sensor-node"
    init_project(proj, name="Sensor Node")
    set_param_lock(proj, "case_length_mm", True)

    provs = list_providers(project_root=proj)
    assert [p["id"] for p in provs] == ["claude", "codex", "agy"]
    assert all(p["mcp_wired"] is True for p in provs)

    # Custom binary override works
    fake_bin = tmp_path / "fake-claude"
    fake_bin.write_text("#!/bin/sh\necho claude-test 1.0\n", encoding="utf-8")
    fake_bin.chmod(0o755)
    ov = set_provider_override("claude", binary_path=str(fake_bin))
    assert ov["installed"] is True
    assert "claude-test" in ov["version"]

    # Effort invocation builds proper CLI flags
    inv = build_cli_invocation("codex", "Add vent slots", proj, effort="deep", permission_mode="safe_auto")
    assert "workspace-write" in inv["command"]
    assert any("high" in c for c in inv["command"])

    # Handoff brief includes locked parameter & recent chat
    brief = build_handoff_brief(
        proj,
        from_provider="claude",
        to_provider="codex",
        recent_messages=[{"role": "user", "provider": "human", "text": "Switch to slim LiPo"}],
    )
    assert "case_length_mm" in brief["locked_parameters"]
    assert "Switch to slim LiPo" in brief["brief_markdown"]

    # Second Opinion audit catches thin wall / collision issues cleanly
    update_params(proj, {"wall_thickness_mm": 1.6}, actor="human")
    audit = run_second_opinion_audit(proj, reviewer_provider="agy")
    assert audit["passed_hard_checks"] is True
    assert any(f["area"] == "durability" for f in audit["findings"])

    # Doctor & CLI subcommands run cleanly
    doc = run_doctor(project_root=proj)
    assert len(doc["linux_tools"]) >= 8
    assert cli_main(["doctor", "--root", str(proj)]) == 0
    assert cli_main(["providers", "--root", str(proj)]) == 0
    assert cli_main(["audit", "--reviewer", "agy", "--root", str(proj)]) == 0
