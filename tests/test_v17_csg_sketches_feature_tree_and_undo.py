"""Tests for Tvashter v1.7 Real Watertight Manifold3D CSG Kernel, 2D Constraint Solver, Parametric Feature Tree & Undo/Redo Stack."""

from __future__ import annotations

import math
from pathlib import Path

from fastapi.testclient import TestClient

from tvashter.engine import (
    add_brep_feature,
    add_tree_feature,
    apply_boolean_op,
    build_assembly,
    build_chamfered_box_part,
    build_extruded_polygon_part,
    build_lofted_part,
    build_revolved_part,
    delete_tree_feature,
    evaluate_bezier_spline,
    export_assembly,
    has_manifold3d,
    inspect_mesh_watertight,
    save_sketch,
    set_feature_rollback,
    solve_sketch,
    update_tree_feature,
)
from tvashter.history import ensure_baseline_history, get_history_status, record_history_point, redo_workspace, undo_workspace
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.schema import Box3D
from tvashter.server import create_app
from tvashter.workspace import init_project, update_params


def test_real_watertight_manifold3d_booleans_revolve_loft_chamfer_and_splines(tmp_path: Path) -> None:
    # 1. Exact boolean subtraction: 20x20x10 cube minus R=4mm through-cylinder
    block = Box3D("blk", "Block", "enclosure", "test", "blk", (0.0, 0.0, 5.0), (20.0, 20.0, 10.0), "#64748b")
    drill = Box3D("hole", "Hole", "enclosure", "test", "hole", (0.0, 0.0, 5.0), (8.0, 8.0, 14.0), "#0f172a", shape="cylinder")
    vol_before = block.volume_mm3
    assert abs(vol_before - 4000.0) < 1e-3

    res = apply_boolean_op(block, drill, op="difference")
    if has_manifold3d():
        assert res["applied"] is True
        assert res["watertight"] is True
        assert res["genus"] == 1  # Through-hole raises topological genus from 0 -> 1!
        expected_vol = 4000.0 - math.pi * (4.0**2) * 10.0
        assert abs(block.volume_mm3 - expected_vol) < 25.0
        assert block.shape == "csg_mesh"
        assert block.mesh_triangles is not None and len(block.mesh_triangles) > 40

    # 2. Axisymmetric Revolve (ergonomic rotary dial knob)
    knob = build_revolved_part(
        part_id="dial_knob",
        label="Rotary Knob",
        rz_profile=[(3.0, 0.0), (12.0, 0.0), (11.0, 10.0), (3.0, 10.0)],
        segments=36,
    )
    info = inspect_mesh_watertight(knob)
    assert info["watertight"] is True
    assert info["volume_mm3"] > 3000.0

    # 3. Multi-Section Loft (ergonomic tapered grip handle)
    loft = build_lofted_part(
        part_id="ergo_handle",
        label="Lofted Handle",
        sections=[
            {"z_mm": 0.0, "polygon": [(-15, -10), (15, -10), (15, 10), (-15, 10)]},
            {"z_mm": 25.0, "polygon": [(-10, -7), (10, -7), (10, 7), (-10, 7)]},
        ],
    )
    assert inspect_mesh_watertight(loft)["watertight"] is True
    assert loft.volume_mm3 > 8000.0

    # 4. Chamfered box + Cubic spline extrusion
    cham = build_chamfered_box_part(part_id="cham_cap", label="Chamfered Cap", center=(0, 0, 5), size=(20, 20, 10), chamfer_mm=2.0)
    assert cham.volume_mm3 < 4000.0
    spline_poly = evaluate_bezier_spline([(-12, -8), (12, -10), (15, 8), (-10, 11)], samples=32, closed=True)
    assert len(spline_poly) >= 16
    ext = build_extruded_polygon_part(part_id="freeform_shell", label="Freeform Shell", polygon_2d=spline_poly, height_mm=6.0)
    assert inspect_mesh_watertight(ext)["watertight"] is True

    # 5. Real B-Rep cutouts actually remove material from enclosure wall & lid!
    proj = tmp_path / "cut_enclosure"
    init_project(proj, name="Real Cut Box", template="smart-enclosure", empty_workspace=False)
    base_asm = build_assembly(proj)
    lid_vol_before = base_asm.get_part("enclosure_lid").volume_mm3
    wall_vol_before = base_asm.get_part("wall_front").volume_mm3

    add_brep_feature(proj, kind="vent_grille", part_id="enclosure_lid", params={"count": 4, "slot_width_mm": 2.5, "slot_length_mm": 16.0})
    add_brep_feature(proj, kind="cutout", part_id="wall_front", params={"face": "front", "width_mm": 14.0, "height_mm": 6.0})
    cut_asm = build_assembly(proj)
    if has_manifold3d():
        assert cut_asm.get_part("enclosure_lid").volume_mm3 < lid_vol_before - 200.0
        assert cut_asm.get_part("wall_front").volume_mm3 < wall_vol_before - 100.0
        assert cut_asm.get_part("wall_front").shape == "csg_mesh"


