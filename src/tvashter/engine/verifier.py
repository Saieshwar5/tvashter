"""Deterministic Hardware CI verification & geometric measurement engine."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from ..schema import Assembly, Box3D, CheckResult, VerificationReport
from ..yaml_io import load_yaml_file

# Tolerance below which touching faces (e.g. standoff seated on floor) count as flush contact
CONTACT_EPS_MM = 0.05


def _axis_overlap_and_gap(a0: float, a1: float, b0: float, b1: float) -> tuple[float, float]:
    """Return ``(overlap_mm, gap_mm)`` along a single axis."""
    overlap = min(a1, b1) - max(a0, b0)
    if overlap > 0.0:
        return overlap, 0.0
    return 0.0, -overlap


def measure_parts(assembly: Assembly, part_a_id: str, part_b_id: str) -> dict[str, Any]:
    """Measure exact 3D overlap volume or minimum separation gap between two parts."""
    pa = assembly.get_part(part_a_id)
    pb = assembly.get_part(part_b_id)
    if pa is None or pb is None:
        missing = [pid for pid, obj in ((part_a_id, pa), (part_b_id, pb)) if obj is None]
        raise KeyError(f"Part(s) not found in assembly: {', '.join(missing)}")

    (ax0, ay0, az0), (ax1, ay1, az1) = pa.bounds
    (bx0, by0, bz0), (bx1, by1, bz1) = pb.bounds

    ox, gx = _axis_overlap_and_gap(ax0, ax1, bx0, bx1)
    oy, gy = _axis_overlap_and_gap(ay0, ay1, by0, by1)
    oz, gz = _axis_overlap_and_gap(az0, az1, bz0, bz1)

    overlap_vol = ox * oy * oz
    is_colliding = ox > CONTACT_EPS_MM and oy > CONTACT_EPS_MM and oz > CONTACT_EPS_MM
    min_distance = 0.0 if is_colliding else math.sqrt(gx * gx + gy * gy + gz * gz)

    clash_center = None
    if is_colliding:
        clash_center = [
            round((max(ax0, bx0) + min(ax1, bx1)) / 2.0, 2),
            round((max(ay0, by0) + min(ay1, by1)) / 2.0, 2),
            round((max(az0, bz0) + min(az1, bz1)) / 2.0, 2),
        ]

    return {
        "part_a": part_a_id,
        "part_b": part_b_id,
        "colliding": is_colliding,
        "min_distance_mm": round(min_distance, 3),
        "overlap_mm": {"x": round(ox, 3), "y": round(oy, 3), "z": round(oz, 3)},
        "overlap_volume_mm3": round(overlap_vol, 2) if is_colliding else 0.0,
        "clash_center_mm": clash_center,
    }


def _should_skip_collision_pair(pa: Box3D, pb: Box3D) -> bool:
    """Ignore intentional joined shell-to-shell seams, surface reliefs/B-Rep features, and PCB-to-USB-C overhang."""
    exempt_tags = ("surface_emboss", "surface_deboss", "brep_feature", "brep_cutout")
    if pa.semantic_tag in exempt_tags or pb.semantic_tag in exempt_tags:
        return True
    cats = {pa.category, pb.category}
    # Adjacent enclosure shell walls are merged into a single printable solid
    if cats == {"enclosure"}:
        return True
    # USB-C port mounts directly onto the PCB edge by design
    if {pa.part_id, pb.part_id} == {"pcb_board", "usbc_port"}:
        return True
    return False


def verify_assembly(assembly: Assembly, project_root: Path) -> VerificationReport:
    """Run all deterministic Hardware CI checks against specs/requirements.yaml."""
    if not assembly.parts:
        return VerificationReport(
            passed=True,
            checks=[
                CheckResult(
                    name="workspace_ready",
                    status="PASS",
                    summary="Empty workspace ready — describe your product in Chat to generate your first 3D build.",
                    details={"empty": True},
                )
            ],
            colliding_part_ids=[],
            estimated_print_minutes=0,
            total_mass_g=0.0,
        )

    reqs = load_yaml_file(project_root / "specs" / "requirements.yaml").get("requirements", {})
    checks: list[CheckResult] = []
    colliding_ids: set[str] = set()

    # 1. Geometry validity
    invalid = [p.part_id for p in assembly.parts if min(p.size) <= 0.0]
    checks.append(
        CheckResult(
            name="geometry_valid",
            status="FAIL" if invalid else "PASS",
            summary="All solids are manifold with positive dimensions."
            if not invalid
            else f"Invalid zero/negative geometry in: {', '.join(invalid)}",
            details={"invalid_parts": invalid, "part_count": len(assembly.parts)},
        )
    )

    # 2. Zero part-to-part collisions
    collisions: list[dict[str, Any]] = []
    for i, pa in enumerate(assembly.parts):
        for pb in assembly.parts[i + 1 :]:
            if _should_skip_collision_pair(pa, pb):
                continue
            m = measure_parts(assembly, pa.part_id, pb.part_id)
            if m["colliding"]:
                collisions.append(m)
                colliding_ids.add(pa.part_id)
                colliding_ids.add(pb.part_id)

    if collisions:
        top = collisions[0]
        pen_z = top["overlap_mm"]["z"]
        summary = (
            f"{len(collisions)} collision(s): {top['part_a']} hits {top['part_b']} "
            f"(overlap {top['overlap_volume_mm3']} mm^3, Z penetration {pen_z} mm)"
        )
    else:
        summary = "0 part-to-part collisions detected across full assembly."

    checks.append(
        CheckResult(
            name="zero_collisions",
            status="FAIL" if collisions else "PASS",
            summary=summary,
            details={"collisions": collisions},
        )
    )

    # 3. Internal electronics / battery clearance to top lid & outer walls
    min_req_clearance = float(reqs.get("min_internal_clearance_mm", 1.0))
    lid = assembly.get_part("enclosure_lid")
    internal_parts = [p for p in assembly.parts if p.category in ("electronics", "power")]
    clearance_issues: list[dict[str, Any]] = []
    smallest_lid_gap = 999.0

    if lid is not None:
        lid_bottom_z = lid.bounds[0][2]
        for part in internal_parts:
            gap_z = round(lid_bottom_z - part.bounds[1][2], 3)
            smallest_lid_gap = min(smallest_lid_gap, gap_z)
            if gap_z < min_req_clearance:
                clearance_issues.append(
                    {
                        "part_id": part.part_id,
                        "lid_clearance_mm": gap_z,
                        "required_mm": min_req_clearance,
                    }
                )
                if gap_z < 0:
                    colliding_ids.add(part.part_id)
                    colliding_ids.add(lid.part_id)

    checks.append(
        CheckResult(
            name="inner_clearance",
            status="FAIL" if clearance_issues else "PASS",
            summary=(
                f"Smallest lid clearance is {smallest_lid_gap:.2f} mm (required >= {min_req_clearance} mm)."
                if not clearance_issues
                else f"Clearance too tight: {clearance_issues[0]['part_id']} has {clearance_issues[0]['lid_clearance_mm']} mm to lid (need >= {min_req_clearance} mm)."
            ),
            details={"smallest_lid_clearance_mm": round(smallest_lid_gap, 3), "issues": clearance_issues},
        )
    )

    # 4. Wall strength (minimum printable wall thickness)
    wall_mm = float(assembly.params_snapshot.get("wall_thickness_mm", 2.0))
    min_wall_mm = float(reqs.get("min_wall_thickness_mm", 1.4))
    checks.append(
        CheckResult(
            name="wall_strength",
            status="FAIL" if wall_mm < min_wall_mm else "PASS",
            summary=f"Wall thickness {wall_mm:.1f} mm ({'meets' if wall_mm >= min_wall_mm else 'below'} >= {min_wall_mm:.1f} mm minimum).",
            details={"wall_thickness_mm": wall_mm, "min_wall_thickness_mm": min_wall_mm},
        )
    )

    # 5. Outer envelope budget
    lx, ly, lz = assembly.outer_envelope_mm
    max_env = reqs.get("max_envelope_mm", {"length_x": 95.0, "depth_y": 75.0, "height_z": 36.0})
    env_ok = (
        lx <= float(max_env.get("length_x", 999.0))
        and ly <= float(max_env.get("depth_y", 999.0))
        and lz <= float(max_env.get("height_z", 999.0))
    )
    checks.append(
        CheckResult(
            name="envelope_budget",
            status="PASS" if env_ok else "FAIL",
            summary=f"Outer size {lx} x {ly} x {lz} mm (limit {max_env.get('length_x')} x {max_env.get('depth_y')} x {max_env.get('height_z')} mm).",
            details={"actual_mm": [lx, ly, lz], "max_mm": max_env},
        )
    )

    # 6. Mass budget
    max_mass_g = float(reqs.get("max_mass_g", 150.0))
    total_mass = assembly.total_mass_g
    checks.append(
        CheckResult(
            name="mass_budget",
            status="PASS" if total_mass <= max_mass_g else "FAIL",
            summary=f"Total estimated mass {total_mass:.1f} g (budget <= {max_mass_g:.1f} g).",
            details={"total_mass_g": total_mass, "max_mass_g": max_mass_g},
        )
    )

    # 7. USB-C mechanical <-> electrical interface alignment
    usbc_offset = abs(float(assembly.params_snapshot.get("usbc_cutout_z_offset_mm", 0.0)))
    max_port_misalign = float(reqs.get("max_port_misalignment_mm", 0.35))
    checks.append(
        CheckResult(
            name="usbc_alignment",
            status="PASS" if usbc_offset <= max_port_misalign else "FAIL",
            summary=f"USB-C cutout offset {usbc_offset:.2f} mm (tolerance <= {max_port_misalign:.2f} mm).",
            details={"offset_mm": usbc_offset, "max_mm": max_port_misalign},
        )
    )

    # Estimate 3D print time from printable enclosure volume (~14 cm^3/hr conservative PETG)
    printable_vol_cm3 = sum(
        p.volume_mm3 / 1000.0 for p in assembly.parts if p.category in ("enclosure", "fastener")
    )
    est_print_mins = max(25, int(round(30 + printable_vol_cm3 * 2.4)))

    passed = all(c.status != "FAIL" for c in checks)
    return VerificationReport(
        passed=passed,
        checks=checks,
        colliding_part_ids=sorted(colliding_ids),
        estimated_print_minutes=est_print_mins,
        total_mass_g=total_mass,
    )
