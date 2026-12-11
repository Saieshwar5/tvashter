"""Heavy tests for PR #5: ECAD Block Map, KiCad 8/9 S-expressions, Safety ERC/DRC, JLCPCB Pack, FTS5 Datasheets, Power & Firmware."""

from __future__ import annotations

from pathlib import Path

from tvashter.ecad import (
    analyze_power_budget,
    build_kicad_and_fab_pack,
    ensure_block_diagram,
    generate_firmware,
    index_datasheets,
    render_wiring_guide,
    search_datasheets,
    set_ecad_mode,
    verify_electronics,
)
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.workspace import init_project, update_params
from tvashter.yaml_io import dump_yaml_file, load_yaml_file


def test_ecad_blockmap_kicad_jlcpcb_pack_and_firmware(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "smart_pod"
    init_project(proj, name="Smart Air Pod")

    # 1. Default Fast Prototype mode + plain-English wiring guide
    diag = ensure_block_diagram(proj)
    assert diag["ecad"]["mode"] == "fast_prototype"
    guide = render_wiring_guide(diag)
    assert len(guide) >= 6
    assert any("VCC_3V3" in line for line in guide)

    # 2. Upgrade to Custom PCB Mode & generate KiCad 8/9 + JLCPCB Fab Pack
    set_ecad_mode(proj, "custom_pcb")
    built = build_kicad_and_fab_pack(proj)
    assert built["verification"]["passed"] is True

    sch = (proj / built["kicad_sch"]).read_text(encoding="utf-8")
    assert "(kicad_sch" in sch and "ESP32-S3-WROOM-1" in sch and "LCSC" in sch

    pcb = (proj / built["kicad_pcb"]).read_text(encoding="utf-8")
    assert "(kicad_pcb" in pcb and "Edge.Cuts" in pcb and "44.00 38.00" in pcb

    bom_csv = (proj / built["fab_pack"]["bom_csv"]).read_text(encoding="utf-8")
    assert "LCSC Part #" in bom_csv and "C2913202" in bom_csv and "5.1k" in bom_csv
    cpl_csv = (proj / built["fab_pack"]["cpl_csv"]).read_text(encoding="utf-8")
    assert "Designator,Mid X,Mid Y,Layer,Rotation" in cpl_csv
    gerber_dir = proj / built["fab_pack"]["gerbers_dir"]
    assert (gerber_dir / "main-Edge_Cuts.gm1").exists()
    assert (gerber_dir / "main-PTH.drl").exists()

    # 3. Synchronized Starter Firmware shares exact GPIOs & I2C addresses
    fw = generate_firmware(proj)
    pin_h = (proj / fw["pin_map_h"]).read_text(encoding="utf-8")
    assert "#define PIN_I2C_SDA 8" in pin_h
    assert "#define PIN_I2C_SCL 9" in pin_h
    assert "#define I2C_ADDR_CO2_SENSOR 0x62" in pin_h
    assert (proj / fw["main_cpp"]).exists()
    assert (proj / fw["platformio_ini"]).exists()


def test_ecad_catches_5v_to_3v3_overvoltage_and_missing_cc_resistors(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "faulty_board"
    init_project(proj, name="Faulty Board")
    ensure_block_diagram(proj)

    # Inject two classic real-world hardware bugs: 5V straight into 3.3V ESP32-S3 AND missing USB-C 5.1k CC resistors
    path = proj / "elec" / "block_diagram.yaml"
    doc = load_yaml_file(path)
    doc["ecad"]["usbc_cc_pulldowns_5k1"] = False
    doc["ecad"]["connections"].append(
        {"from": "usb_c_in", "to": "mcu_esp32s3", "net": "BAD_5V", "voltage_v": 5.0, "kind": "power", "current_ma": 200.0}
    )
    dump_yaml_file(path, doc)

    ver = verify_electronics(proj)
    assert ver["passed"] is False
    failed_names = {c["name"] for c in ver["checks"] if c["status"] == "FAIL"}
    assert "voltage_rail_safety" in failed_names
    assert "usbc_cc_pulldowns" in failed_names


def test_sqlite_fts5_datasheets_power_budget_and_mcp_tools(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "ds_proj"
    init_project(proj, name="Datasheet Test")

    # Add a custom local datasheet note into elec/datasheets/
    (proj / "elec" / "datasheets" / "DRV8833.md").write_text(
        "DRV8833 Dual H-Bridge Motor Driver 2.7V to 10.8V 1.5A RMS per winding thermal shutdown.\n",
        encoding="utf-8",
    )
    idx_info = index_datasheets(proj)
    assert idx_info["local_count"] == 1
    assert idx_info["total_indexed"] >= 9

    esp_hits = search_datasheets(proj, "ESP32 GPIO8")
    assert any("ESP32-S3" in h["part_number"] for h in esp_hits)
    drv_hits = search_datasheets(proj, "H-Bridge DRV8833")
    assert any("DRV8833" in h["part_number"] for h in drv_hits)

    # Power budget scales accurately when upgrading LiPo 1000mAh -> 18650 3200mAh
    pwr_lipo = analyze_power_budget(proj)
    update_params(proj, {"battery_type": "cell_18650"}, actor="human")
    pwr_18650 = analyze_power_budget(proj)
    assert pwr_18650["estimated_runtime_hours"] > pwr_lipo["estimated_runtime_hours"] * 2.5

    # Verify all 5 new ECAD MCP tools
    mcp = TvashterMCPHandler(proj)
    assert mcp.execute_tool("tvashter_ecad_verify", {})["passed"] is True
    assert mcp.execute_tool("tvashter_ecad_build", {})["verification"]["passed"] is True
    assert mcp.execute_tool("tvashter_datasheet_search", {"query": "SCD41 0x62"})["count"] >= 1
    assert mcp.execute_tool("tvashter_power_budget", {})["battery_capacity_mah"] == 3200.0
    assert "pin_map.h" in mcp.execute_tool("tvashter_generate_firmware", {})["pin_map_h"]
