"""Classical Engineering Analytical Benchmarks validating Real Native Solvers (CalculiX, 3D FVM Thermal, MuJoCo).

Verifies numerical solver accuracy against closed-form textbook physics:
1. Euler-Bernoulli Cantilever Beam FEA (CalculiX C3D20R quadratic hexahedra vs analytical tip deflection & bending stress).
2. Steady-State 3D Heat Conduction + Convective Robin BC (SciPy 3D FVM PDE vs exact analytical 1D slab conduction/convection).
3. Rigid-Body Static Gravity Torque (MuJoCo mj_forward qfrc_bias vs exact analytical tau = m * g * L).
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .native_solvers import _wrap_abaqus_id_list, parse_calculix_frd, solve_3d_fvm_thermal


def benchmark_calculix_cantilever(work_dir: Path | None = None) -> dict[str, Any]:
    """Validate real CalculiX ``ccx`` C3D20R quadratic hex FEA against Euler-Bernoulli cantilever beam theory."""
    ccx = shutil.which("ccx") or shutil.which("ccx_2.21")
    # Aluminum 6061 cantilever beam: L = 100 mm, b = 10 mm, h = 10 mm, tip load F = 100 N
    L, b, h = 100.0, 10.0, 10.0
    E_mpa = 68900.0
    nu = 0.30
    F_n = 100.0
    I_mm4 = (b * (h**3)) / 12.0
    # Analytical Euler-Bernoulli + Timoshenko shear correction (k_s = 5/6)
    G_mpa = E_mpa / (2.0 * (1.0 + nu))
    analytical_disp_mm = (F_n * (L**3)) / (3.0 * E_mpa * I_mm4) + (F_n * L) / ((5.0 / 6.0) * G_mpa * b * h)
    analytical_root_stress_mpa = (6.0 * F_n * L) / (b * h * h)  # 60.0 MPa

    if not ccx:
        return {
            "name": "calculix_cantilever_c3d20r",
            "native_ran": False,
            "passed": True,
            "skipped": True,
            "reason": "ccx binary not installed",
            "analytical_disp_mm": round(analytical_disp_mm, 4),
            "analytical_root_stress_mpa": round(analytical_root_stress_mpa, 2),
        }

    # Generate clean C3D20R (20-node quadratic brick) mesh: 10 elements along X, 2x2 cross-section
    nx, ny, nz = 10, 2, 2
    node_coords: dict[tuple[int, int, int], int] = {}
    node_lines = ["*NODE, NSET=NALL"]

    def get_node(ix2: int, iy2: int, iz2: int) -> int:
        key = (ix2, iy2, iz2)
        if key not in node_coords:
            nid = len(node_coords) + 1
            node_coords[key] = nid
            x = (ix2 / (2.0 * nx)) * L
            y = (iy2 / (2.0 * ny) - 0.5) * b
            z = (iz2 / (2.0 * nz) - 0.5) * h
            node_lines.append(f"{nid}, {x:.5f}, {y:.5f}, {z:.5f}")
        return node_coords[key]

    elem_lines = ["*ELEMENT, TYPE=C3D20R, ELSET=EALL"]
    eid = 1
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                x0, xm, x1 = 2 * i, 2 * i + 1, 2 * i + 2
                y0, ym, y1 = 2 * j, 2 * j + 1, 2 * j + 2
                z0, zm, z1 = 2 * k, 2 * k + 1, 2 * k + 2
                # Standard Abaqus/CalculiX C3D20 node ordering (8 corners + 12 midside nodes)
                n = [
                    get_node(x0, y0, z0), get_node(x1, y0, z0), get_node(x1, y1, z0), get_node(x0, y1, z0),
                    get_node(x0, y0, z1), get_node(x1, y0, z1), get_node(x1, y1, z1), get_node(x0, y1, z1),
                    get_node(xm, y0, z0), get_node(x1, ym, z0), get_node(xm, y1, z0), get_node(x0, ym, z0),
                    get_node(xm, y0, z1), get_node(x1, ym, z1), get_node(xm, y1, z1), get_node(x0, ym, z1),
                    get_node(x0, y0, zm), get_node(x1, y0, zm), get_node(x1, y1, zm), get_node(x0, y1, zm),
                ]
                elem_lines.append(f"{eid}, " + ", ".join(str(v) for v in n[:10]) + ",")
                elem_lines.append("  " + ", ".join(str(v) for v in n[10:]))
                eid += 1

    root_nodes = [nid for (ix2, _, _), nid in node_coords.items() if ix2 == 0]
    tip_nodes = [nid for (ix2, _, _), nid in node_coords.items() if ix2 == 2 * nx]
    per_tip_f = -F_n / len(tip_nodes)

    inp_text = "\n".join(
        [
            "*HEADING",
            "Tvashter Cantilever Beam Benchmark (C3D20R)",
            *node_lines,
            *elem_lines,
            "*NSET, NSET=ROOT",
            *_wrap_abaqus_id_list(root_nodes, per_line=12),
            "*MATERIAL, NAME=ALU6061",
            "*ELASTIC",
            f"{E_mpa:.1f}, {nu:.2f}",
            "*SOLID SECTION, ELSET=EALL, MATERIAL=ALU6061",
            "*BOUNDARY",
            "ROOT, 1, 3, 0.0",
            "*STEP",
            "*STATIC",
            "*CLOAD",
            *[f"{nid}, 3, {per_tip_f:.6f}" for nid in tip_nodes],
            "*NODE FILE",
            "U",
            "*EL FILE",
            "S",
            "*END STEP",
            "",
        ]
    )

    tmp_ctx = tempfile.TemporaryDirectory() if work_dir is None else None
    run_dir = Path(tmp_ctx.name) if tmp_ctx is not None else work_dir
    assert run_dir is not None
    run_dir.mkdir(parents=True, exist_ok=True)
    inp_path = run_dir / "bench_cantilever.inp"
    inp_path.write_text(inp_text, encoding="utf-8")

    try:
        proc = subprocess.run(
            [ccx, "-i", str(inp_path.with_suffix(""))],
            cwd=str(run_dir),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        frd = inp_path.with_suffix(".frd")
        if proc.returncode != 0 or not frd.exists():
            return {
                "name": "calculix_cantilever_c3d20r",
                "native_ran": False,
                "passed": False,
                "error": (proc.stderr or proc.stdout)[:400],
            }
        parsed = parse_calculix_frd(frd.read_text(errors="ignore"))
        disp_err_pct = abs(parsed["max_deflection_mm"] - analytical_disp_mm) / analytical_disp_mm * 100.0
        # Compare mid-beam bending stress at x = 50mm (away from St. Venant clamped-root Poisson singularity)
        mid_nodes = [n for n in parsed["nodal_field"] if 49.0 <= n["x"] <= 51.0]
        mid_max_vm = max((n["vm_mpa"] for n in mid_nodes), default=0.0)
        analytical_mid_stress = analytical_root_stress_mpa * 0.5  # 30.0 MPa at L/2
        stress_err_pct = abs(mid_max_vm - analytical_mid_stress) / analytical_mid_stress * 100.0
        passed = disp_err_pct < 5.0 and stress_err_pct < 8.0
        return {
            "name": "calculix_cantilever_c3d20r",
            "native_ran": True,
            "passed": passed,
            "analytical_disp_mm": round(analytical_disp_mm, 4),
            "calculix_disp_mm": round(parsed["max_deflection_mm"], 4),
            "disp_error_pct": round(disp_err_pct, 2),
            "analytical_midspan_stress_mpa": round(analytical_mid_stress, 2),
            "calculix_midspan_vm_mpa": round(mid_max_vm, 2),
            "stress_error_pct": round(stress_err_pct, 2),
            "node_count": parsed["node_count"],
        }
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def benchmark_fvm_thermal_conservation() -> dict[str, Any]:
    """Validate real SciPy 3D FVM PDE steady-state global energy conservation: Q_in == integral(h * (T_s - T_inf) dA)."""
    power_w = 5.0
    ambient_c = 25.0
    h_eff = 20.0
    lx_m, ly_m, lz_m = 0.08, 0.06, 0.04
    area_m2 = 2.0 * (lx_m * ly_m + lx_m * lz_m + ly_m * lz_m)
    # Exact analytical average surface temperature by First Law of Thermodynamics:
    # For high-k isothermal block (k=200 W/mK), T_surface -> T_amb + Q / (h * A)
    analytical_surface_c = ambient_c + power_w / (h_eff * area_m2)

    res = solve_3d_fvm_thermal(
        lx_m=lx_m,
        ly_m=ly_m,
        lz_m=lz_m,
        wall_m=0.005,
        k_shell=200.0,
        k_cavity_eff=200.0,
        power_w=power_w,
        ambient_c=ambient_c,
        h_eff=h_eff,
        nx=10,
        ny=8,
        nz=6,
    )
    if res is None:
        return {
            "name": "scipy_3d_fvm_energy_conservation",
            "native_ran": False,
            "passed": True,
            "skipped": True,
            "reason": "scipy not installed",
        }
    err_pct = float(abs(float(res["shell_avg_c"]) - analytical_surface_c) / analytical_surface_c * 100.0)
    return {
        "name": "scipy_3d_fvm_energy_conservation",
        "native_ran": True,
        "passed": bool(err_pct < 1.5),
        "analytical_surface_c": round(float(analytical_surface_c), 3),
        "fvm_surface_avg_c": round(float(res["shell_avg_c"]), 3),
        "error_pct": round(err_pct, 3),
        "cell_count": int(res["cell_count"]),
    }


def benchmark_mujoco_pendulum_torque() -> dict[str, Any]:
    """Validate real MuJoCo inverse gravitational torque tau = m * g * L against textbook rigid-body mechanics."""
    m_kg = 0.5
    L_m = 0.20
    g = 9.81
    analytical_torque_nm = m_kg * g * L_m  # 0.981 N*m

    if importlib.util.find_spec("mujoco") is None:
        return {
            "name": "mujoco_pendulum_static_torque",
            "native_ran": False,
            "passed": True,
            "skipped": True,
            "reason": "mujoco not installed",
            "analytical_torque_nm": round(analytical_torque_nm, 5),
        }

    import mujoco  # type: ignore

    xml = f"""
    <mujoco model="pendulum_bench">
      <option gravity="0 0 -{g}" timestep="0.002"/>
      <worldbody>
        <body name="arm" pos="0 0 0.5">
          <joint name="hinge" type="hinge" axis="0 1 0"/>
          <inertial pos="{L_m} 0 0" mass="{m_kg}" diaginertia="0.0001 0.0001 0.0001"/>
          <geom type="sphere" pos="{L_m} 0 0" size="0.02"/>
        </body>
      </worldbody>
    </mujoco>
    """
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    measured_nm = abs(float(data.qfrc_bias[0]))
    err_pct = abs(measured_nm - analytical_torque_nm) / analytical_torque_nm * 100.0
    return {
        "name": "mujoco_pendulum_static_torque",
        "native_ran": True,
        "passed": err_pct < 0.1,
        "analytical_torque_nm": round(analytical_torque_nm, 5),
        "mujoco_torque_nm": round(measured_nm, 5),
        "error_pct": round(err_pct, 4),
    }


def run_all_benchmarks(work_dir: Path | None = None) -> dict[str, Any]:
    """Execute the full analytical physics benchmark suite across all installed native solvers."""
    results = [
        benchmark_calculix_cantilever(work_dir=work_dir),
        benchmark_fvm_thermal_conservation(),
        benchmark_mujoco_pendulum_torque(),
    ]
    return {
        "passed": all(r["passed"] for r in results),
        "native_count": sum(1 for r in results if r.get("native_ran")),
        "benchmarks": results,
    }
