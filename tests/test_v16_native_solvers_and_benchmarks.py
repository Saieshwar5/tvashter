"""Real Native Solver Validation & Classical Analytical Benchmarks (Tvashter v1.6).

Runs REAL CalculiX `ccx`, REAL `gmsh`, REAL SciPy 3D FVM thermal PDE, REAL `mujoco`,
REAL `build123d` OpenCascade STEP, REAL `blender` Cycles headless render, and REAL `pdftotext`
whenever installed — and validates numerical accuracy against closed-form textbook physics.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from tvashter.engine import build_assembly, export_assembly
from tvashter.engine.brep import add_brep_feature, compile_build123d_step
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.server import create_app
from tvashter.sim import (
    benchmark_calculix_cantilever,
    benchmark_fvm_thermal_conservation,
    benchmark_mujoco_pendulum_torque,
    render_studio_showcase,
    run_all_benchmarks,
    run_calculix_volumetric_fea,
    run_elmer_cfd_thermal,
    run_mujoco_dynamics,
)
from tvashter.workspace import init_project


def test_analytical_physics_benchmarks_against_real_solvers(tmp_path: Path) -> None:
    """Prove numerical accuracy of CalculiX FEA, SciPy 3D FVM thermal, and MuJoCo dynamics."""
    # 1. Real CalculiX C3D20R cantilever beam vs Euler-Bernoulli/Timoshenko analytical
    fea_b = benchmark_calculix_cantilever(work_dir=tmp_path / "ccx_bench")
    assert fea_b["passed"] is True, f"CalculiX benchmark failed: {fea_b}"
    if shutil.which("ccx"):
        assert fea_b["native_ran"] is True
        assert fea_b["disp_error_pct"] < 5.0
        assert fea_b["stress_error_pct"] < 8.0

    # 2. Real SciPy 3D Finite-Volume steady-state energy conservation vs First Law analytical
    fvm_b = benchmark_fvm_thermal_conservation()
    assert fvm_b["passed"] is True, f"3D FVM benchmark failed: {fvm_b}"
    if importlib.util.find_spec("scipy"):
        assert fvm_b["native_ran"] is True
        assert fvm_b["error_pct"] < 1.5

    # 3. Real MuJoCo static gravity torque vs analytical tau = m * g * L
    mj_b = benchmark_mujoco_pendulum_torque()
    assert mj_b["passed"] is True, f"MuJoCo benchmark failed: {mj_b}"
    if importlib.util.find_spec("mujoco"):
        assert mj_b["native_ran"] is True
        assert mj_b["error_pct"] < 0.1

    # Aggregated benchmark runner
    all_b = run_all_benchmarks(work_dir=tmp_path / "all_bench")
    assert all_b["passed"] is True


def test_real_native_solvers_across_all_five_templates(tmp_path: Path) -> None:
    """Execute real Gmsh + CalculiX + 3D FVM + MuJoCo across all 5 product templates."""
    templates = [
        ("smart-enclosure", 25.0),
        ("desk-lamp", 12.0),
        ("mini-drone-frame", 15.0),
        ("robot-arm-link", 10.0),
        ("cnc-bracket", 40.0),
    ]
    for tpl, load_n in templates:
        proj = tmp_path / tpl
        init_project(proj, name=f"Real {tpl}", template=tpl, empty_workspace=False)
        asm = build_assembly(proj)

        fea = run_calculix_volumetric_fea(asm, proj, load_n=load_n, use_native_cli=True)
        assert fea["node_count"] > 20
        assert fea["max_von_mises_mpa"] > 0.0
        assert fea["min_safety_factor"] > 0.0
        assert (proj / fea["field_path"]).exists()
        field = json.loads((proj / fea["field_path"]).read_text(encoding="utf-8"))
        assert len(field["nodes"]) == fea["node_count"]
        if shutil.which("ccx"):
            assert fea["native_ran"] is True, f"CalculiX did not run natively for {tpl}: {fea}"
            assert fea["engine"] == "calculix-ccx"
        if shutil.which("gmsh"):
            assert fea["native_gmsh_ran"] is True
            assert fea["gmsh_element_count"] > 0

        cfd = run_elmer_cfd_thermal(asm, proj, power_w=1.8, ambient_c=25.0, airflow_m_s=0.15)
        assert cfd["passed"] is True
        if importlib.util.find_spec("scipy"):
            assert cfd["fvm_3d_solved"] is True
            assert cfd["fvm_cell_count"] >= 480
            assert (proj / cfd["field_path"]).exists()

        dyn = run_mujoco_dynamics(asm, proj, payload_g=120.0, sim_steps=100)
        assert dyn["passed"] is True, f"MuJoCo failed for {tpl}: {dyn}"
        if importlib.util.find_spec("mujoco"):
            assert dyn["native_mujoco_ran"] is True
            assert dyn["engine"] == "mujoco-native"
            assert dyn["mujoco_stable"] is True
            assert len(dyn["mujoco_com_mm"]) == 3


def test_real_blender_cycles_render_and_build123d_occt_step(tmp_path: Path) -> None:
    """Verify real Blender 4.x headless Cycles PNG rendering and real build123d OpenCascade STEP export."""
    proj = tmp_path / "render_occt"
    init_project(proj, name="Showcase Device", template="smart-enclosure", empty_workspace=False)
    add_brep_feature(proj, kind="screw_boss", part_id="enclosure_base", params={"heat_set_insert": "M3", "x_mm": -20.0, "y_mm": -12.0})
    add_brep_feature(proj, kind="cutout", part_id="wall_front", params={"face": "front", "width_mm": 12.0, "height_mm": 6.0})
    asm = build_assembly(proj)
    export_assembly(asm, proj)

    # Real OpenCascade NURBS STEP via build123d if installed
    occt_step = proj / ".tvashter" / "build" / "assembly_occt.step"
    b3d_res = compile_build123d_step(asm, proj, occt_step)
    if importlib.util.find_spec("build123d"):
        assert b3d_res["exported_occt"] is True, f"build123d STEP export failed: {b3d_res}"
        assert b3d_res["engine"] == "build123d-occt"
        assert occt_step.exists() and occt_step.stat().st_size > 1000

    # Real Blender Cycles headless PNG render if installed (fast_preview=True -> 640x360, 8 samples)
    ren = render_studio_showcase(asm, proj, use_blender=True, fast_preview=True)
    hero_png = proj / ren["hero_png"]
    assert hero_png.exists() and hero_png.stat().st_size > 2000
    if shutil.which("blender"):
        assert ren["engine"] == "blender-cycles"


def test_benchmark_and_field_endpoints_and_mcp(tmp_path: Path) -> None:
    proj = tmp_path / "api_bench"
    init_project(proj, name="Bench API Device", template="smart-enclosure", empty_workspace=False)

    client = TestClient(create_app(proj))
    r_b = client.get("/api/sim/benchmarks")
    assert r_b.status_code == 200
    assert r_b.json()["passed"] is True

    r_fea = client.get("/api/sim/fields?kind=fea")
    assert r_fea.status_code == 200
    assert len(r_fea.json()["nodes"]) > 20

    r_th = client.get("/api/sim/fields?kind=thermal")
    assert r_th.status_code == 200
    if importlib.util.find_spec("scipy"):
        assert len(r_th.json()["nodes"]) >= 480

    handler = TvashterMCPHandler(proj)
    mcp_res = handler.execute_tool("tvashter_run_benchmarks", {})
    assert mcp_res["passed"] is True
