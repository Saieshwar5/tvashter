"""Heavy tests for PR #6: Structural Stress FEA + Heatmap, Thermal Network, CoM/Kinematics, Blender Renders, Multi-Tier BOM & Caliper Calibration."""

from __future__ import annotations

import json
from pathlib import Path

from tvashter.bom import calibrate_workshop, generate_bom
from tvashter.cli import main as cli_main
from tvashter.engine import build_assembly, export_assembly
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.sim import (
    render_studio_showcase,
    run_kinematics_sim,
    run_structural_sim,
    run_thermal_sim,
)
from tvashter.workspace import init_project, update_params


def test_structural_thermal_kinematics_and_studio_renders(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "air_monitor"
    init_project(proj, name="Air Monitor Pro")
    assembly = build_assembly(proj)
    export_assembly(assembly, proj)

    # 1. Structural FEA + Stress Heatmap PNG
    st_petg = run_structural_sim(assembly, proj, load_n=25.0, drop_height_m=1.2)
    assert st_petg["passed"] is True
    assert st_petg["min_safety_factor"] >= 1.5
    stress_png = proj / st_petg["heatmap_png"]
    assert stress_png.exists() and stress_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    # Switching to Aluminum 6061 dramatically raises safety factor & lowers deflection
    update_params(proj, {"shell_material": "ALU6061"}, actor="human")
    alu_asm = build_assembly(proj)
    st_alu = run_structural_sim(alu_asm, proj, load_n=25.0, drop_height_m=1.2)
    assert st_alu["min_safety_factor"] > st_petg["min_safety_factor"] * 3.0
    assert st_alu["max_deflection_mm"] < st_petg["max_deflection_mm"]

    # 2. Thermal Network + Thermal Heatmap PNG (also test overheating detection under heavy 8W load)
    th_normal = run_thermal_sim(alu_asm, proj, ambient_c=25.0)
    assert th_normal["passed"] is True
    assert th_normal["battery_temp_c"] <= 45.0
    assert th_normal["outer_shell_temp_c"] <= 42.0
    thermal_png = proj / th_normal["heatmap_png"]
    assert thermal_png.exists() and thermal_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    th_overheat = run_thermal_sim(alu_asm, proj, ambient_c=25.0, power_watts_override=8.0)
    assert th_overheat["passed"] is False
    assert th_overheat["outer_shell_temp_c"] > 42.0

    # 3. Kinematics / Center-of-Mass / Tipping stability across enclosure, desk-lamp, and robot-arm
    kin = run_kinematics_sim(alu_asm)
    assert kin["passed"] is True and kin["tipping_angle_deg"] >= 12.0

    lamp_proj = tmp_path / "desk_lamp"
    init_project(lamp_proj, name="Desk Lamp", template="desk-lamp")
    lamp_kin = run_kinematics_sim(build_assembly(lamp_proj))
    assert lamp_kin["passed"] is True and lamp_kin["tipping_angle_deg"] >= 15.0

    # 4. Studio Blender Script & High-Res 1280x720 Hero Render
    studio = render_studio_showcase(alu_asm, proj, use_blender=False)
    assert (proj / studio["blender_script"]).exists()
    hero = proj / studio["hero_png"]
    assert hero.exists() and hero.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_multitier_bom_inventree_calibration_cli_and_mcp(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "bom_pod"
    init_project(proj, name="Costed Pod")
    assembly = build_assembly(proj)

    bom = generate_bom(assembly, proj, fab_preset="JLCPCB_MJF")
    tiers = bom["tiers"]
    assert tiers["qty_1_unit_usd"] > tiers["qty_10_unit_usd"] > tiers["qty_100_unit_usd"] > tiers["qty_1000_unit_usd"] > 0
    assert (proj / bom["exports"]["csv"]).exists()
    inv = json.loads((proj / bom["exports"]["inventree_json"]).read_text(encoding="utf-8"))
    assert inv["schema"] == "inventree-bom-v1" and len(inv["bom_items"]) == bom["item_count"]

    # Digital Caliper Workshop Calibration
    cal = calibrate_workshop(proj, target_hole_mm=3.0, measured_hole_mm=2.78, target_outer_mm=20.0, measured_outer_mm=19.95, printer_name="Bambu P1S")
    assert cal["printer"]["hole_shrink_compensation_mm"] == 0.22
    assert cal["printer"]["name"] == "Bambu P1S"

    # CLI smoke test (`simulate`, `bom`, `calibrate`)
    assert cli_main(["simulate", "--root", str(proj), "--json"]) == 0
    assert cli_main(["bom", "--root", str(proj), "--json"]) == 0
    assert cli_main(["calibrate", "--root", str(proj), "--target-hole", "3.0", "--measured-hole", "2.8"]) == 0

    # MCP tools
    mcp = TvashterMCPHandler(proj)
    assert mcp.execute_tool("tvashter_simulate", {})["passed"] is True
    assert mcp.execute_tool("tvashter_bom", {})["item_count"] >= 3
    assert mcp.execute_tool("tvashter_calibrate", {"target_hole_mm": 4.0, "measured_hole_mm": 3.85})["printer"]["hole_shrink_compensation_mm"] == 0.15
    assert mcp.execute_tool("tvashter_render_studio", {})["resolution"] == [1280, 720]
