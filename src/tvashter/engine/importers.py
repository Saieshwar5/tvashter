"""External 3D reference importer for ASCII/Binary .STL, Wavefront .OBJ, and ISO .STEP files.

Files placed in ``mech/imports/`` are parsed into exact millimeter bounding boxes and
locked reference ``Box3D`` solids so AI agents can design enclosures, mounts, and fixtures
around real imported objects without penetrating them.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Any

from ..schema import Box3D


def _bbox_from_points(points: list[tuple[float, float, float]]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    if not points:
        return (0.0, 0.0, 0.0), (10.0, 10.0, 10.0)
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    bmin = (min(xs), min(ys), min(zs))
    bmax = (max(xs), max(ys), max(zs))
    cx = (bmin[0] + bmax[0]) / 2.0
    cy = (bmin[1] + bmax[1]) / 2.0
    cz = (bmin[2] + bmax[2]) / 2.0
    sx = max(0.5, bmax[0] - bmin[0])
    sy = max(0.5, bmax[1] - bmin[1])
    sz = max(0.5, bmax[2] - bmin[2])
    return (cx, cy, cz), (sx, sy, sz)


def parse_stl(path: Path) -> dict[str, Any]:
    """Parse either an ASCII or Binary ``.stl`` file into triangles and millimeter bounds."""
    raw = path.read_bytes()
    triangles: list[list[list[float]]] = []
    points: list[tuple[float, float, float]] = []

    # Check if binary STL: 80-byte header + 4-byte uint32 count + 50 bytes/triangle
    is_binary = False
    if len(raw) >= 84:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        if 84 + tri_count * 50 == len(raw) and tri_count > 0:
            is_binary = True
            offset = 84
            for _ in range(tri_count):
                vals = struct.unpack("<12fH", raw[offset : offset + 50])
                offset += 50
                v0 = (vals[3], vals[4], vals[5])
                v1 = (vals[6], vals[7], vals[8])
                v2 = (vals[9], vals[10], vals[11])
                points.extend([v0, v1, v2])
                if len(triangles) < 4000:
                    triangles.append([list(v0), list(v1), list(v2)])

    if not is_binary:
        text = raw.decode("utf-8", errors="ignore")
        cur_verts: list[tuple[float, float, float]] = []
        for line in text.splitlines():
            s = line.strip()
            if s.lower().startswith("vertex "):
                toks = s.split()
                if len(toks) >= 4:
                    pt = (float(toks[1]), float(toks[2]), float(toks[3]))
                    cur_verts.append(pt)
                    points.append(pt)
                    if len(cur_verts) == 3:
                        if len(triangles) < 4000:
                            triangles.append([list(cur_verts[0]), list(cur_verts[1]), list(cur_verts[2])])
                        cur_verts = []

    center, size = _bbox_from_points(points)
    return {
        "format": "stl_binary" if is_binary else "stl_ascii",
        "triangle_count": len(triangles),
        "center_mm": center,
        "size_mm": size,
        "triangles": triangles,
    }


def parse_obj(path: Path) -> dict[str, Any]:
    """Parse a Wavefront ``.obj`` file into triangles and millimeter bounds."""
    verts: list[tuple[float, float, float]] = []
    triangles: list[list[list[float]]] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if s.startswith("v "):
            toks = s.split()
            if len(toks) >= 4:
                verts.append((float(toks[1]), float(toks[2]), float(toks[3])))
        elif s.startswith("f "):
            idxs = []
            for tok in s.split()[1:]:
                idx = int(tok.split("/")[0])
                idxs.append(idx - 1 if idx > 0 else len(verts) + idx)
            for k in range(1, len(idxs) - 1):
                if 0 <= idxs[0] < len(verts) and 0 <= idxs[k] < len(verts) and 0 <= idxs[k + 1] < len(verts):
                    triangles.append([list(verts[idxs[0]]), list(verts[idxs[k]]), list(verts[idxs[k + 1]])])
    center, size = _bbox_from_points(verts)
    return {
        "format": "obj",
        "triangle_count": len(triangles),
        "center_mm": center,
        "size_mm": size,
        "triangles": triangles[:4000],
    }


def parse_step(path: Path) -> dict[str, Any]:
    """Extract ISO 10303-21 ``CARTESIAN_POINT`` millimeter bounds from a ``.step``/``.stp`` file."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    pat = re.compile(
        r"CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*,\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*,\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*\)\s*\)"
    )
    points = [(float(m.group(1)), float(m.group(2)), float(m.group(3))) for m in pat.finditer(text)]
    center, size = _bbox_from_points(points)
    return {
        "format": "step",
        "point_count": len(points),
        "triangle_count": 0,
        "center_mm": center,
        "size_mm": size,
        "triangles": [],
    }


def load_imported_reference_parts(project_root: Path) -> list[Box3D]:
    """Load any ``.stl``, ``.obj``, or ``.step``/``.stp`` files in ``mech/imports/`` as locked reference solids."""
    imports_dir = project_root / "mech" / "imports"
    if not imports_dir.exists():
        return []
    parts: list[Box3D] = []
    for path in sorted(imports_dir.iterdir()):
        if not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext == ".stl":
            info = parse_stl(path)
        elif ext == ".obj":
            info = parse_obj(path)
        elif ext in (".step", ".stp"):
            info = parse_step(path)
        else:
            continue

        slug = re.sub(r"[^a-zA-Z0-9_]+", "_", path.stem.lower()).strip("_") or "import"
        tris = info.get("triangles") or None
        parts.append(
            Box3D(
                part_id=f"import_{slug}",
                label=f"Imported Reference ({path.name})",
                category="imported_ref",
                source_file=f"mech/imports/{path.name}",
                semantic_tag=f"imported_{slug}",
                center=info["center_mm"],
                size=info["size_mm"],
                color_hex="#a855f7",
                density_g_cm3=1.20,
                material_name=f"Imported {info['format'].upper()}",
                shape="imported_mesh" if tris else "box",
                locked_by_human=True,
                mesh_triangles=tris,
            )
        )
    return parts