def test_2d_parametric_sketch_constraint_solver_and_feature_tree_rollback(tmp_path: Path) -> None:
    proj = tmp_path / "sketch_tree"
    init_project(proj, name="Constrained Bracket", template="smart-enclosure", empty_workspace=False)

    # Sketch a constrained 40 x 25 mm rectangle starting from distorted initial guesses
    sketch = save_sketch(
        proj,
        {
            "id": "sk_plate",
            "name": "Mounting Plate 40x25",
            "points": [
                {"id": "p0", "x": 0.0, "y": 0.0, "fixed": True},
                {"id": "p1", "x": 33.0, "y": 4.0},
                {"id": "p2", "x": 36.0, "y": 19.0},
                {"id": "p3", "x": 2.0, "y": 22.0},
            ],
            "constraints": [
                {"type": "horizontal", "p1": "p0", "p2": "p1"},
                {"type": "distance", "p1": "p0", "p2": "p1", "value": 40.0},
                {"type": "vertical", "p1": "p1", "p2": "p2"},
                {"type": "distance", "p1": "p1", "p2": "p2", "value": 25.0},
                {"type": "horizontal", "p1": "p2", "p2": "p3"},
                {"type": "vertical", "p1": "p3", "p2": "p0"},
            ],
        },
    )
    solved = solve_sketch(sketch)
    assert solved["converged"] is True
    assert solved["max_residual_mm"] < 1e-3
    pts = {p["id"]: (p["x"], p["y"]) for p in solved["points"]}
    assert abs(pts["p1"][0] - 40.0) < 0.02 and abs(pts["p1"][1] - 0.0) < 0.02
    assert abs(pts["p2"][0] - 40.0) < 0.02 and abs(pts["p2"][1] - 25.0) < 0.02
    assert abs(pts["p3"][0] - 0.0) < 0.02 and abs(pts["p3"][1] - 25.0) < 0.02

    # Build Feature Tree: Step 1 = extrude sketch, Step 2 = boolean hole cut, Step 3 = revolve knob
    f1 = add_tree_feature(proj, kind="sketch_extrude", name="Base Plate", params={"sketch_id": "sk_plate", "part_id": "custom_plate", "height_mm": 5.0, "z_base_mm": 30.0})
    f2 = add_tree_feature(proj, kind="boolean_cut", name="Center Bore", params={"target_part_id": "custom_plate", "center_mm": [20.0, 12.5, 32.5], "size_mm": [10.0, 10.0, 10.0], "tool_shape": "cylinder"})
    f3 = add_tree_feature(proj, kind="revolve", name="Top Dial", params={"part_id": "top_dial", "x_mm": 20.0, "y_mm": 12.5, "z_mm": 35.0})

    asm_full = build_assembly(proj)
    assert asm_full.get_part("custom_plate") is not None
    assert asm_full.get_part("top_dial") is not None
    if has_manifold3d():
        # 40*25*5 = 5000 minus pi*5^2*5 (~392.7) ~= 4607 mm^3
        assert 4550.0 < asm_full.get_part("custom_plate").volume_mm3 < 4660.0

    # Edit Step 1 height from 5mm -> 8mm and verify downstream Step 2 hole cut rebuilds cleanly!
    update_tree_feature(proj, f1["id"], params={"height_mm": 8.0})
    asm_taller = build_assembly(proj)
    if has_manifold3d():
        assert asm_taller.get_part("custom_plate").volume_mm3 > 7200.0

    # Rollback to Step 1: Step 2 hole & Step 3 dial are temporarily rolled back!
    set_feature_rollback(proj, 1)
    asm_rb = build_assembly(proj)
    assert asm_rb.get_part("top_dial") is None
    if has_manifold3d():
        assert abs(asm_rb.get_part("custom_plate").volume_mm3 - 8000.0) < 10.0

    # Restore full tree & delete Step 3
    set_feature_rollback(proj, None)
    assert delete_tree_feature(proj, f3["id"]) is True
    assert build_assembly(proj).get_part("top_dial") is None
    exports = export_assembly(build_assembly(proj), proj)
    assert (proj / exports["glb"]).exists()


