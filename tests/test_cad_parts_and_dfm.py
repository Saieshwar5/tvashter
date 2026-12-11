"""Heavy tests for PR #4: 5 Domain Templates, Rich CAD Shapes, ISO STEP, STL/OBJ/STEP Importers, Parts Library & DFM."""

from __future__ import annotations

import math
import struct
from pathlib import Path

from tvashter.engine import (
    FAB_PRESETS,
    TEMPLATE_CATALOG,
    build_assembly,
    export_assembly,
    launch_external_tool,
    parse_obj,
    parse_step,
    parse_stl,
    run_dfm_analysis,
    triangulate_part,
    verify_assembly,
)
from tvashter.library import VERIFIED_PARTS, search_parts
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.schema import Box3D
from tvashter.workspace import init_project


def test_all_five_domain_templates_build_pass_ci_and_export_step_glb_stl(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    assert len(TEMPLATE_CATALOG) == 5

    for tpl in ("smart-enclosure", "desk-lamp", "mini-drone-frame", "robot-arm-link", "cnc-bracket"):
        proj = tmp_path / f"proj_{tpl}"
        init_project(proj, name=f"Test {tpl}", template=tpl)

        assembly = build_assembly(proj)
        assert len(assembly.parts) >= 5, f"{tpl} produced too few parts"
        assert assembly.total_mass_g > 10.0

        report = verify_assembly(assembly, proj)
        fails = [c.summary for c in report.checks if c.status == "FAIL"]
        assert report.passed, f"Template {tpl} failed Hardware CI: {fails}"

        exports = export_assembly(assembly, proj)
        assert set(exports.keys()) >= {"glb", "stl", "step", "meta"}

        glb = (proj / exports["glb"]).read_bytes()
        assert glb[:4] == b"glTF"

        stl_text = (proj / exports["stl"]).read_text(encoding="utf-8")
        assert "facet normal" in stl_text and "endsolid" in stl_text

        step_text = (proj / exports["step"]).read_text(encoding="utf-8")
        assert step_text.startswith("ISO-10303-21;")
        assert "AUTOMOTIVE_DESIGN" in step_text
        assert ("MANIFOLD_SOLID_BREP" in step_text or "FACETED_BREP" in step_text)
        assert "END-ISO-10303-21;" in step_text


def test_rich_cad_shapes_volume_and_triangulation() -> None:
    cyl = Box3D("c", "Cyl", "enclosure", "a.py", "c", (0, 0, 10), (20, 20, 20), "#fff", shape="cylinder")
    expected_cyl_vol = math.pi * 10.0 * 10.0 * 20.0
    assert abs(cyl.volume_mm3 - expected_cyl_vol) < 1e-2
    assert len(triangulate_part(cyl, segments=24)) == 24 * 4

    tube = Box3D("t", "Tube", "enclosure", "a.py", "t", (0, 0, 10), (20, 20, 20), "#fff", shape="tube", wall_mm=2.0)
    expected_tube_vol = math.pi * (10.0**2 - 8.0**2) * 20.0
    assert abs(tube.volume_mm3 - expected_tube_vol) < 1e-2
    assert len(triangulate_part(tube, segments=16)) == 16 * 8

    cone = Box3D("k", "Cone", "enclosure", "a.py", "k", (0, 0, 20), (40, 40, 40), "#fff", shape="cone", top_radius_ratio=0.5)
    expected_cone_vol = (math.pi * 40.0 / 3.0) * (20.0**2 + 20.0 * 10.0 + 10.0**2)
    assert abs(cone.volume_mm3 - expected_cone_vol) < 1e-2

    rbox = Box3D("r", "RBox", "enclosure", "a.py", "r", (0, 0, 5), (40, 30, 10), "#fff", shape="rounded_box", fillet_mm=4.0)
    assert rbox.volume_mm3 < 40.0 * 30.0 * 10.0
    assert len(triangulate_part(rbox)) >= 60


def test_verified_parts_library_and_external_importers(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    assert len(VERIFIED_PARTS) >= 25
    assert any(p["key"] == "cell_18650" for p in search_parts("18650"))
    assert any(p["key"] == "m3_heatset_insert" for p in search_parts("m3 insert"))
    assert any(p["key"] == "nema17_stepper" for p in search_parts("nema17", category="actuator"))
    assert any(p["key"] == "scd41_co2" for p in search_parts("co2"))

    # Create ASCII STL, Binary STL, Wavefront OBJ, and STEP files and verify importer parses exact mm dims
    proj = tmp_path / "import_proj"
    init_project(proj, name="Import Test")
    imports_dir = proj / "mech" / "imports"

    # 1. ASCII STL (10x20x5 mm wedge shifted at X=100 so it doesn't collide with case)
    ascii_stl = imports_dir / "bracket_ref.stl"
    ascii_stl.write_text(
        "solid ref\n"
        "  facet normal 0 0 1\n"
        "    outer loop\n"
        "      vertex 100.0 0.0 0.0\n"
        "      vertex 110.0 0.0 0.0\n"
        "      vertex 110.0 20.0 5.0\n"
        "    endloop\n"
        "  endfacet\n"
        "endsolid ref\n",
        encoding="utf-8",
    )
    info_ascii = parse_stl(ascii_stl)
    assert info_ascii["format"] == "stl_ascii"
    assert info_ascii["size_mm"] == (10.0, 20.0, 5.0)

    # 2. Binary STL (single triangle 12x8x4 mm)
    bin_stl = tmp_path / "bin_part.stl"
    header = b"TvashterBinarySTL".ljust(80, b"\x00")
    tri_blob = struct.pack(
        "<12fH",
        0.0, 0.0, 1.0,
        0.0, 0.0, 0.0,
        12.0, 0.0, 0.0,
        0.0, 8.0, 4.0,
        0,
    )
    bin_stl.write_bytes(header + struct.pack("<I", 1) + tri_blob)
    info_bin = parse_stl(bin_stl)
    assert info_bin["format"] == "stl_binary"
    assert info_bin["size_mm"] == (12.0, 8.0, 4.0)

    # 3. OBJ (15x15x6 mm)
    obj_file = tmp_path / "module.obj"
    obj_file.write_text("v 0 0 0\nv 15 0 0\nv 15 15 6\nf 1 2 3\n", encoding="utf-8")
    assert parse_obj(obj_file)["size_mm"] == (15.0, 15.0, 6.0)

    # 4. STEP roundtrip parse
    assembly = build_assembly(proj)
    assert any(p.part_id == "import_bracket_ref" and p.locked_by_human for p in assembly.parts)
    exports = export_assembly(assembly, proj)
    step_info = parse_step(proj / exports["step"])
    assert step_info["point_count"] > 20


def test_dfm_slicer_presets_launcher_and_mcp_tools(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "cnc_proj"
    init_project(proj, name="CNC Mount", template="cnc-bracket")
    assembly = build_assembly(proj)
    export_assembly(assembly, proj)

    for preset in FAB_PRESETS:
        dfm = run_dfm_analysis(assembly, proj, preset=preset)
        assert dfm["passed"] is True
        assert dfm["estimated_cost_usd"] > 0
        assert dfm["estimated_minutes"] >= 15

    # Desktop launchers report exact target files cleanly without spawning GUI windows
    fc = launch_external_tool("freecad", proj, execute=False)
    assert fc["target_exists"] is True and fc["target_file"].endswith("assembly.step")
    bl = launch_external_tool("blender", proj, execute=False)
    assert bl["target_exists"] is True and bl["target_file"].endswith("assembly.glb")
    kc = launch_external_tool("kicad", proj, execute=False)
    assert kc["app"] == "kicad"

    # Verify new MCP tools end-to-end
    mcp = TvashterMCPHandler(proj)
    lib_res = mcp.execute_tool("tvashter_library_search", {"query": "servo"})
    assert lib_res["count"] >= 2
    dfm_res = mcp.execute_tool("tvashter_dfm_check", {"preset": "XOMETRY_CNC_3AXIS"})
    assert dfm_res["process"] == "cnc" and dfm_res["passed"] is True
    step_res = mcp.execute_tool("tvashter_export_step", {})
    assert step_res["bytes"] > 1000
