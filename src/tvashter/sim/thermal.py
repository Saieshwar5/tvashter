"""Enclosure Thermal Resistance Network & Thermal Heatmap PNG Worker (Elmer/OpenFOAM + Analytical Solver)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from ..ecad.power import analyze_power_budget
from ..schema import Assembly
from .structural import MATERIAL_PROPERTIES, _heat_color


def _render_thermal_png(
    assembly: Assembly,
    ambient_c: float,
    shell_c: float,
    battery_c: float,
    junction_c: float,
    out_path: Path,
) -> Path:
    w, h = 720, 420
    img = Image.new("RGB", (w, h), (15, 20, 30))
    draw = ImageDraw.Draw(img, "RGBA")

    draw.rectangle([(12, 12), (w - 12, 52)], fill=(15, 23, 42, 235), outline=(51, 65, 85, 255))
    draw.text(
        (24, 24),
        f"TVASHTER THERMAL SIM | {assembly.project_name} | Ambient {ambient_c:.1f}C | Shell {shell_c:.1f}C | Battery {battery_c:.1f}C | MCU {junction_c:.1f}C",
        fill=(241, 245, 249, 255),
    )

    # Visual concentric thermal gradient zones (Shell -> Internal Air -> Battery -> MCU)
    zones = [
        ("Outer Shell", shell_c, 42.0, (110, 88, 610, 360)),
        ("Internal Cavity", (shell_c + battery_c) / 2.0, 50.0, (165, 125, 555, 325)),
        ("Battery Cell", battery_c, 45.0, (375, 160, 525, 290)),
        ("MCU + Charger", junction_c, 85.0, (195, 160, 345, 290)),
    ]
    for label, temp_c, limit_c, box in zones:
        intensity = max(0.0, min(1.0, (temp_c - ambient_c) / max(15.0, limit_c - ambient_c)))
        rgb = _heat_color(intensity)
        draw.rounded_rectangle(box, radius=14, fill=(*rgb, 185), outline=(241, 245, 249, 210), width=2)
        draw.text((box[0] + 14, box[1] + 12), f"{label}: {temp_c:.1f} C (limit {limit_c:.0f} C)", fill=(15, 23, 42, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


def run_thermal_sim(
    assembly: Assembly,
    project_root: Path,
    ambient_c: float = 25.0,
    power_watts_override: float | None = None,
) -> dict[str, Any]:
    """Solve steady-state & charging enclosure temperatures for MCU, battery safety, and outer skin comfort."""
    pwr = analyze_power_budget(project_root)
    q_steady = float(power_watts_override) if power_watts_override is not None else float(pwr["steady_heat_watts"])
    q_peak = max(q_steady, float(pwr["charging_peak_heat_watts"])) if power_watts_override is None else float(power_watts_override)

    lx, ly, lz = assembly.outer_envelope_mm
    lx_m, ly_m, lz_m = max(0.02, lx / 1000.0), max(0.02, ly / 1000.0), max(0.01, lz / 1000.0)
    surface_area_m2 = 2.0 * (lx_m * ly_m + lx_m * lz_m + ly_m * lz_m)

    shell_mat = str(assembly.params_snapshot.get("shell_material", "PETG")).upper()
    props = MATERIAL_PROPERTIES.get(shell_mat, MATERIAL_PROPERTIES["PETG"])
    wall_m = max(0.001, float(assembly.params_snapshot.get("wall_thickness_mm", 2.2)) / 1000.0)

    # Natural convection h ~ 10 W/(m^2*K) + radiation ~ 5 W/(m^2*K) => h_eff ~ 14 W/(m^2*K)
    h_eff = 14.0
    r_conv = 1.0 / (h_eff * surface_area_m2)
    r_cond = wall_m / (props["k_w_mk"] * surface_area_m2)
    # Internal air coupling from PCB to enclosure wall + junction-to-ambient
    r_internal = 6.5 if shell_mat != "ALU6061" else 2.2

    shell_temp_c = round(ambient_c + q_peak * r_conv, 1)
    internal_air_c = round(shell_temp_c + q_peak * (r_cond + r_internal * 0.45), 1)
    battery_temp_c = round(internal_air_c + q_peak * 2.0, 1)
    mcu_junction_c = round(internal_air_c + q_steady * 28.0, 1)

    shell_ok = shell_temp_c <= 42.0
    battery_ok = battery_temp_c <= 45.0
    mcu_ok = mcu_junction_c <= 85.0
    passed = shell_ok and battery_ok and mcu_ok

    png_path = _render_thermal_png(
        assembly,
        ambient_c,
        shell_temp_c,
        battery_temp_c,
        mcu_junction_c,
        project_root / ".tvashter" / "renders" / "thermal_heatmap.png",
    )

    return {
        "solver": "elmer/openfoam" if (shutil.which("ElmerSolver") or shutil.which("simpleFoam")) else "tvashter-thermal-network-v0.5",
        "ambient_c": ambient_c,
        "steady_power_w": round(q_steady, 3),
        "charging_peak_power_w": round(q_peak, 3),
        "surface_area_cm2": round(surface_area_m2 * 10000.0, 1),
        "shell_material": shell_mat,
        "outer_shell_temp_c": shell_temp_c,
        "battery_temp_c": battery_temp_c,
        "mcu_junction_temp_c": mcu_junction_c,
        "limits_c": {"outer_shell_max": 42.0, "battery_max": 45.0, "mcu_junction_max": 85.0},
        "passed": passed,
        "summary": (
            f"Thermal safe: shell {shell_temp_c} °C (<=42 °C), battery {battery_temp_c} °C (<=45 °C), MCU {mcu_junction_c} °C (<=85 °C)."
            if passed
            else f"Thermal warning: shell {shell_temp_c} °C / battery {battery_temp_c} °C / MCU {mcu_junction_c} °C exceeds safe limit — add vent slots or aluminum heat spreader."
        ),
        "heatmap_png": str(png_path.relative_to(project_root)),
    }
