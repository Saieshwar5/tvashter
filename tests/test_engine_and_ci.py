"""End-to-end tests for 3D assembly building, GLB/STL exports, PNG rendering, and Hardware CI."""

import json
import struct
from pathlib import Path

from PIL import Image

from tvashter.engine import build_assembly, export_assembly, measure_parts, render_views, verify_assembly
from tvashter.workspace import init_project, update_params


def test_default_workspace_builds_exports_renders_and_passes_ci(tmp_path: Path) -> None:
    proj = tmp_path / "gadget"
    init_project(proj, name="Pocket Sensor")

    assembly = build_assembly(proj)
    assert len(assembly.parts) >= 12
    assert assembly.total_mass_g > 30.0

    exports = export_assembly(assembly, proj)
    glb_path = proj / exports["glb"]
    stl_path = proj / exports["stl"]
    meta_path = proj / exports["meta"]

    # Validate GLB binary header ('glTF' magic, version 2, valid JSON chunk)
    glb_bytes = glb_path.read_bytes()
    magic, version, total_len = struct.unpack("<III", glb_bytes[:12])
    assert magic == 0x46546C67
    assert version == 2
    assert total_len == len(glb_bytes)
    json_len, json_type = struct.unpack("<II", glb_bytes[12:20])
    assert json_type == 0x4E4F534A
    gltf_json = json.loads(glb_bytes[20 : 20 + json_len].decode("utf-8"))
    assert len(gltf_json["nodes"]) == len(assembly.parts)

    # Validate STL & semantic metadata
    stl_text = stl_path.read_text(encoding="utf-8")
    assert stl_text.startswith("solid Pocket_Sensor")
    assert "endsolid Pocket_Sensor" in stl_text
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["part_count"] == len(assembly.parts)

    # Hardware CI passes out of the box
    report = verify_assembly(assembly, proj)
    assert report.passed, [c.summary for c in report.checks if c.status == "FAIL"]

    # Headless renders produce real PNG files
    renders = render_views(assembly, proj, report=report)
    assert set(renders.keys()) == {"iso", "cutaway", "front", "top"}
    for rel in renders.values():
        with Image.open(proj / rel) as img:
            assert img.size == (720, 480)


def test_battery_upgrade_triggers_collision_and_height_fix_resolves_it(tmp_path: Path) -> None:
    proj = tmp_path / "battery-swap"
    init_project(proj, name="Long-Life Sensor")

    # Swap slim LiPo -> tall 18350 cell while keeping case_height_mm=20mm -> guaranteed lid clash!
    update_params(proj, {"battery_type": "cell_18350", "case_height_mm": 20.0}, actor="human")
    asm_bad = build_assembly(proj)
    rep_bad = verify_assembly(asm_bad, proj)

    assert not rep_bad.passed
    assert "battery_cell" in rep_bad.colliding_part_ids
    assert "enclosure_lid" in rep_bad.colliding_part_ids

    meas_bad = measure_parts(asm_bad, "battery_cell", "enclosure_lid")
    assert meas_bad["colliding"] is True
    assert meas_bad["overlap_volume_mm3"] > 0.0

    # Agent raises case height to give safe clearance
    update_params(proj, {"case_height_mm": 26.0}, actor="agent")
    asm_good = build_assembly(proj)
    rep_good = verify_assembly(asm_good, proj)

    assert rep_good.passed, [c.summary for c in rep_good.checks if c.status == "FAIL"]
    meas_good = measure_parts(asm_good, "battery_cell", "enclosure_lid")
    assert meas_good["colliding"] is False
    assert meas_good["min_distance_mm"] >= 1.0
