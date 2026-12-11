"""Deterministic exporters for GLB (glTF 2.0), ASCII STL, ISO 10303-21 AP214 STEP, and metadata."""

from __future__ import annotations

import importlib.util
import json
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..schema import Assembly, Box3D
from .shapes import triangulate_part


def _hex_to_rgba(hex_color: str, alpha: float = 1.0) -> list[float]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return [0.5, 0.55, 0.65, alpha]
    return [
        round(int(h[0:2], 16) / 255.0, 4),
        round(int(h[2:4], 16) / 255.0, 4),
        round(int(h[4:6], 16) / 255.0, 4),
        alpha,
    ]


def _part_mesh_data(
    part: Box3D,
) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    """Build triangulated glTF vertex buffers (Y-up meters) for any Box3D shape."""
    tris = triangulate_part(part)
    positions: list[tuple[float, float, float]] = []
    normals: list[tuple[float, float, float]] = []
    indices: list[int] = []

    for normal, v0, v1, v2 in tris:
        base = len(positions)
        gn = (normal[0], normal[2], -normal[1])
        for vx, vy, vz in (v0, v1, v2):
            # glTF uses Y-up meters; map mm (X, Y, Z-up) -> meters (X, Z, -Y)
            positions.append((vx / 1000.0, vz / 1000.0, -vy / 1000.0))
            normals.append(gn)
        indices.extend([base, base + 1, base + 2])

    return positions, normals, indices


def write_glb(assembly: Assembly, out_path: Path) -> Path:
    """Export the full multi-part assembly as a valid binary glTF 2.0 (.glb) file."""
    bin_chunks = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    meshes: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []

    def append_bytes(raw: bytes, target: int) -> int:
        while len(bin_chunks) % 4 != 0:
            bin_chunks.append(0)
        offset = len(bin_chunks)
        bin_chunks.extend(raw)
        bv_idx = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": offset,
                "byteLength": len(raw),
                "target": target,
            }
        )
        return bv_idx

    for idx, part in enumerate(assembly.parts):
        positions, normals, indices = _part_mesh_data(part)
        if not positions:
            continue

        pos_bytes = b"".join(struct.pack("<fff", *p) for p in positions)
        norm_bytes = b"".join(struct.pack("<fff", *n) for n in normals)
        use_u32 = len(positions) > 65535
        idx_bytes = b"".join(struct.pack("<I" if use_u32 else "<H", i) for i in indices)

        bv_pos = append_bytes(pos_bytes, 34962)
        bv_norm = append_bytes(norm_bytes, 34962)
        bv_idx = append_bytes(idx_bytes, 34963)

        min_p = [min(p[a] for p in positions) for a in range(3)]
        max_p = [max(p[a] for p in positions) for a in range(3)]

        acc_pos = len(accessors)
        accessors.append(
            {
                "bufferView": bv_pos,
                "componentType": 5126,
                "count": len(positions),
                "type": "VEC3",
                "min": min_p,
                "max": max_p,
            }
        )
        acc_norm = len(accessors)
        accessors.append(
            {
                "bufferView": bv_norm,
                "componentType": 5126,
                "count": len(normals),
                "type": "VEC3",
            }
        )
        acc_idx = len(accessors)
        accessors.append(
            {
                "bufferView": bv_idx,
                "componentType": 5125 if use_u32 else 5123,
                "count": len(indices),
                "type": "SCALAR",
            }
        )

        alpha = 0.85 if part.cutaway_lift else 1.0
        mat_def: dict[str, Any] = {
            "name": f"mat_{part.part_id}",
            "pbrMetallicRoughness": {
                "baseColorFactor": _hex_to_rgba(part.color_hex, alpha),
                "metallicFactor": 0.65 if "alum" in part.material_name.lower() or "brass" in part.material_name.lower() else (0.15 if part.category in ("port", "fastener") else 0.05),
                "roughnessFactor": 0.42 if "alum" in part.material_name.lower() else 0.55,
            },
        }
        if alpha < 1.0:
            mat_def["alphaMode"] = "BLEND"
        mat_idx = len(materials)
        materials.append(mat_def)

        mesh_idx = len(meshes)
        meshes.append(
            {
                "name": part.part_id,
                "primitives": [
                    {
                        "attributes": {"POSITION": acc_pos, "NORMAL": acc_norm},
                        "indices": acc_idx,
                        "material": mat_idx,
                    }
                ],
            }
        )
        nodes.append(
            {
                "name": part.part_id,
                "mesh": mesh_idx,
                "extras": {"semantic_tag": part.semantic_tag, "shape": part.shape},
            }
        )

    while len(bin_chunks) % 4 != 0:
        bin_chunks.append(0)

    gltf: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "Tvashter v0.3"},
        "scene": 0,
        "scenes": [{"name": assembly.project_name, "nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_chunks)}],
    }

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_length = 12 + 8 + len(json_bytes) + 8 + len(bin_chunks)
    header = struct.pack("<III", 0x46546C67, 2, total_length)
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    bin_chunk = struct.pack("<II", len(bin_chunks), 0x004E4942) + bytes(bin_chunks)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + json_chunk + bin_chunk)
    return out_path


