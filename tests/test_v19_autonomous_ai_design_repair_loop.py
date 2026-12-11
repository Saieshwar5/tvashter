"""Tests for Tvashter v1.9 Autonomous NL-to-Engineering Planner, Closed-Loop Physics Repair & Live Multi-CLI Harness."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from fastapi.testclient import TestClient

from tvashter.agents import (
    parse_freeform_product_brief,
    plan_with_frontier_provider,
    run_autonomous_design_loop,
    set_provider_override,
)
from tvashter.engine import build_assembly
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.server import create_app
from tvashter.workspace import init_project, set_param_lock, update_params


def test_freeform_product_brief_to_verified_physical_product(tmp_path: Path) -> None:
    """Arbitrary NL brief ('wall-mounted plant moisture sensor with 18650, vents, M3 boss, knob, embossed FLORA') -> 100% verified build."""
    proj = tmp_path / "flora_sensor"
    init_project(proj, name="Flora Plant Monitor", template="smart-enclosure", empty_workspace=True)

    brief = (
        "Build a wall-mounted outdoor PETG plant soil moisture sensor with an 18650 battery, "
        "cooling vents, M3 heat-set screw boss, rotary dial knob, rounded corners, and embossed 'FLORA'"
    )
    res = run_autonomous_design_loop(proj, brief=brief, provider="offline", max_iterations=4)
    assert res["all_gates_passed"] is True, f"Autonomous loop did not pass all gates: {res}"
    assert res["lock_blocked"] is False
    assert res["iterations_run"] >= 1
    assert res["final_summary"]["hardware_ci_passed"] is True
    assert res["final_summary"]["ecad_drc_passed"] is True
    assert res["final_summary"]["cosim_passed"] is True

    asm = build_assembly(proj)
    part_ids = {p.part_id for p in asm.parts}
    assert "wall_mount_flange_l" in part_ids
    assert "rotary_knob" in part_ids
    assert any("emboss" in pid for pid in part_ids)
    assert asm.params_snapshot["battery_type"] == "cell_18650"


def test_closed_loop_physics_repair_fixes_fea_thermal_and_collision_failures(tmp_path: Path) -> None:
    """Start with intentionally hazardous thin walls + 18650 collision + heavy load & heat -> watch loop auto-repair to PASS."""
    proj = tmp_path / "hazard_box"
    init_project(proj, name="High-Stress Thermal Box", template="smart-enclosure", empty_workspace=False)

    # Inject multiple real physical failures simultaneously:
    # 1. Undersized shell with 18650 battery -> guaranteed mechanical collision!
    # 2. Thin 1.4mm PETG wall under 180N heavy crush load -> guaranteed CalculiX FEA failure!
    # 3. High 5.5W thermal dissipation -> guaranteed 3D FVM overheat!
    update_params(
        proj,
        {
            "battery_type": "cell_18650",
            "case_depth_mm": 52.0,
            "case_height_mm": 20.0,
            "wall_thickness_mm": 1.4,
            "shell_material": "PETG",
        },
        actor="human",
    )

    res = run_autonomous_design_loop(
        proj,
        brief="",
        load_n=360.0,
        power_w=4.8,
        max_iterations=5,
        apply_brief=False,
    )
    assert res["iterations_run"] >= 2, f"Expected multi-iteration repair, got: {res}"
    assert res["iterations"][0]["all_gates_passed"] is False
    assert res["iterations"][0]["gates"]["hardware_ci"] is False
    assert res["iterations"][0]["gates"]["calculix_fea"] is False
    assert res["iterations"][0]["gates"]["thermal_3d_fvm"] is False
    assert len(res["iterations"][0]["repairs_applied"]) >= 2
    assert res["all_gates_passed"] is True, f"Closed-loop repair failed to converge: {res}"
    assert res["final_summary"]["fea_safety_factor"] >= 1.5
    assert res["final_summary"]["shell_temp_c"] <= 55.0
    assert res["final_summary"]["junction_temp_c"] <= 85.0


def test_autonomous_loop_respects_human_lock_and_emits_tradeoff_card(tmp_path: Path) -> None:
    proj = tmp_path / "locked_box"
    init_project(proj, name="Locked Pocket Device", template="smart-enclosure", empty_workspace=False)
    # Human locks slim 20mm height, then triggers 18650 upgrade (which requires taller enclosure)
    update_params(proj, {"case_height_mm": 20.0}, actor="human")
    set_param_lock(proj, "case_height_mm", True)

    res = run_autonomous_design_loop(
        proj,
        brief="Upgrade battery to 18650 cell",
        provider="offline",
        max_iterations=3,
    )
    assert res["lock_blocked"] is True
    assert res["tradeoff_card"] is not None
    assert "case_height_mm" in res["tradeoff_card"]["locked_keys"]
    # Verify human-locked parameter was NEVER modified
    asm = build_assembly(proj)
    assert asm.params_snapshot["case_height_mm"] == 20.0


def test_live_cli_subprocess_harness_http_and_mcp_autonomous_design(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "cli_harness"
    init_project(proj, name="CLI Planned Device", template="smart-enclosure", empty_workspace=False)

    # Create an executable mock Claude Code CLI emitting realistic stream-json structured JSON plan
    fake_claude = tmp_path / "fake_claude.sh"
    fake_claude.write_text(
        '#!/usr/bin/env bash\n'
        'echo \'{"type":"assistant","message":{"content":[{"type":"text","text":"{\\"template\\":\\"smart-enclosure\\",\\"params\\":{\\"shell_material\\":\\"ALU6061\\",\\"wall_thickness_mm\\":2.8}}"}]}}\'\n',
        encoding="utf-8",
    )
    fake_claude.chmod(fake_claude.stat().st_mode | stat.S_IEXEC)
    set_provider_override("claude", binary_path=str(fake_claude))

    planned = plan_with_frontier_provider(proj, "CNC machined enclosure with chamfered bezel", provider="claude")
    assert planned["planner_engine"] == "cli-claude-live"
    assert planned["params"]["shell_material"] == "ALU6061"
    assert planned["params"]["wall_thickness_mm"] == 2.8

    # Verify HTTP API and MCP tool
    client = TestClient(create_app(proj))
    rp = client.post("/api/agents/plan", json={"brief": "Compact rugged 90x60x28mm drone sensor box", "provider": "offline"})
    assert rp.status_code == 200
    assert rp.json()["params"]["case_length_mm"] == 90.0

    rl = client.post("/api/agents/design-loop", json={"brief": "Rounded PETG sensor box with snap clip", "provider": "offline", "max_iterations": 3})
    assert rl.status_code == 200
    assert rl.json()["result"]["all_gates_passed"] is True

    handler = TvashterMCPHandler(proj)
    mcp_res = handler.execute_tool("tvashter_autonomous_design", {"brief": "Add M3 screw boss", "provider": "offline", "max_iterations": 2})
    assert mcp_res["all_gates_passed"] is True
