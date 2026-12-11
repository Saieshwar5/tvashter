"""Tvashter Physics Simulation & Photoreal Studio Render Suite."""

from .benchmarks import (
    benchmark_calculix_cantilever,
    benchmark_fvm_thermal_conservation,
    benchmark_mujoco_pendulum_torque,
    run_all_benchmarks,
)
from .blender_render import render_studio_showcase
from .kinematics import run_kinematics_sim
from .native_solvers import (
    generate_blender_turntable_script,
    parse_calculix_frd,
    run_calculix_volumetric_fea,
    run_elmer_cfd_thermal,
    run_industrial_sim_suite,
    run_mujoco_dynamics,
    solve_3d_fvm_thermal,
)
from .structural import MATERIAL_PROPERTIES, run_structural_sim
from .thermal import run_thermal_sim

__all__ = [
    "MATERIAL_PROPERTIES",
    "benchmark_calculix_cantilever",
    "benchmark_fvm_thermal_conservation",
    "benchmark_mujoco_pendulum_torque",
    "generate_blender_turntable_script",
    "parse_calculix_frd",
    "render_studio_showcase",
    "run_all_benchmarks",
    "run_calculix_volumetric_fea",
    "run_elmer_cfd_thermal",
    "run_industrial_sim_suite",
    "run_kinematics_sim",
    "run_mujoco_dynamics",
    "run_structural_sim",
    "run_thermal_sim",
    "solve_3d_fvm_thermal",
]
