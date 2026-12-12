"""Parametric 3D assembly builder for Tvashter workspaces.

Builds exact millimeter solid geometry from ``specs/params.yaml`` and
``specs/interfaces.yaml``. If a workspace defines a custom ``mech/assembly.py``
with ``build_parts(params, interfaces) -> list[Box3D]``, it is loaded first.
When ``build123d`` is installed, STEP export hooks are automatically enabled.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

from ..schema import Assembly, Box3D
from ..yaml_io import load_yaml_file

# Verified real-world off-the-shelf battery library (dimensions in mm, mass in g)
BATTERY_LIBRARY: dict[str, dict[str, Any]] = {
    "lipo_603450": {
        "label": "Flat LiPo 603450 (1000 mAh)",
        "size": (18.0, 34.0, 6.0),
        "mass_g": 21.0,
        "color": "#f59e0b",
    },
    "cell_18650": {
        "label": "Cylindrical 18650 Cell (3200 mAh)",
        "size": (18.4, 65.0, 18.4),
        "mass_g": 47.0,
        "color": "#ea580c",
    },
    "cell_18350": {
        "label": "Compact 18350 Cell (1100 mAh)",
        "size": (18.3, 35.2, 18.3),
        "mass_g": 24.5,
        "color": "#f97316",
    },
}


def extract_param_values(params_doc: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bool]]:
    """Return flat ``{name: value}`` and ``{name: locked_by_human}`` maps."""
    raw = params_doc.get("parameters", params_doc)
    values: dict[str, Any] = {}
    locks: dict[str, bool] = {}
    for key, spec in raw.items():
        if isinstance(spec, dict) and "value" in spec:
            values[key] = spec["value"]
            locks[key] = bool(spec.get("locked_by_human", False))
        else:
            values[key] = spec
            locks[key] = False
    return values, locks


def _has_build123d() -> bool:
    return importlib.util.find_spec("build123d") is not None


def default_enclosure_parts(
    params: dict[str, Any],
    locks: dict[str, bool],
    interfaces: dict[str, Any],
) -> tuple[list[Box3D], list[str]]:
    """Generate a realistic smart-device assembly (enclosure + PCB + USB-C + battery)."""
    warnings: list[str] = []

    length_x = float(params.get("case_length_mm", 78.0))
    depth_y = float(params.get("case_depth_mm", 52.0))
    height_z = float(params.get("case_height_mm", 24.0))
    wall = float(params.get("wall_thickness_mm", 2.2))
    standoff_h = float(params.get("pcb_standoff_mm", 3.0))
    battery_type = str(params.get("battery_type", "lipo_603450"))
    shell_material = str(params.get("shell_material", "PETG")).upper()
    usbc_cutout_z_offset = float(params.get("usbc_cutout_z_offset_mm", 0.0))

    density_map = {"PETG": 1.27, "PLA": 1.24, "ABS": 1.04, "ALU6061": 2.70}
    shell_density = density_map.get(shell_material, 1.27)

    shell_locked = bool(
        locks.get("case_length_mm") or locks.get("case_depth_mm") or locks.get("case_height_mm")
    )

    inner_x = max(1.0, length_x - 2.0 * wall)
    inner_y = max(1.0, depth_y - 2.0 * wall)
    side_wall_h = max(1.0, height_z - 2.0 * wall)
    side_wall_cz = wall + side_wall_h / 2.0

    # PCB & Interface specifications
    pcb_if = interfaces.get("pcb", {})
    pcb_lx = float(pcb_if.get("length_x_mm", 44.0))
    pcb_ly = float(pcb_if.get("depth_y_mm", 38.0))
    pcb_thk = float(pcb_if.get("thickness_mm", 1.6))
    pcb_cx = float(pcb_if.get("center_x_mm", -length_x / 2.0 + wall + 2.0 + pcb_lx / 2.0))
    pcb_cy = float(pcb_if.get("center_y_mm", 0.0))
    pcb_bottom_z = wall + standoff_h
    pcb_cz = pcb_bottom_z + pcb_thk / 2.0

    # USB-C port on -X edge of PCB
    usbc_if = interfaces.get("usbc_port", {})
    usbc_w = float(usbc_if.get("width_y_mm", 9.0))
    usbc_h = float(usbc_if.get("height_z_mm", 3.4))
    usbc_d = float(usbc_if.get("depth_x_mm", 7.4))
    usbc_cy = float(usbc_if.get("center_y_mm", pcb_cy))
    usbc_cz = pcb_bottom_z + pcb_thk + usbc_h / 2.0
    usbc_cx = pcb_cx - pcb_lx / 2.0 + usbc_d / 2.0 - 1.2

    # Cutout window in left (-X) wall centered around interfaces + param offset
    cutout_cz = usbc_cz + usbc_cutout_z_offset
    cutout_h = usbc_h + 1.6  # 0.8mm clearance around USB-C receptacle
    cutout_bottom = max(wall, cutout_cz - cutout_h / 2.0)
    cutout_top = min(height_z - wall, cutout_cz + cutout_h / 2.0)

    parts: list[Box3D] = [
        # Bottom floor
        Box3D(
            part_id="enclosure_base",
            label="Enclosure Base Floor",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="enclosure_bottom_floor",
            center=(0.0, 0.0, wall / 2.0),
            size=(length_x, depth_y, wall),
            color_hex="#475569",
            density_g_cm3=shell_density,
            locked_by_human=shell_locked,
        ),
        # Detachable Top Lid (lifts in cutaway view)
        Box3D(
            part_id="enclosure_lid",
            label="Enclosure Top Lid",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="enclosure_top_lid",
            center=(0.0, 0.0, height_z - wall / 2.0),
            size=(length_x, depth_y, wall),
            color_hex="#3b82f6",
            density_g_cm3=shell_density,
            cutaway_lift=True,
            locked_by_human=shell_locked,
        ),
        # Front (+Y) wall
        Box3D(
            part_id="wall_front",
            label="Front Wall (+Y)",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="enclosure_wall_front",
            center=(0.0, depth_y / 2.0 - wall / 2.0, side_wall_cz),
            size=(length_x, wall, side_wall_h),
            color_hex="#64748b",
            density_g_cm3=shell_density,
            locked_by_human=shell_locked,
        ),
        # Back (-Y) wall
        Box3D(
            part_id="wall_back",
            label="Back Wall (-Y)",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="enclosure_wall_back",
            center=(0.0, -depth_y / 2.0 + wall / 2.0, side_wall_cz),
            size=(length_x, wall, side_wall_h),
            color_hex="#64748b",
            density_g_cm3=shell_density,
            locked_by_human=shell_locked,
        ),
        # Right (+X) wall
        Box3D(
            part_id="wall_right",
            label="Right Wall (+X)",
            category="enclosure",
            source_file="mech/assembly.py",
            semantic_tag="enclosure_wall_right",
            center=(length_x / 2.0 - wall / 2.0, 0.0, side_wall_cz),
            size=(wall, inner_y, side_wall_h),
            color_hex="#64748b",
            density_g_cm3=shell_density,
            locked_by_human=shell_locked,
        ),
    ]

    # Left (-X) wall split below & above the USB-C cutout slot
    if cutout_bottom - wall > 0.2:
        h_low = cutout_bottom - wall
        parts.append(
            Box3D(
                part_id="wall_left_lower",
                label="Left Wall Below USB-C (-X)",
                category="enclosure",
                source_file="mech/assembly.py",
                semantic_tag="usb_c_cutout_wall",
                center=(-length_x / 2.0 + wall / 2.0, 0.0, wall + h_low / 2.0),
                size=(wall, inner_y, h_low),
                color_hex="#64748b",
                density_g_cm3=shell_density,
                locked_by_human=shell_locked,
            )
        )
    if (height_z - wall) - cutout_top > 0.2:
        h_high = (height_z - wall) - cutout_top
        parts.append(
            Box3D(
                part_id="wall_left_upper",
                label="Left Wall Above USB-C (-X)",
                category="enclosure",
                source_file="mech/assembly.py",
                semantic_tag="usb_c_cutout_wall",
                center=(-length_x / 2.0 + wall / 2.0, 0.0, cutout_top + h_high / 2.0),
                size=(wall, inner_y, h_high),
                color_hex="#64748b",
                density_g_cm3=shell_density,
                locked_by_human=shell_locked,
            )
        )

    # 4 PCB mounting standoffs seated cleanly between floor and PCB bottom
    for sx_name, sx_sign in (("left", -1.0), ("right", 1.0)):
        for sy_name, sy_sign in (("back", -1.0), ("front", 1.0)):
            parts.append(
                Box3D(
                    part_id=f"standoff_{sx_name}_{sy_name}",
                    label=f"M2.5 Standoff ({sx_name}/{sy_name})",
                    category="fastener",
                    source_file="mech/assembly.py",
                    semantic_tag="pcb_mounting_standoff",
                    center=(
                        pcb_cx + sx_sign * (pcb_lx / 2.0 - 3.5),
                        pcb_cy + sy_sign * (pcb_ly / 2.0 - 3.5),
                        wall + standoff_h / 2.0,
                    ),
                    size=(4.5, 4.5, standoff_h),
                    color_hex="#94a3b8",
                    density_g_cm3=shell_density,
                )
            )

    # Electronics: FR4 PCB + MCU + Tall Electrolytic Capacitor + USB-C Receptacle
    parts.extend(
        [
            Box3D(
                part_id="pcb_board",
                label="Main Circuit Board (FR4)",
                category="electronics",
                source_file="elec/kicad/main.kicad_pcb",
                semantic_tag="main_pcb",
                center=(pcb_cx, pcb_cy, pcb_cz),
                size=(pcb_lx, pcb_ly, pcb_thk),
                color_hex="#16a34a",
                density_g_cm3=1.85,
                mass_override_g=14.0,
            ),
            Box3D(
                part_id="pcb_mcu",
                label="ESP32-S3 Module",
                category="electronics",
                source_file="elec/kicad/main.kicad_pcb",
                semantic_tag="mcu_module",
                center=(pcb_cx + 3.0, pcb_cy + 4.0, pcb_bottom_z + pcb_thk + 1.6),
                size=(18.0, 14.0, 3.2),
                color_hex="#1e293b",
                mass_override_g=3.2,
            ),
            Box3D(
                part_id="pcb_capacitor",
                label="Bulk Capacitor C14",
                category="electronics",
                source_file="elec/kicad/main.kicad_pcb",
                semantic_tag="tall_capacitor_c14",
                center=(pcb_cx + 12.0, pcb_cy - 10.0, pcb_bottom_z + pcb_thk + 3.5),
                size=(6.3, 6.3, 7.0),
                color_hex="#0284c7",
                mass_override_g=1.4,
            ),
            Box3D(
                part_id="usbc_port",
                label="USB-C Receptacle",
                category="port",
                source_file="specs/interfaces.yaml",
                semantic_tag="usb_c_port",
                center=(usbc_cx, usbc_cy, usbc_cz),
                size=(usbc_d, usbc_w, usbc_h),
                color_hex="#cbd5e1",
                mass_override_g=1.8,
            ),
        ]
    )

    # Battery Cell from verified library
    bat_spec = BATTERY_LIBRARY.get(battery_type)
    if bat_spec is None:
        warnings.append(f"Unknown battery_type {battery_type!r}; defaulting to lipo_603450.")
        bat_spec = BATTERY_LIBRARY["lipo_603450"]

    bat_sx, bat_sy, bat_sz = bat_spec["size"]
    bat_cx = length_x / 2.0 - wall - 2.0 - bat_sx / 2.0
    bat_cy = 0.0
    bat_cz = wall + 0.5 + bat_sz / 2.0

    parts.append(
        Box3D(
            part_id="battery_cell",
            label=bat_spec["label"],
            category="power",
            source_file="specs/params.yaml",
            semantic_tag="battery_compartment",
            center=(bat_cx, bat_cy, bat_cz),
            size=(bat_sx, bat_sy, bat_sz),
            color_hex=bat_spec["color"],
            mass_override_g=float(bat_spec["mass_g"]),
        )
    )

    return parts, warnings


MATERIAL_SWATCHES: dict[str, dict[str, Any]] = {
    "PETG_MATTE": {"label": "Matte Black PETG", "color_hex": "#334155", "density_g_cm3": 1.27},
    "PETG_EMBER": {"label": "Ember Orange PETG", "color_hex": "#ea580c", "density_g_cm3": 1.27},
    "PLA_IVORY": {"label": "Warm Ivory PLA", "color_hex": "#e7e5e4", "density_g_cm3": 1.24},
    "ABS_GRAPHITE": {"label": "Graphite ABS", "color_hex": "#475569", "density_g_cm3": 1.04},
    "ALU6061": {"label": "Bead-Blasted Aluminum 6061", "color_hex": "#94a3b8", "density_g_cm3": 2.70},
    "CARBON_FIBER": {"label": "Carbon Fiber Nylon", "color_hex": "#1e293b", "density_g_cm3": 1.45},
    "WOOD_WALNUT": {"label": "Walnut Wood", "color_hex": "#78350f", "density_g_cm3": 0.64},
    "GLASS_FROSTED": {"label": "Frosted Acrylic / Glass", "color_hex": "#38bdf8", "density_g_cm3": 1.18},
    "SILICONE_GRIP": {"label": "Soft-Touch Silicone", "color_hex": "#4b5563", "density_g_cm3": 1.15},
    "BRASS_RAW": {"label": "Machined Brass", "color_hex": "#ca8a04", "density_g_cm3": 8.50},
}


def apply_part_materials(parts: list[Box3D], project_root: Path) -> None:
    """Apply saved per-part material swatch overrides from ``specs/part_materials.yaml``."""
    mat_path = project_root / "specs" / "part_materials.yaml"
    if not mat_path.exists():
        return
    doc = load_yaml_file(mat_path)
    overrides = doc.get("materials", {})
    if not isinstance(overrides, dict):
        return
    for part in parts:
        ov = overrides.get(part.part_id)
        if not isinstance(ov, dict):
            continue
        swatch_key = str(ov.get("swatch", "")).upper()
        if swatch_key in MATERIAL_SWATCHES:
            sw = MATERIAL_SWATCHES[swatch_key]
            part.color_hex = str(ov.get("color_hex") or sw["color_hex"])
            part.density_g_cm3 = float(ov.get("density_g_cm3") or sw["density_g_cm3"])
            part.material_name = str(ov.get("label") or sw["label"])
        else:
            if ov.get("color_hex"):
                part.color_hex = str(ov["color_hex"])
            if ov.get("density_g_cm3"):
                part.density_g_cm3 = float(ov["density_g_cm3"])
            if ov.get("label"):
                part.material_name = str(ov["label"])


def build_parts_for_template(
    template: str,
    params: dict[str, Any],
    locks: dict[str, bool],
    interfaces: dict[str, Any],
) -> tuple[list[Box3D], list[str]]:
    """Build parametric solids for any of the 5 built-in universal product templates."""
    from .shapes import (
        build_cnc_bracket_parts,
        build_desk_lamp_parts,
        build_mini_drone_parts,
        build_robot_arm_parts,
    )

    if template == "desk-lamp":
        return build_desk_lamp_parts(params, locks), []
    if template == "mini-drone-frame":
        return build_mini_drone_parts(params, locks), []
    if template == "robot-arm-link":
        return build_robot_arm_parts(params, locks), []
    if template == "cnc-bracket":
        return build_cnc_bracket_parts(params, locks), []
    return default_enclosure_parts(params, locks, interfaces)


def build_assembly(project_root: Path) -> Assembly:
    """Compile the physical assembly for a Tvashter project directory."""
    from .importers import load_imported_reference_parts

    manifest = load_yaml_file(project_root / "tvashter.yaml")
    params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
    interfaces_doc = load_yaml_file(project_root / "specs" / "interfaces.yaml")

    params, locks = extract_param_values(params_doc)
    warnings: list[str] = []
    project_meta = manifest.get("project", {}) if isinstance(manifest, dict) else {}
    project_name = str(project_meta.get("name", project_root.name))
    template = str(project_meta.get("template", "smart-enclosure"))
    backend = "build123d+tvashter-solid" if _has_build123d() else "tvashter-solid-v0.3"

    # Respect empty-workspace mode: stay cleanly blank until the first build/chat prompt
    if project_meta.get("built") is False:
        return Assembly(
            project_name=project_name,
            backend=backend,
            parts=[],
            params_snapshot=params,
            interfaces_snapshot=interfaces_doc,
            warnings=["Empty workspace — describe your product in Chat to generate your first concept."],
        )

    parts: list[Box3D] | None = None

    # Allow projects to customize geometry via mech/assembly.py -> build_parts(...)
    custom_script = project_root / "mech" / "assembly.py"
    if custom_script.exists():
        spec = importlib.util.spec_from_file_location("tvashter_user_assembly", custom_script)
        if spec and spec.loader:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            if hasattr(module, "build_parts"):
                parts = module.build_parts(params, locks, interfaces_doc)

    if parts is None:
        parts, default_warnings = build_parts_for_template(template, params, locks, interfaces_doc)
        warnings.extend(default_warnings)

    # Append any uploaded external STL / OBJ / STEP reference models (locked by human)
    imported_refs = load_imported_reference_parts(project_root)
    existing_ids = {p.part_id for p in parts}
    for ref in imported_refs:
        if ref.part_id not in existing_ids:
            parts.append(ref)

    apply_part_materials(parts, project_root)

    # Append 3D surface text / SVG emboss & deboss relief solids from specs/emboss.yaml
    from .emboss import build_emboss_parts

    emboss_parts = build_emboss_parts(project_root, parts)
    for ep in emboss_parts:
        if ep.part_id not in existing_ids:
            parts.append(ep)
            existing_ids.add(ep.part_id)

    # Append parametric B-Rep mechanical features (screw bosses, snap clips, real CSG vents & cutouts)
    from .brep import build_brep_feature_parts

    brep_parts = build_brep_feature_parts(project_root, parts)
    for bp in brep_parts:
        if bp.part_id not in existing_ids:
            parts.append(bp)
            existing_ids.add(bp.part_id)

    # Execute editable parametric feature tree (sketch extrudes, revolves, lofts, booleans, chamfers, rollback)
    from .feature_tree import execute_feature_tree

    parts, _tree_log = execute_feature_tree(project_root, parts)

    return Assembly(
        project_name=project_name,
        backend=backend,
        parts=parts,
        params_snapshot=params,
        interfaces_snapshot=interfaces_doc,
        warnings=warnings,
    )
