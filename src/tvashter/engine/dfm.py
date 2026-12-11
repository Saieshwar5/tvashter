"""Manufacturing & Slicer DFM Worker (FDM, SLA, MJF, CNC 3-Axis) + Native Slicer CLI Wrapper."""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ..schema import Assembly, Box3D
from .shapes import triangulate_part

FAB_PRESETS: dict[str, dict[str, Any]] = {
    "DEFAULT_FDM": {
        "name": "Local FDM Printer (0.4mm Nozzle)",
        "process": "fdm",
        "bed_mm": (220.0, 220.0, 250.0),
        "min_wall_mm": 1.2,
        "max_overhang_deg": 45.0,
        "cost_per_cm3_usd": 0.06,
        "setup_fee_usd": 0.0,
        "lead_days": 0,
    },
    "JLCPCB_SLA": {
        "name": "JLCPCB 3D Printing (Resin SLA 9000R)",
        "process": "sla",
        "bed_mm": (250.0, 250.0, 250.0),
        "min_wall_mm": 0.8,
        "max_overhang_deg": 55.0,
        "cost_per_cm3_usd": 0.14,
        "setup_fee_usd": 1.50,
        "lead_days": 3,
    },
    "JLCPCB_MJF": {
        "name": "JLCPCB 3D Printing (PA12 Nylon MJF)",
        "process": "mjf",
        "bed_mm": (350.0, 260.0, 350.0),
        "min_wall_mm": 1.0,
        "max_overhang_deg": 90.0,  # Powder bed is self-supporting!
        "cost_per_cm3_usd": 0.24,
        "setup_fee_usd": 3.50,
        "lead_days": 4,
    },
    "PCBWAY_FDM": {
        "name": "PCBWay Online FDM (PETG / ABS)",
        "process": "fdm",
        "bed_mm": (300.0, 300.0, 300.0),
        "min_wall_mm": 1.4,
        "max_overhang_deg": 45.0,
        "cost_per_cm3_usd": 0.18,
        "setup_fee_usd": 2.00,
        "lead_days": 4,
    },
    "XOMETRY_CNC_3AXIS": {
        "name": "Xometry / JLCPCB 3-Axis CNC (Alu 6061-T6)",
        "process": "cnc",
        "bed_mm": (400.0, 300.0, 150.0),
        "min_wall_mm": 1.0,
        "min_internal_fillet_mm": 1.5,
        "cost_per_cm3_usd": 0.55,
        "setup_fee_usd": 18.00,
        "lead_days": 6,
    },
}


def _triangle_area(a: tuple[float, float, float], b: tuple[float, float, float], c: tuple[float, float, float]) -> float:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    cx = uy * vz - uz * vy
    cy = uz * vx - ux * vz
    cz = ux * vy - uy * vx
    return 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)


def _check_overhangs(parts: list[Box3D], max_overhang_deg: float) -> dict[str, Any]:
    """Compute exact unsupported downward-facing overhang area percentage across structural parts."""
    total_area = 0.0
    overhang_area = 0.0
    # Downward face normal with angle > max_overhang_deg from vertical Z
    # A horizontal overhang facing straight down has nz = -1.0 (90 deg overhang).
    # Threshold: nz < -sin(max_overhang_deg) AND z_min > 0.5mm (not resting on build plate!)
    nz_limit = -math.sin(math.radians(max_overhang_deg))
    affected_parts: set[str] = set()

    for part in parts:
        if part.category != "enclosure":
            continue
        z_floor = part.bounds[0][2]
        for (nx, ny, nz), v0, v1, v2 in triangulate_part(part, segments=16):
            area = _triangle_area(v0, v1, v2)
            total_area += area
            avg_z = (v0[2] + v1[2] + v2[2]) / 3.0
            # Faces sitting on the build plate (avg_z <= 0.6mm) need no supports
            if avg_z > 0.6 and nz < nz_limit and not (part.part_id == "enclosure_base" and avg_z <= z_floor + 0.5):
                overhang_area += area
                affected_parts.add(part.part_id)

    pct = round((overhang_area / total_area) * 100.0, 1) if total_area > 0 else 0.0
    return {
        "overhang_area_mm2": round(overhang_area, 1),
        "total_surface_mm2": round(total_area, 1),
        "overhang_percent": pct,
        "needs_supports": pct > 12.0 and max_overhang_deg < 89.0,
        "affected_parts": sorted(affected_parts),
    }


def _check_screwdriver_access(assembly: Assembly) -> list[dict[str, Any]]:
    """Raycast straight up (+Z) above every fastener/standoff to detect blocked tool access."""
    blocked: list[dict[str, Any]] = []
    fasteners = [p for p in assembly.parts if p.category == "fastener"]
    for f in fasteners:
        fx, fy, _ = f.center
        f_top = f.bounds[1][2]
        for other in assembly.parts:
            if other.part_id == f.part_id or other.cutaway_lift or other.category == "fastener":
                continue
            (ox0, oy0, oz0), (ox1, oy1, oz1) = other.bounds
            # Only non-detachable parts seated directly above the fastener block vertical driver access
            if oz0 >= f_top - 0.1 and ox0 <= fx <= ox1 and oy0 <= fy <= oy1:
                if other.part_id != "pcb_board":  # PCB sits on top of standoffs intentionally
                    blocked.append(
                        {
                            "fastener": f.part_id,
                            "blocked_by": other.part_id,
                            "clearance_z_mm": round(oz0 - f_top, 2),
                        }
                    )
    return blocked


