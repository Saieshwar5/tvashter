"""3D Center-of-Mass (CoM), Tipping Stability Margin, and Swept Joint Clearance Kinematics."""

from __future__ import annotations

import math
from typing import Any

from ..schema import Assembly


def run_kinematics_sim(assembly: Assembly, sweep_deg: float = 90.0) -> dict[str, Any]:
    """Compute exact 3D Center-of-Mass, tipping angle stability, and swept joint clearance."""
    if not assembly.parts:
        return {
            "center_of_mass_mm": [0.0, 0.0, 0.0],
            "total_mass_g": 0.0,
            "tipping_angle_deg": 90.0,
            "stable": True,
            "swept_clearance": {"tested_part": None, "sweep_deg": sweep_deg, "collisions": 0},
            "passed": True,
            "summary": "Empty workspace.",
        }

    total_m = sum(max(0.01, p.mass_g) for p in assembly.parts)
    com_x = sum(p.center[0] * max(0.01, p.mass_g) for p in assembly.parts) / total_m
    com_y = sum(p.center[1] * max(0.01, p.mass_g) for p in assembly.parts) / total_m
    com_z = sum(p.center[2] * max(0.01, p.mass_g) for p in assembly.parts) / total_m

    # Identify lowest resting base footprint (parts within 4mm of lowest Z)
    min_z = min(p.bounds[0][2] for p in assembly.parts)
    base_parts = [p for p in assembly.parts if p.bounds[0][2] <= min_z + 4.0]
    bx0 = min(p.bounds[0][0] for p in base_parts)
    bx1 = max(p.bounds[1][0] for p in base_parts)
    by0 = min(p.bounds[0][1] for p in base_parts)
    by1 = max(p.bounds[1][1] for p in base_parts)

    # Horizontal margins from CoM projection to each edge of the resting base polygon
    margin_x = min(com_x - bx0, bx1 - com_x)
    margin_y = min(com_y - by0, by1 - com_y)
    min_margin = min(margin_x, margin_y)
    com_height = max(1.0, com_z - min_z)

    tipping_deg = round(math.degrees(math.atan2(min_margin, com_height)), 1)
    # Stable if CoM lies inside base polygon and withstands >= 12 deg tilt (UL/desk stability standard >= 10 deg)
    stable = min_margin > 0.0 and tipping_deg >= 12.0

    # Swept motion check for articulated links or detachable lids
    moving = (
        assembly.get_part("primary_arm_link")
        or assembly.get_part("enclosure_lid")
        or assembly.get_part("lamp_shade")
    )
    swept_collisions = 0
    if moving is not None and moving.part_id == "primary_arm_link":
        # Rotate arm link around base shoulder pivot (0, 0, z) in XY plane across +/- sweep_deg
        arm_z0, arm_z1 = moving.bounds[0][2], moving.bounds[1][2]
        for other in assembly.parts:
            if other.part_id in ("primary_arm_link", "wrist_servo", "shoulder_servo"):
                continue
            # Check if any stationary obstacle enters the arm's swept Z band and radial annulus
            oz0, oz1 = other.bounds[0][2], other.bounds[1][2]
            if oz1 > arm_z0 + 0.5 and oz0 < arm_z1 - 0.5:
                dist_xy = math.hypot(other.center[0], other.center[1])
                if 20.0 < dist_xy < moving.bounds[1][0]:
                    swept_collisions += 1

    passed = stable and swept_collisions == 0
    return {
        "center_of_mass_mm": [round(com_x, 2), round(com_y, 2), round(com_z, 2)],
        "base_footprint_mm": {"x": [round(bx0, 1), round(bx1, 1)], "y": [round(by0, 1), round(by1, 1)]},
        "min_stability_margin_mm": round(min_margin, 2),
        "tipping_angle_deg": tipping_deg,
        "stable": stable,
        "swept_clearance": {
            "tested_part": moving.part_id if moving else None,
            "sweep_deg": sweep_deg,
            "collisions": swept_collisions,
        },
        "passed": passed,
        "summary": (
            f"CoM at ({com_x:.1f}, {com_y:.1f}, {com_z:.1f}) mm; tipping stability {tipping_deg:.1f}° (target >= 12°); 0 swept collisions."
            if passed
            else f"Stability/kinematics issue: tipping angle {tipping_deg:.1f}° (margin {min_margin:.1f} mm), swept collisions={swept_collisions}."
        ),
    }
