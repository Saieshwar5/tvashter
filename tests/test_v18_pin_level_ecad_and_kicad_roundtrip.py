"""Tests for Tvashter v1.8 Pin-Level ECAD, Real IPC Footprints, 90-Ohm Diff-Pair Impedance, Spatial DRC, KiCad Round-Trip & Real kicad-cli Validation."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from tvashter.ecad import (
    autoroute_project_pcb,
    build_kicad_and_fab_pack,
    calculate_microstrip_impedance,
    compile_pin_level_netlist,
    load_block_diagram,
    parse_kicad_pcb,
    run_spatial_drc,
    solve_diff_pair_geometry,
    sync_from_kicad_pcb,
)
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.server import create_app
from tvashter.workspace import init_project


def test_pin_level_footprints_diff_pair_impedance_and_real_kicad_cli(tmp_path: Path) -> None:
    proj = tmp_path / "pin_ecad"
    init_project(proj, name="Pin-Level IoT Board", template="smart-enclosure", empty_workspace=False)

    # 1. Impedance math: 90-Ohm USB 2.0 differential pair solver & 50-Ohm single-ended microstrip
    z50 = calculate_microstrip_impedance(0.36, dielectric_h_mm=0.20, er=4.4)
    assert 42.0 <= z50 <= 58.0
    diff90 = solve_diff_pair_geometry(target_diff_ohm=90.0, dielectric_h_mm=0.20, spacing_mm=0.15, er=4.4)
    assert abs(diff90["z_diff_ohm"] - 90.0) < 1.5
    assert 0.12 <= diff90["trace_width_mm"] <= 0.45

    # 2. Pin-level netlist expands real IPC pads + auto-instantiated 0603 passives (CC1/CC2, I2C pullups, decoupling cap)
    ecad = load_block_diagram(proj)["ecad"]
    compiled = compile_pin_level_netlist(ecad, 44.0, 38.0)
    assert compiled["pad_count"] >= 45
    assert "USB_DP" in compiled["nets"] and "USB_DN" in compiled["nets"]
    assert "I2C_SDA" in compiled["nets"] and "I2C_SCL" in compiled["nets"]
    refs = {c["designator"] for c in compiled["components"]}
    assert {"J1", "D1", "U1", "U2", "U3", "U4", "J2", "R1", "R2", "R3", "R4", "C1"}.issubset(refs)

    # 3. Build KiCad 7/8/9 schematic + PCB + JLCPCB fab pack + real kicad-cli verification
    built = build_kicad_and_fab_pack(proj)
    assert built["autoroute"]["pin_level"] is True
    assert built["autoroute"]["pad_count"] >= 45
    assert built["autoroute"]["drc_passed"] is True, f"Spatial DRC failed: {built['autoroute']['spatial_drc']}"
    assert built["autoroute"]["spatial_drc"]["error_count"] == 0

    pcb_text = (proj / built["kicad_pcb"]).read_text(encoding="utf-8")
    sch_text = (proj / built["kicad_sch"]).read_text(encoding="utf-8")
    assert "(pad " in pcb_text
    assert "(lib_symbols" in sch_text
    assert "(wire (pts " in sch_text

    # Verify REAL kicad-cli exported native Gerbers, drill file, and schematic netlist!
    if shutil.which("kicad-cli"):
        kn = built["kicad_native"]
        assert kn["pcb_gerbers_ok"] is True, f"kicad-cli pcb export gerbers failed: {kn}"
        assert kn["pcb_drill_ok"] is True, f"kicad-cli pcb export drill failed: {kn}"
        assert kn["sch_netlist_ok"] is True, f"kicad-cli sch export netlist failed: {kn}"
        assert kn["native_gerber_count"] >= 3


def test_spatial_drc_catches_short_circuit_and_kicad_roundtrip_syncs_edits(tmp_path: Path) -> None:
    # 1. Prove spatial DRC catches an intentional same-layer copper short between two foreign nets!
    bad_layout = {
        "pcb_size_mm": [44.0, 38.0],
        "segments": [
            {"net": "VBUS_5V", "layer": "F.Cu", "width_mm": 0.4, "start_mm": [10.0, 15.0], "end_mm": [20.0, 15.0]},
            {"net": "I2C_SDA", "layer": "F.Cu", "width_mm": 0.2, "start_mm": [15.0, 10.0], "end_mm": [15.0, 20.0]},
        ],
        "vias": [],
        "unrouted_nets": [],
    }
    drc_bad = run_spatial_drc(bad_layout)
    assert drc_bad["passed"] is False
    assert any(v["rule"] == "trace_to_trace_clearance" for v in drc_bad["violations"])

    # 2. Bidirectional KiCad .kicad_pcb round-trip: edit component pos & board outline, then sync back!
    proj = tmp_path / "roundtrip_board"
    init_project(proj, name="RoundTrip PCB", template="smart-enclosure", empty_workspace=False)
    built = build_kicad_and_fab_pack(proj)
    pcb_path = proj / built["kicad_pcb"]
    raw_pcb = pcb_path.read_text(encoding="utf-8")

    # Simulate human moving U4 (SCD41 sensor) from (36.00, 10.00) -> (34.50, 12.50) at 90 deg and enlarging PCB -> 48x40 mm
    edited_pcb = raw_pcb.replace("(at 36.00 10.00)", "(at 34.50 12.50 90.0)").replace("(end 44.00 38.00)", "(end 48.00 40.00)")
    pcb_path.write_text(edited_pcb, encoding="utf-8")

    parsed = parse_kicad_pcb(edited_pcb)
    assert parsed["board_size_mm"] == [48.0, 40.0]

    sync_res = sync_from_kicad_pcb(proj)
    assert sync_res["synced"] is True
    assert sync_res["board_size_changed"] is True
    assert any(m["designator"] == "U4" and m["to_mm"] == [34.5, 12.5] and m["rotation_deg"] == 90.0 for m in sync_res["moved_components"])

    # Verify HTTP API & MCP tools
    client = TestClient(create_app(proj))
    assert client.get("/api/ecad/drc").json()["drc_passed"] is True
    assert abs(client.get("/api/ecad/impedance?target_diff_ohm=90").json()["z_diff_ohm"] - 90.0) < 1.5
    assert client.post("/api/ecad/roundtrip").status_code == 200

    handler = TvashterMCPHandler(proj)
    assert handler.execute_tool("tvashter_ecad_drc", {})["drc_passed"] is True
    assert handler.execute_tool("tvashter_ecad_roundtrip", {})["synced"] is True