def _detect_native_slicer() -> dict[str, Any]:
    for name in ("orca-slicer", "prusa-slicer", "prusaslicer"):
        found = shutil.which(name)
        if found:
            return {"installed": True, "binary": name, "path": found}
    return {"installed": False, "binary": None, "path": ""}


def run_dfm_analysis(
    assembly: Assembly,
    project_root: Path,
    preset: str = "DEFAULT_FDM",
) -> dict[str, Any]:
    """Run deterministic Manufacturing & Slicer DFM verification for a target fab process."""
    preset_key = preset.upper()
    if preset_key not in FAB_PRESETS:
        raise KeyError(f"Unknown DFM preset {preset!r}. Choose from: {list(FAB_PRESETS)}")
    spec = FAB_PRESETS[preset_key]

    slicer_info = _detect_native_slicer()
    lx, ly, lz = assembly.outer_envelope_mm
    bx, by, bz = spec["bed_mm"]
    struct_parts = [p for p in assembly.parts if p.category in ("enclosure", "fastener")]
    oversized = [
        p.part_id
        for p in struct_parts
        if p.size[0] > bx or p.size[1] > by or p.size[2] > bz
    ]
    bed_fit = len(oversized) == 0

    wall_mm = float(assembly.params_snapshot.get("wall_thickness_mm", 2.2))
    wall_ok = wall_mm >= float(spec["min_wall_mm"])

    overhangs = _check_overhangs(assembly.parts, float(spec.get("max_overhang_deg", 45.0)))
    tool_blocks = _check_screwdriver_access(assembly)

    # CNC internal fillet radius check
    cnc_issues: list[str] = []
    if spec["process"] == "cnc":
        min_r = float(spec.get("min_internal_fillet_mm", 1.5))
        sharp_parts = [
            p.part_id
            for p in assembly.parts
            if p.category == "enclosure" and p.shape == "box" and p.fillet_mm < min_r
        ]
        if sharp_parts:
            cnc_issues.append(
                f"Sharp 90° corners on {', '.join(sharp_parts[:4])}: add >= {min_r} mm internal fillets for 3-axis endmill."
            )

    # Structural volume, material mass, and cost estimation
    struct_parts = [p for p in assembly.parts if p.category in ("enclosure", "fastener")]
    struct_vol_cm3 = sum(p.volume_mm3 / 1000.0 for p in struct_parts)
    est_cost_usd = round(float(spec["setup_fee_usd"]) + struct_vol_cm3 * float(spec["cost_per_cm3_usd"]), 2)
    est_minutes = (
        max(15, int(round(20 + struct_vol_cm3 * 1.4)))
        if spec["process"] == "cnc"
        else max(20, int(round(28 + struct_vol_cm3 * (2.6 if overhangs["needs_supports"] else 2.2))))
    )

    checks = [
        {
            "name": "bed_envelope_fit",
            "status": "PASS" if bed_fit else "FAIL",
            "summary": f"Part envelope {lx}×{ly}×{lz} mm fits {bx}×{by}×{bz} mm build volume." if bed_fit else f"Exceeds {spec['name']} build envelope ({bx}×{by}×{bz} mm).",
        },
        {
            "name": "process_min_wall",
            "status": "PASS" if wall_ok else "FAIL",
            "summary": f"Wall thickness {wall_mm:.1f} mm meets >= {spec['min_wall_mm']} mm requirement for {spec['process'].upper()}.",
        },
        {
            "name": "overhang_supports",
            "status": "WARN" if overhangs["needs_supports"] else "PASS",
            "summary": (
                f"{overhangs['overhang_percent']}% overhang area (> {spec.get('max_overhang_deg', 45)}°) — auto-supports recommended."
                if overhangs["needs_supports"]
                else f"Self-supporting geometry ({overhangs['overhang_percent']}% overhang area)."
            ),
        },
        {
            "name": "screwdriver_access",
            "status": "WARN" if tool_blocks else "PASS",
            "summary": (
                "Clear vertical driver access to all mounting fasteners."
                if not tool_blocks
                else f"{len(tool_blocks)} fastener(s) have vertical obstruction above head."
            ),
        },
    ]

    if spec["process"] == "cnc":
        checks.append(
            {
                "name": "cnc_tool_fillets",
                "status": "WARN" if cnc_issues else "PASS",
                "summary": cnc_issues[0] if cnc_issues else "All structural pockets compatible with 3-axis endmill fillets.",
            }
        )

    # Optionally run real native slicer metadata check if installed and STL exists
    native_slicer_note = ""
    stl_path = project_root / ".tvashter" / "build" / "enclosure.stl"
    if slicer_info["installed"] and stl_path.exists() and spec["process"] == "fdm":
        try:
            proc = subprocess.run(
                [slicer_info["path"], "--info", str(stl_path)],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0:
                native_slicer_note = proc.stdout.strip()[:300]
        except (OSError, subprocess.SubprocessError):
            pass

    return {
        "preset": preset_key,
        "preset_name": spec["name"],
        "process": spec["process"],
        "passed": all(c["status"] != "FAIL" for c in checks),
        "structural_volume_cm3": round(struct_vol_cm3, 2),
        "estimated_cost_usd": est_cost_usd,
        "estimated_minutes": est_minutes,
        "lead_days": spec["lead_days"],
        "overhangs": overhangs,
        "tool_access_blocks": tool_blocks,
        "slicer_cli": slicer_info,
        "native_slicer_note": native_slicer_note,
        "checks": checks,
    }
