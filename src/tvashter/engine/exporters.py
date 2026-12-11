"""Deterministic exporters for GLB (glTF 2.0), ASCII STL, and semantic assembly metadata."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

from ..schema import Assembly, Box3D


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


def _box_mesh_data(part: Box3D) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    """Build 24 vertices (4 per face with crisp flat normals) and 36 triangle indices."""
    (x0, y0, z0), (x1, y1, z1) = part.bounds
    faces = [
        # (normal, 4 vertices in CCW order)
        ((0.0, 0.0, 1.0), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
        ((0.0, 0.0, -1.0), [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)]),
        ((0.0, 1.0, 0.0), [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)]),
        ((0.0, -1.0, 0.0), [(x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (x0, y0, z0)]),
        ((1.0, 0.0, 0.0), [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),
        ((-1.0, 0.0, 0.0), [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)]),
    ]
    positions: list[tuple[float, float, float]] = []
    normals: list[tuple[float, float, float]] = []
    indices: list[int] = []

    for normal, verts in faces:
        base = len(positions)
        for vx, vy, vz in verts:
            # glTF uses Y-up meters; map mm (X, Y, Z-up) -> meters (X, Z, -Y)
            positions.append((vx / 1000.0, vz / 1000.0, -vy / 1000.0))
            normals.append((normal[0], normal[2], -normal[1]))
        indices.extend([base, base + 1, base + 2, base, base + 2, base + 3])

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
        # 4-byte align every buffer view per glTF 2.0 spec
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
        positions, normals, indices = _box_mesh_data(part)

        pos_bytes = b"".join(struct.pack("<fff", *p) for p in positions)
        norm_bytes = b"".join(struct.pack("<fff", *n) for n in normals)
        idx_bytes = b"".join(struct.pack("<H", i) for i in indices)

        bv_pos = append_bytes(pos_bytes, 34962)   # ARRAY_BUFFER
        bv_norm = append_bytes(norm_bytes, 34962)  # ARRAY_BUFFER
        bv_idx = append_bytes(idx_bytes, 34963)   # ELEMENT_ARRAY_BUFFER

        min_p = [min(p[a] for p in positions) for a in range(3)]
        max_p = [max(p[a] for p in positions) for a in range(3)]

        acc_pos = len(accessors)
        accessors.append(
            {
                "bufferView": bv_pos,
                "componentType": 5126,  # FLOAT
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
                "componentType": 5123,  # UNSIGNED_SHORT
                "count": len(indices),
                "type": "SCALAR",
            }
        )

        alpha = 0.85 if part.cutaway_lift else 1.0
        mat_def: dict[str, Any] = {
            "name": f"mat_{part.part_id}",
            "pbrMetallicRoughness": {
                "baseColorFactor": _hex_to_rgba(part.color_hex, alpha),
                "metallicFactor": 0.15 if part.category in ("port", "fastener") else 0.05,
                "roughnessFactor": 0.55,
            },
        }
        if alpha < 1.0:
            mat_def["alphaMode"] = "BLEND"
        materials.append(mat_def)

        meshes.append(
            {
                "name": part.part_id,
                "primitives": [
                    {
                        "attributes": {"POSITION": acc_pos, "NORMAL": acc_norm},
                        "indices": acc_idx,
                        "material": idx,
                    }
                ],
            }
        )
        nodes.append({"name": part.part_id, "mesh": idx, "extras": {"semantic_tag": part.semantic_tag}})

    while len(bin_chunks) % 4 != 0:
        bin_chunks.append(0)

    gltf: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "Tvashter v0.1"},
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
    header = struct.pack("<III", 0x46546C67, 2, total_length)  # 'glTF'
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes  # 'JSON'
    bin_chunk = struct.pack("<II", len(bin_chunks), 0x004E4942) + bytes(bin_chunks)  # 'BIN\0'

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + json_chunk + bin_chunk)
    return out_path


def write_enclosure_stl(assembly: Assembly, out_path: Path) -> Path:
    """Export printable enclosure parts (millimeters) as an ASCII STL file."""
    enclosure_parts = [p for p in assembly.parts if p.category in ("enclosure", "fastener")]
    lines = [f"solid {assembly.project_name.replace(' ', '_')}"]

    for part in enclosure_parts:
        (x0, y0, z0), (x1, y1, z1) = part.bounds
        faces = [
            ((0, 0, 1), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
            ((0, 0, -1), [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)]),
            ((0, 1, 0), [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)]),
            ((0, -1, 0), [(x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (x0, y0, z0)]),
            ((1, 0, 0), [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),
            ((-1, 0, 0), [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)]),
        ]
        for (nx, ny, nz), v in faces:
            for tri in ((v[0], v[1], v[2]), (v[0], v[2], v[3])):
                lines.append(f"  facet normal {nx} {ny} {nz}")
                lines.append("    outer loop")
                for vx, vy, vz in tri:
                    lines.append(f"      vertex {vx:.4f} {vy:.4f} {vz:.4f}")
                lines.append("    endloop")
                lines.append("  endfacet")

    lines.append(f"endsolid {assembly.project_name.replace(' ', '_')}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def export_assembly(assembly: Assembly, project_root: Path) -> dict[str, str]:
    """Export GLB, printable STL, and semantic assembly.meta.json into .tvashter/build/."""
    build_dir = project_root / ".tvashter" / "build"
    build_dir.mkdir(parents=True, exist_ok=True)

    glb_path = write_glb(assembly, build_dir / "assembly.glb")
    stl_path = write_enclosure_stl(assembly, build_dir / "enclosure.stl")
    meta_path = build_dir / "assembly.meta.json"
    meta_path.write_text(json.dumps(assembly.to_meta_dict(), indent=2) + "\n", encoding="utf-8")

    return {
        "glb": str(glb_path.relative_to(project_root)),
        "stl": str(stl_path.relative_to(project_root)),
        "meta": str(meta_path.relative_to(project_root)),
    }
