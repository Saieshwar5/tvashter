"""3D Populated PCB <-> Mechanical Enclosure Co-Simulation & ``kicad-cli`` STEP Bridge.

Constructs exact 3D component body & courtyard solids for every electronic block on
the PCB (MCU RF shield, USB-C receptacle, OLED display, CO2 sensor, tall capacitor,
regulator, charger) in real enclosure world millimeter coordinates and checks:
1. Vertical Z-headroom between the tallest PCB component and the underside of the top lid.
2. Zero 3D bounding-box interference against enclosure walls, standoffs, and battery bay.
3. Exports ``elec/kicad/pcb_populated.step`` via native ``kicad-cli pcb export step`` when
   installed, or via Tvashter's ISO-10303-21 AP214 STEP exporter as deterministic fallback.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from ..engine.exporters import write_step
from ..engine.geometry import build_assembly
from ..engine.verifier import measure_parts
from ..schema import Assembly, Box3D
from ..yaml_io import load_yaml_file
from .blockmap import ensure_block_diagram

# Verified 3D physical package dimensions (length_x, width_y, height_z) in mm
COMPONENT_3D_PROFILES: dict[str, tuple[float, float, float, str]] = {
    "mcu": (18.0, 14.0, 3.3, "#1e293b"),
    "power_in": (7.4, 9.0, 3.4, "#cbd5e1"),
    "sensor": (10.1, 10.1, 6.5, "#0ea5e9"),
    "display": (26.0, 14.0, 4.2, "#0284c7"),
    "charger": (5.0, 4.0, 1.8, "#334155"),
    "regulator": (3.0, 3.0, 1.5, "#475569"),
    "protection": (3.0, 2.8, 1.4, "#475569"),
    "connector": (8.0, 5.0, 5.5, "#f59e0b"),
    "default": (6.0, 6.0, 3.0, "#64748b"),
}


def run_pcb_mechanical_cosim(project_root: Path, use_kicad_cli: bool = True) -> dict[str, Any]:
    """Run 3D PCB-to-enclosure mechanical clearance & interference co-simulation and export pcb_populated.step."""
    assembly = build_assembly(project_root)
    doc = ensure_block_diagram(project_root)
    ecad = doc.get("ecad", {})
    if_path = project_root / "specs" / "interfaces.yaml"
    interfaces = load_yaml_file(if_path) if if_path.exists() else {}
    pcb_if = interfaces.get("pcb", {})
    pcb_lx = float(pcb_if.get("length_x_mm", 44.0))
    pcb_ly = float(pcb_if.get("depth_y_mm", 38.0))
    pcb_thk = float(pcb_if.get("thickness_mm", 1.6))

    pcb_part = assembly.get_part("pcb_board")
    if pcb_part is not None:
        (px0, py0, pz0), (_px1, _py1, pz1) = pcb_part.bounds
        pcb_top_z = pz1
        origin_x, origin_y = px0, py0
    else:
        origin_x, origin_y, pz0 = -pcb_lx / 2.0, -pcb_ly / 2.0, 5.2
        pcb_top_z = pz0 + pcb_thk

    # Build 3D populated PCB assembly (FR4 substrate + every placed component body)
    pcb_solids: list[Box3D] = [
        Box3D(
            part_id="cosim_pcb_substrate",
            label="Populated PCB Substrate (FR4)",
            category="electronics",
            source_file="elec/kicad/main.kicad_pcb",
            semantic_tag="pcb_substrate",
            center=(origin_x + pcb_lx / 2.0, origin_y + pcb_ly / 2.0, pz0 + pcb_thk / 2.0),
            size=(pcb_lx, pcb_ly, pcb_thk),
            color_hex="#16a34a",
            density_g_cm3=1.85,
        )
    ]

    placed_components: list[dict[str, Any]] = []
    for blk in ecad.get("blocks", []):
        role = str(blk.get("role", "default")).lower()
        sx, sy, sz, col = COMPONENT_3D_PROFILES.get(role, COMPONENT_3D_PROFILES["default"])
        if "height_mm" in blk:
            sz = float(blk["height_mm"])
        pos = blk.get("pos_mm", [pcb_lx / 2.0, pcb_ly / 2.0])
        wx = origin_x + float(pos[0])
        wy = origin_y + float(pos[1])
        wz = pcb_top_z + sz / 2.0

        comp_box = Box3D(
            part_id=f"cosim_{blk['id']}",
            label=f"{blk.get('designator', 'U')} {blk['name']}",
            category="electronics",
            source_file="elec/kicad/main.kicad_pcb",
            semantic_tag=f"pcb_comp_{role}",
            center=(wx, wy, wz),
            size=(sx, sy, sz),
            color_hex=col,
        )
        pcb_solids.append(comp_box)
        placed_components.append(
            {
                "id": blk["id"],
                "designator": blk.get("designator", ""),
                "name": blk["name"],
                "role": role,
                "world_center_mm": [round(wx, 2), round(wy, 2), round(wz, 2)],
                "size_mm": [sx, sy, sz],
                "top_z_mm": round(pcb_top_z + sz, 2),
            }
        )

    # Check every populated PCB component against enclosure lid, walls, and battery cell
    mechanical_targets = [
        p
        for p in assembly.parts
        if p.category in ("enclosure", "power")
        and p.semantic_tag not in ("surface_emboss", "surface_deboss", "brep_cutout")
    ]
    lid_part = assembly.get_part("enclosure_lid")
    lid_underside_z = lid_part.bounds[0][2] if lid_part is not None else None

    combined = Assembly(
        project_name=f"{assembly.project_name} Co-Sim",
        backend="tvashter-cosim-v1.4",
        parts=[*mechanical_targets, *pcb_solids],
        params_snapshot=assembly.params_snapshot,
        interfaces_snapshot=assembly.interfaces_snapshot,
    )

    interferences: list[dict[str, Any]] = []
    min_lid_clearance_mm: float | None = None
    tallest_comp: dict[str, Any] | None = None

    for comp_meta in placed_components:
        if tallest_comp is None or comp_meta["top_z_mm"] > tallest_comp["top_z_mm"]:
            tallest_comp = comp_meta
        if lid_underside_z is not None:
            gap = round(lid_underside_z - comp_meta["top_z_mm"], 2)
            if min_lid_clearance_mm is None or gap < min_lid_clearance_mm:
                min_lid_clearance_mm = gap

        cid = f"cosim_{comp_meta['id']}"
        for mech in mechanical_targets:
            # USB-C port intentionally meets the left cutout wall slot
            if comp_meta["role"] == "power_in" and "wall_left" in mech.part_id:
                continue
            m = measure_parts(combined, cid, mech.part_id)
            if m["colliding"]:
                interferences.append(
                    {
                        "component": comp_meta["designator"] or comp_meta["id"],
                        "component_name": comp_meta["name"],
                        "mechanical_part": mech.part_id,
                        "overlap_volume_mm3": m["overlap_volume_mm3"],
                        "clash_center_mm": m["clash_center_mm"],
                    }
                )

    # Export populated 3D PCB STEP (use native kicad-cli if available, else Tvashter AP214 STEP)
    step_out = project_root / "elec" / "kicad" / "pcb_populated.step"
    step_out.parent.mkdir(parents=True, exist_ok=True)
    kicad_cli = shutil.which("kicad-cli")
    kicad_pcb_file = project_root / "elec" / "kicad" / "main.kicad_pcb"
    step_engine = "tvashter-ap214-cosim"

    if use_kicad_cli and kicad_cli and kicad_pcb_file.exists():
        try:
            proc = subprocess.run(
                [kicad_cli, "pcb", "export", "step", "--subst-models", "-o", str(step_out), str(kicad_pcb_file)],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and step_out.exists() and step_out.stat().st_size > 200:
                step_engine = "kicad-cli-step"
        except Exception:
            pass

    if step_engine != "kicad-cli-step":
        pcb_only_asm = Assembly(
            project_name=f"{assembly.project_name} Populated PCB",
            backend="tvashter-cosim-v1.4",
            parts=pcb_solids,
            params_snapshot={},
            interfaces_snapshot={},
        )
        write_step(pcb_only_asm, step_out)

    passed = len(interferences) == 0 and (min_lid_clearance_mm is None or min_lid_clearance_mm >= 0.8)
    return {
        "passed": passed,
        "step_engine": step_engine,
        "pcb_step_path": str(step_out.relative_to(project_root)),
        "component_count": len(placed_components),
        "tallest_component": tallest_comp,
        "lid_underside_z_mm": round(lid_underside_z, 2) if lid_underside_z is not None else None,
        "min_lid_clearance_mm": min_lid_clearance_mm,
        "interference_count": len(interferences),
        "interferences": interferences,
        "components": placed_components,
    }