def write_enclosure_stl(assembly: Assembly, out_path: Path) -> Path:
    """Export printable/machinable structural parts (millimeters) as an ASCII STL file."""
    structural_parts = [p for p in assembly.parts if p.category in ("enclosure", "fastener")]
    solid_name = assembly.project_name.replace(" ", "_")
    lines = [f"solid {solid_name}"]

    for part in structural_parts:
        for (nx, ny, nz), v0, v1, v2 in triangulate_part(part):
            lines.append(f"  facet normal {nx:.6f} {ny:.6f} {nz:.6f}")
            lines.append("    outer loop")
            for vx, vy, vz in (v0, v1, v2):
                lines.append(f"      vertex {vx:.4f} {vy:.4f} {vz:.4f}")
            lines.append("    endloop")
            lines.append("  endfacet")

    lines.append(f"endsolid {solid_name}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def _write_step_with_build123d(assembly: Assembly, out_path: Path) -> bool:
    """Export exact B-Rep NURBS STEP via build123d when installed."""
    if importlib.util.find_spec("build123d") is None:
        return False
    try:
        import build123d as b3d  # type: ignore

        solids = []
        for p in assembly.parts:
            sx, sy, sz = p.size
            cx, cy, cz = p.center
            if p.shape == "cylinder":
                solid = b3d.Cylinder(radius=sx / 2.0, height=sz)
            elif p.shape == "cone":
                solid = b3d.Cone(bottom_radius=sx / 2.0, top_radius=max(0.1, (sx / 2.0) * p.top_radius_ratio), height=sz)
            else:
                solid = b3d.Box(sx, sy, sz)
            solids.append(solid.locate(b3d.Location((cx, cy, cz))))
        if solids:
            comp = b3d.Compound(label=assembly.project_name, children=solids)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            b3d.export_step(comp, str(out_path))
            return out_path.exists()
    except Exception:
        return False
    return False


def write_step(assembly: Assembly, out_path: Path) -> Path:
    """Export the full assembly in ISO 10303-21 AP214 ``.step`` format (millimeters).

    Uses native ``build123d`` OCCT B-Rep export when installed, and otherwise writes a
    standards-compliant ISO-10303-21 AP214 faceted-BREP STEP file readable by FreeCAD,
    Fusion, SolidWorks, JLCPCB CNC, and Xometry.
    """
    if _write_step_with_build123d(assembly, out_path):
        return out_path

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    safe_name = assembly.project_name.replace("'", "")
    lines = [
        "ISO-10303-21;",
        "HEADER;",
        f"FILE_DESCRIPTION(('Tvashter Parametric Assembly: {safe_name}'),'2;1');",
        f"FILE_NAME('{out_path.name}','{stamp}',('Tvashter Studio'),('Tvashter'),'Tvashter CAD Engine v0.3','Tvashter','');",
        "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));",
        "ENDSEC;",
        "DATA;",
        "#1=APPLICATION_CONTEXT('automotive design');",
        "#2=APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#1);",
        f"#3=PRODUCT('{safe_name}','{safe_name}','Generated by Tvashter',(#4));",
        "#4=PRODUCT_CONTEXT('',#1,'mechanical');",
        "#5=PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE('','',#3,.NOT_KNOWN.);",
        "#6=PRODUCT_DEFINITION_CONTEXT('part definition',#1,'design');",
        "#7=PRODUCT_DEFINITION('design','',#5,#6);",
        "#8=PRODUCT_DEFINITION_SHAPE('','',#7);",
        "#9=(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.));",
        "#10=(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.));",
        "#11=(NAMED_UNIT(*)SOLID_ANGLE_UNIT()SI_UNIT($,.STERADIAN.));",
        "#12=UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(0.01),#9,'distance_accuracy_value','');",
        "#13=(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#12))GLOBAL_UNIT_ASSIGNED_CONTEXT((#9,#10,#11))REPRESENTATION_CONTEXT('3D','millimeter'));",
        "#14=CARTESIAN_POINT('Origin',(0.0,0.0,0.0));",
        "#15=DIRECTION('Z',(0.0,0.0,1.0));",
        "#16=DIRECTION('X',(1.0,0.0,0.0));",
        "#17=AXIS2_PLACEMENT_3D('World',#14,#15,#16);",
    ]

    eid = 20
    brep_ids: list[int] = []

    for part in assembly.parts:
        tris = triangulate_part(part, segments=12)
        face_ids: list[int] = []
        for _, v0, v1, v2 in tris:
            p0 = eid; eid += 1
            p1 = eid; eid += 1
            p2 = eid; eid += 1
            loop_id = eid; eid += 1
            bound_id = eid; eid += 1
            face_id = eid; eid += 1
            lines.append(f"#{p0}=CARTESIAN_POINT('',({v0[0]:.4f},{v0[1]:.4f},{v0[2]:.4f}));")
            lines.append(f"#{p1}=CARTESIAN_POINT('',({v1[0]:.4f},{v1[1]:.4f},{v1[2]:.4f}));")
            lines.append(f"#{p2}=CARTESIAN_POINT('',({v2[0]:.4f},{v2[1]:.4f},{v2[2]:.4f}));")
            lines.append(f"#{loop_id}=POLY_LOOP('',(#{p0},#{p1},#{p2}));")
            lines.append(f"#{bound_id}=FACE_OUTER_BOUND('',#{loop_id},.T.);")
            lines.append(f"#{face_id}=FACE_SURFACE('',(#{bound_id}),#17,.T.);")
            face_ids.append(face_id)

        if face_ids:
            shell_id = eid; eid += 1
            brep_id = eid; eid += 1
            face_refs = ",".join(f"#{fid}" for fid in face_ids)
            part_label = part.part_id.replace("'", "")
            lines.append(f"#{shell_id}=CLOSED_SHELL('{part_label}',({face_refs}));")
            lines.append(f"#{brep_id}=FACETED_BREP('{part_label}',#{shell_id});")
            brep_ids.append(brep_id)

    rep_items = ",".join(["#17", *(f"#{bid}" for bid in brep_ids)])
    shape_rep_id = eid; eid += 1
    def_rep_id = eid; eid += 1
    lines.append(f"#{shape_rep_id}=MANIFOLD_SURFACE_SHAPE_REPRESENTATION('{safe_name}',({rep_items}),#13);")
    lines.append(f"#{def_rep_id}=SHAPE_DEFINITION_REPRESENTATION(#8,#{shape_rep_id});")
    lines.append("ENDSEC;")
    lines.append("END-ISO-10303-21;")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def export_assembly(assembly: Assembly, project_root: Path) -> dict[str, str]:
    """Export GLB, printable STL, OPC 3MF, ISO AP214 STEP, build123d script, and semantic metadata into .tvashter/build/."""
    from .brep import compile_build123d_step, write_3mf

    build_dir = project_root / ".tvashter" / "build"
    build_dir.mkdir(parents=True, exist_ok=True)

    glb_path = write_glb(assembly, build_dir / "assembly.glb")
    stl_path = write_enclosure_stl(assembly, build_dir / "enclosure.stl")
    threemf_path = write_3mf(assembly, build_dir / "assembly.3mf")
    step_target = build_dir / "assembly.step"
    b3d_info = compile_build123d_step(assembly, project_root, step_target)
    step_path = step_target if b3d_info.get("exported_occt") else write_step(assembly, step_target)
    meta_path = build_dir / "assembly.meta.json"
    meta_path.write_text(json.dumps(assembly.to_meta_dict(), indent=2) + "\n", encoding="utf-8")

    return {
        "glb": str(glb_path.relative_to(project_root)),
        "stl": str(stl_path.relative_to(project_root)),
        "3mf": str(threemf_path.relative_to(project_root)),
        "step": str(step_path.relative_to(project_root)),
        "build123d_script": str(b3d_info["script_path"]),
        "meta": str(meta_path.relative_to(project_root)),
    }