def test_undo_redo_stack_http_api_and_mcp(tmp_path: Path) -> None:
    proj = tmp_path / "undo_api"
    init_project(proj, name="Undoable Device", template="smart-enclosure", empty_workspace=False)

    client = TestClient(create_app(proj))
    st0 = client.get("/api/status").json()
    orig_len = st0["parameters"]["case_length_mm"]["value"]

    # Edit param -> 86mm, then -> 92mm
    r1 = client.post("/api/params", json={"updates": {"case_length_mm": 86.0}})
    assert r1.status_code == 200
    assert r1.json()["parameters"]["case_length_mm"]["value"] == 86.0
    assert r1.json()["history"]["can_undo"] is True

    r2 = client.post("/api/params", json={"updates": {"case_length_mm": 92.0}})
    assert r2.status_code == 200
    assert r2.json()["parameters"]["case_length_mm"]["value"] == 92.0

    # Undo once -> 86mm, undo twice -> original
    u1 = client.post("/api/history/undo")
    assert u1.status_code == 200
    assert u1.json()["state"]["parameters"]["case_length_mm"]["value"] == 86.0
    assert u1.json()["state"]["history"]["can_redo"] is True

    u2 = client.post("/api/history/undo")
    assert u2.status_code == 200
    assert u2.json()["state"]["parameters"]["case_length_mm"]["value"] == orig_len

    # Redo once -> 86mm
    rd1 = client.post("/api/history/redo")
    assert rd1.status_code == 200
    assert rd1.json()["state"]["parameters"]["case_length_mm"]["value"] == 86.0

    # Feature tree & sketch HTTP + MCP endpoints
    rf = client.post("/api/features", json={"kind": "chamfer_box", "name": "Bezel", "params": {"part_id": "bezel_1", "center_mm": [0, 0, 32], "size_mm": [20, 20, 4], "chamfer_mm": 1.0}})
    assert rf.status_code == 200
    rm = client.get("/api/parts/bezel_1/mesh-info")
    assert rm.status_code == 200 and rm.json()["watertight"] is True

    handler = TvashterMCPHandler(proj)
    sk_res = handler.execute_tool(
        "tvashter_sketch_solve",
        {
            "id": "mcp_sk",
            "points": [{"id": "a", "x": 0, "y": 0, "fixed": True}, {"id": "b", "x": 10, "y": 3}],
            "constraints": [{"type": "horizontal", "p1": "a", "p2": "b"}, {"type": "distance", "p1": "a", "p2": "b", "value": 20.0}],
        },
    )
    assert sk_res["converged"] is True
    assert abs(sk_res["points"][1]["x"] - 20.0) < 0.05

    ft_res = handler.execute_tool("tvashter_feature_tree", {"action": "list"})
    assert len(ft_res["features"]) == 1
    assert handler.execute_tool("tvashter_undo", {})["history"]["can_redo"] is True
    assert handler.execute_tool("tvashter_redo", {})["history"]["can_undo"] is True
