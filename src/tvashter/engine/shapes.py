"""Rich 3D parametric shape triangulator and 5 Universal Physical Product Templates."""

from __future__ import annotations

import math
from typing import Any

from ..library.parts import instantiate_library_part
from ..schema import Box3D


def _normalize(v: tuple[float, float, float]) -> tuple[float, float, float]:
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if length < 1e-9:
        return (0.0, 0.0, 1.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def _tri_normal(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    c: tuple[float, float, float],
) -> tuple[float, float, float]:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    return _normalize((uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx))


def triangulate_part(
    part: Box3D,
    segments: int = 24,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Return list of ``(normal, v0, v1, v2)`` millimeter triangles for any Box3D shape."""
    # 1. Imported external STL/OBJ or real CSG boolean triangle mesh
    if part.shape in ("imported_mesh", "csg_mesh") and part.mesh_triangles:
        tris = []
        for tri in part.mesh_triangles:
            if len(tri) == 3:
                a = (float(tri[0][0]), float(tri[0][1]), float(tri[0][2]))
                b = (float(tri[1][0]), float(tri[1][1]), float(tri[1][2]))
                c = (float(tri[2][0]), float(tri[2][1]), float(tri[2][2]))
                tris.append((_tri_normal(a, b, c), a, b, c))
        if tris:
            return tris

    cx, cy, cz = part.center
    sx, sy, sz = part.size
    (x0, y0, z0), (x1, y1, z1) = part.bounds

    # 2. Cylinder or tapered cone frustum
    if part.shape in ("cylinder", "cone"):
        rx_bot, ry_bot = sx / 2.0, sy / 2.0
        ratio = part.top_radius_ratio if part.shape == "cone" else 1.0
        rx_top, ry_top = max(0.05, rx_bot * ratio), max(0.05, ry_bot * ratio)
        tris = []
        top_c = (cx, cy, z1)
        bot_c = (cx, cy, z0)
        for i in range(segments):
            a0 = (2.0 * math.pi * i) / segments
            a1 = (2.0 * math.pi * (i + 1)) / segments
            b0 = (cx + rx_bot * math.cos(a0), cy + ry_bot * math.sin(a0), z0)
            b1 = (cx + rx_bot * math.cos(a1), cy + ry_bot * math.sin(a1), z0)
            t0 = (cx + rx_top * math.cos(a0), cy + ry_top * math.sin(a0), z1)
            t1 = (cx + rx_top * math.cos(a1), cy + ry_top * math.sin(a1), z1)
            # Side quad (2 tris)
            tris.append((_tri_normal(b0, b1, t1), b0, b1, t1))
            tris.append((_tri_normal(b0, t1, t0), b0, t1, t0))
            # Top cap & bottom cap
            tris.append(((0.0, 0.0, 1.0), top_c, t0, t1))
            tris.append(((0.0, 0.0, -1.0), bot_c, b1, b0))
        return tris

    # 3. Hollow cylindrical tube (bearing, heat-set insert, LED ring, lamp stem)
    if part.shape == "tube":
        r_out_x, r_out_y = sx / 2.0, sy / 2.0
        wall = max(0.4, min(part.wall_mm or (min(r_out_x, r_out_y) * 0.35), min(r_out_x, r_out_y) * 0.85))
        r_in_x, r_in_y = max(0.2, r_out_x - wall), max(0.2, r_out_y - wall)
        tris = []
        for i in range(segments):
            a0 = (2.0 * math.pi * i) / segments
            a1 = (2.0 * math.pi * (i + 1)) / segments
            ca0, sa0 = math.cos(a0), math.sin(a0)
            ca1, sa1 = math.cos(a1), math.sin(a1)
            ob0 = (cx + r_out_x * ca0, cy + r_out_y * sa0, z0)
            ob1 = (cx + r_out_x * ca1, cy + r_out_y * sa1, z0)
            ot0 = (cx + r_out_x * ca0, cy + r_out_y * sa0, z1)
            ot1 = (cx + r_out_x * ca1, cy + r_out_y * sa1, z1)
            ib0 = (cx + r_in_x * ca0, cy + r_in_y * sa0, z0)
            ib1 = (cx + r_in_x * ca1, cy + r_in_y * sa1, z0)
            it0 = (cx + r_in_x * ca0, cy + r_in_y * sa0, z1)
            it1 = (cx + r_in_x * ca1, cy + r_in_y * sa1, z1)
            # Outer wall
            tris.append((_tri_normal(ob0, ob1, ot1), ob0, ob1, ot1))
            tris.append((_tri_normal(ob0, ot1, ot0), ob0, ot1, ot0))
            # Inner bore wall (normals facing inward)
            tris.append((_tri_normal(ib1, ib0, it0), ib1, ib0, it0))
            tris.append((_tri_normal(ib1, it0, it1), ib1, it0, it1))
            # Top & bottom annular rings
            tris.append(((0.0, 0.0, 1.0), it0, ot0, ot1))
            tris.append(((0.0, 0.0, 1.0), it0, ot1, it1))
            tris.append(((0.0, 0.0, -1.0), ob0, ib0, ib1))
            tris.append(((0.0, 0.0, -1.0), ob0, ib1, ob1))
        return tris

    # 4. Rounded / chamfered rectangular prism (vertical corners filleted in XY)
    if part.shape == "rounded_box" and part.fillet_mm > 0.05:
        r = min(part.fillet_mm, sx * 0.42, sy * 0.42)
        corner_steps = 4
        corners = [
            (x1 - r, y1 - r, 0.0, math.pi / 2.0),
            (x0 + r, y1 - r, math.pi / 2.0, math.pi),
            (x0 + r, y0 + r, math.pi, 1.5 * math.pi),
            (x1 - r, y0 + r, 1.5 * math.pi, 2.0 * math.pi),
        ]
        ring: list[tuple[float, float]] = []
        for ox, oy, a_start, a_end in corners:
            for k in range(corner_steps + 1):
                ang = a_start + (a_end - a_start) * (k / corner_steps)
                ring.append((ox + r * math.cos(ang), oy + r * math.sin(ang)))
        tris = []
        n = len(ring)
        top_c = (cx, cy, z1)
        bot_c = (cx, cy, z0)
        for i in range(n):
            p0 = ring[i]
            p1 = ring[(i + 1) % n]
            b0, b1 = (p0[0], p0[1], z0), (p1[0], p1[1], z0)
            t0, t1 = (p0[0], p0[1], z1), (p1[0], p1[1], z1)
            tris.append((_tri_normal(b0, b1, t1), b0, b1, t1))
            tris.append((_tri_normal(b0, t1, t0), b0, t1, t0))
            tris.append(((0.0, 0.0, 1.0), top_c, t0, t1))
            tris.append(((0.0, 0.0, -1.0), bot_c, b1, b0))
        return tris

    # 5. Standard axis-aligned Box3D (12 triangles)
    faces = [
        ((0.0, 0.0, 1.0), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
        ((0.0, 0.0, -1.0), [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)]),
        ((0.0, 1.0, 0.0), [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)]),
        ((0.0, -1.0, 0.0), [(x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (x0, y0, z0)]),
        ((1.0, 0.0, 0.0), [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),
        ((-1.0, 0.0, 0.0), [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)]),
    ]
    tris = []
    for norm, v in faces:
        tris.append((norm, v[0], v[1], v[2]))
        tris.append((norm, v[0], v[2], v[3]))
    return tris


# ===================== 5 UNIVERSAL DOMAIN PRODUCT TEMPLATES =====================

TEMPLATE_CATALOG: dict[str, dict[str, Any]] = {
    "smart-enclosure": {
        "name": "Smart IoT Air Quality Monitor",
        "domain": "Smart IoT / Electronics",
        "description": "Rounded PETG enclosure with ESP32-S3 PCB, USB-C cutout, LiPo/18650 battery bay, standoffs, and optional embossed logo.",
    },
    "desk-lamp": {
        "name": "Minimalist Smart Desk Lamp",
        "domain": "Consumer Industrial Design",
        "description": "Weighted cylindrical base, brushed aluminum stem, rotary dimmer knob, 12-LED ring, and tapered frosted diffuser shade.",
    },
    "mini-drone-frame": {
        "name": "Quadcopter Mini Drone Frame",
        "domain": "3D-Printed Mechanical / Aerial",
        "description": "Rigid X-frame chassis with 4 motor arms, four 2204 brushless motors, central flight stack, and under-slung LiPo bay.",
    },
    "robot-arm-link": {
        "name": "2-DOF Robotic Arm Link",
        "domain": "Robotics & Moving Machines",
        "description": "Turntable base with 608ZZ bearing, MG996R high-torque shoulder servo, clevis arm link, and SG90 wrist actuator.",
    },
    "cnc-bracket": {
        "name": "Precision CNC Aluminum 6061 Motor Bracket",
        "domain": "Precision CNC Metal",
        "description": "Machined 6061-T6 L-bracket with gusset ribs, NEMA 17 stepper motor, and M3 socket cap fasteners.",
    },
}


def build_desk_lamp_parts(params: dict[str, Any], locks: dict[str, bool]) -> list[Box3D]:
    """Domain 2: Consumer Industrial Design Smart Desk Lamp."""
    base_d = float(params.get("base_diameter_mm", 110.0))
    base_h = float(params.get("base_height_mm", 22.0))
    stem_h = float(params.get("stem_height_mm", 165.0))
    shade_d = float(params.get("shade_diameter_mm", 125.0))
    shade_h = float(params.get("shade_height_mm", 78.0))
    wall = float(params.get("wall_thickness_mm", 3.0))

    stem_z0 = base_h
    led_z = base_h + stem_h + 1.65  # LED ring (3.2mm tall) seated cleanly atop lamp_stem
    shade_z0 = base_h + stem_h + 3.4  # Hollow diffuser shade begins cleanly above LED ring
    # Realistic hollow shell masses (not solid boulders)
    base_mass_g = round((math.pi * base_d * base_h * wall + math.pi * (base_d / 2.0) ** 2 * wall * 2.0) / 1000.0 * 2.70 + 180.0, 1)
    shade_r_avg = (shade_d / 2.0) * 0.79
    shade_mass_g = round((2.0 * math.pi * shade_r_avg * shade_h * max(2.0, wall * 0.7)) / 1000.0 * 1.18, 1)

    parts = [
        Box3D(
            part_id="lamp_base",
            label="Weighted Lamp Base",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="lamp_base",
            center=(0.0, 0.0, base_h / 2.0),
            size=(base_d, base_d, base_h),
            color_hex="#334155",
            density_g_cm3=2.70,
            mass_override_g=base_mass_g,
            material_name="Bead-Blasted Aluminum 6061",
            shape="cylinder",
            emboss_text="TVASHTER",
            locked_by_human=bool(locks.get("base_diameter_mm")),
        ),
        Box3D(
            part_id="lamp_stem",
            label="Hollow Support Stem",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="lamp_stem",
            center=(0.0, 0.0, stem_z0 + stem_h / 2.0),
            size=(18.0, 18.0, stem_h),
            color_hex="#94a3b8",
            density_g_cm3=2.70,
            material_name="Anodized Aluminum Tube",
            shape="tube",
            wall_mm=max(2.0, wall * 0.75),
        ),
        Box3D(
            part_id="lamp_shade",
            label="Tapered Diffuser Shade",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="lamp_diffuser_shade",
            center=(0.0, 0.0, shade_z0 + shade_h / 2.0),
            size=(shade_d, shade_d, shade_h),
            color_hex="#e2e8f0",
            density_g_cm3=1.18,
            mass_override_g=shade_mass_g,
            material_name="Frosted Polycarbonate",
            shape="cone",
            top_radius_ratio=0.58,
            cutaway_lift=True,
        ),
        instantiate_library_part(
            "ws2812_led_ring",
            "led_ring",
            center=(0.0, 0.0, led_z),
            semantic_tag="lamp_led_engine",
        ),
        instantiate_library_part(
            "rotary_encoder_ec11",
            "dimmer_dial",
            center=(base_d * 0.30, 0.0, base_h + 9.05),
            semantic_tag="dimmer_knob",
        ),
        instantiate_library_part(
            "usbc_receptacle",
            "usbc_port",
            center=(-base_d / 2.0 - 3.75, 0.0, base_h * 0.45),
            semantic_tag="usb_c_power_in",
        ),
    ]
    return parts


def build_mini_drone_parts(params: dict[str, Any], locks: dict[str, bool]) -> list[Box3D]:
    """Domain 3: 3D-Printed / Carbon-Fiber Mini Quadcopter Frame."""
    arm_span = float(params.get("arm_span_mm", 150.0))
    plate_thk = float(params.get("wall_thickness_mm", 3.5))
    body_l = float(params.get("body_length_mm", 56.0))
    body_w = float(params.get("body_width_mm", 40.0))
    arm_offset = arm_span / 2.0 - 16.0

    parts = [
        Box3D(
            part_id="chassis_plate",
            label="Main Quad Bottom Plate",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="drone_main_plate",
            center=(0.0, 0.0, 12.0 + plate_thk / 2.0),
            size=(body_l, body_w, plate_thk),
            color_hex="#1e293b",
            density_g_cm3=1.45,
            material_name="Carbon Fiber Nylon",
            shape="rounded_box",
            fillet_mm=4.0,
            locked_by_human=bool(locks.get("arm_span_mm")),
        ),
        Box3D(
            part_id="top_canopy",
            label="Flight Stack Top Plate",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="drone_top_plate",
            center=(0.0, 0.0, 32.0),
            size=(body_l - 4.0, body_w - 4.0, 2.4),
            color_hex="#f97316",
            density_g_cm3=1.27,
            material_name="Ember Orange PETG",
            shape="rounded_box",
            fillet_mm=3.5,
            cutaway_lift=True,
        ),
        instantiate_library_part("imu_mpu6050", "flight_controller", center=(0.0, 0.0, 19.5)),
        instantiate_library_part("lipo_603450", "battery_cell", center=(0.0, 0.0, 5.5)),
    ]

    for name, sx, sy in (("fl", -1, 1), ("fr", 1, 1), ("rl", -1, -1), ("rr", 1, -1)):
        mx, my = sx * arm_offset, sy * arm_offset
        parts.append(
            Box3D(
                part_id=f"arm_{name}",
                label=f"Motor Arm ({name.upper()})",
                category="enclosure",
                source_file="mech/assembly.py",
                semantic_tag="drone_arm",
                center=(mx * 0.55, my * 0.55, 12.0 + plate_thk / 2.0),
                size=(abs(mx) * 0.9, 12.0, plate_thk),
                color_hex="#334155",
                density_g_cm3=1.45,
                material_name="Carbon Fiber Nylon",
                shape="rounded_box",
                fillet_mm=2.0,
            )
        )
        parts.append(
            instantiate_library_part(
                "motor_2204_brushless",
                f"motor_{name}",
                center=(mx, my, 12.0 + plate_thk + 9.65),
                semantic_tag="brushless_motor",
            )
        )
    return parts


def build_robot_arm_parts(params: dict[str, Any], locks: dict[str, bool]) -> list[Box3D]:
    """Domain 4: Robotics 2-DOF Articulated Arm Link."""
    link_len = float(params.get("link_length_mm", 130.0))
    wall = float(params.get("wall_thickness_mm", 4.0))
    base_d = float(params.get("base_diameter_mm", 82.0))
    link_h = max(12.0, wall * 3.5)
    arm_x0 = 21.0

    parts = [
        Box3D(
            part_id="turntable_base",
            label="Robot Base Pedestal",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="robot_base",
            center=(0.0, 0.0, 12.0),
            size=(base_d, base_d, 24.0),
            color_hex="#334155",
            density_g_cm3=1.27,
            material_name="Matte Black PETG",
            shape="cylinder",
            locked_by_human=bool(locks.get("base_diameter_mm")),
        ),
        instantiate_library_part("bearing_608zz", "shoulder_bearing", center=(0.0, 0.0, 27.55)),
        instantiate_library_part("servo_mg996r", "shoulder_servo", center=(0.0, 0.0, 52.6)),
        Box3D(
            part_id="primary_arm_link",
            label="Primary Structural Arm Link",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="robot_arm_link",
            center=(arm_x0 + link_len / 2.0, 0.0, 62.0),
            size=(link_len, 28.0, link_h),
            color_hex="#ea580c",
            density_g_cm3=1.27,
            material_name="Ember Orange PETG",
            shape="rounded_box",
            fillet_mm=5.0,
            locked_by_human=bool(locks.get("link_length_mm")),
        ),
        instantiate_library_part(
            "servo_sg90",
            "wrist_servo",
            center=(arm_x0 + link_len - 14.0, 0.0, 62.0 + link_h / 2.0 + 14.3),
        ),
    ]
    return parts


def build_cnc_bracket_parts(params: dict[str, Any], locks: dict[str, bool]) -> list[Box3D]:
    """Domain 5: Precision CNC 6061-T6 Aluminum Motor Mount Bracket."""
    width = float(params.get("bracket_width_mm", 62.0))
    depth = float(params.get("bracket_depth_mm", 64.0))
    height = float(params.get("bracket_height_mm", 58.0))
    wall = float(params.get("wall_thickness_mm", 6.0))
    fillet = float(params.get("fillet_radius_mm", 3.0))

    parts = [
        Box3D(
            part_id="cnc_base_flange",
            label="CNC Base Flange (6061-T6)",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="cnc_base_flange",
            center=(0.0, 0.0, wall / 2.0),
            size=(width, depth, wall),
            color_hex="#94a3b8",
            density_g_cm3=2.70,
            material_name="Aluminum 6061-T6",
            shape="rounded_box",
            fillet_mm=fillet,
            locked_by_human=bool(locks.get("bracket_width_mm")),
        ),
        Box3D(
            part_id="cnc_vertical_plate",
            label="CNC Vertical Motor Plate",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="cnc_motor_plate",
            center=(0.0, -depth / 2.0 + wall / 2.0, wall + (height - wall) / 2.0),
            size=(width, wall, height - wall),
            color_hex="#cbd5e1",
            density_g_cm3=2.70,
            material_name="Aluminum 6061-T6",
            shape="rounded_box",
            fillet_mm=fillet,
        ),
        Box3D(
            part_id="gusset_left",
            label="Left Strengthening Gusset",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="cnc_gusset",
            center=(-width / 2.0 + wall / 2.0, -depth / 4.0 + wall / 2.0, wall + (height - wall) * 0.35),
            size=(wall, depth * 0.45, (height - wall) * 0.7),
            color_hex="#94a3b8",
            density_g_cm3=2.70,
            material_name="Aluminum 6061-T6",
            shape="rounded_box",
            fillet_mm=fillet,
        ),
        Box3D(
            part_id="gusset_right",
            label="Right Strengthening Gusset",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="cnc_gusset",
            center=(width / 2.0 - wall / 2.0, -depth / 4.0 + wall / 2.0, wall + (height - wall) * 0.35),
            size=(wall, depth * 0.45, (height - wall) * 0.7),
            color_hex="#94a3b8",
            density_g_cm3=2.70,
            material_name="Aluminum 6061-T6",
            shape="rounded_box",
            fillet_mm=fillet,
        ),
        instantiate_library_part(
            "nema17_stepper",
            "nema17_motor",
            center=(0.0, -depth / 2.0 + wall + 21.5, wall + 24.0),
            semantic_tag="nema17_stepper",
        ),
        instantiate_library_part(
            "m3_screw_12mm",
            "mount_bolt_left",
            center=(-width / 2.0 + 10.0, depth / 2.0 - 10.0, wall + 7.55),
            semantic_tag="m3_fastener",
        ),
        instantiate_library_part(
            "m3_screw_12mm",
            "mount_bolt_right",
            center=(width / 2.0 - 10.0, depth / 2.0 - 10.0, wall + 7.55),
            semantic_tag="m3_fastener",
        ),
    ]
    return parts
