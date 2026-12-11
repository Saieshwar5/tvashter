"""3D Surface Emboss & Deboss Engine for text labels and SVG vector logos.

Converts text strings or SVG geometric primitives (``<rect>``, ``<circle>``,
``<ellipse>``, ``<polygon>``, ``<line>``, ``<path>``) into real 3D relief solids
anchored to any face (``top``, ``bottom``, ``front``, ``back``, ``left``, ``right``)
of any named part in a Tvashter assembly.

Persists features in ``specs/emboss.yaml`` and hooks directly into ``build_assembly``
so embossed/debossed details appear automatically in ``.glb``, ``.stl``, ``.step``,
and WebGL PBR + Studio showcase renders.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from ..schema import Box3D
from ..yaml_io import dump_yaml_file, load_yaml_file

VALID_FACES = ("top", "bottom", "front", "back", "left", "right")

# Clean 5x7 normalized vector stroke glyphs (x in [0..4], y in [0..6], y=6 top)
_GLYPH_STROKES: dict[str, list[tuple[tuple[float, float], tuple[float, float]]]] = {
    "A": [((0, 0), (2, 6)), ((2, 6), (4, 0)), ((0.8, 2.2), (3.2, 2.2))],
    "B": [((0, 0), (0, 6)), ((0, 6), (3, 6)), ((3, 6), (4, 4.8)), ((4, 4.8), (3, 3.2)), ((0, 3.2), (3, 3.2)), ((3, 3.2), (4, 1.8)), ((4, 1.8), (3, 0)), ((3, 0), (0, 0))],
    "C": [((4, 5.2), (2.5, 6)), ((2.5, 6), (0.8, 5.2)), ((0.8, 5.2), (0, 3)), ((0, 3), (0.8, 0.8)), ((0.8, 0.8), (2.5, 0)), ((2.5, 0), (4, 0.8))],
    "D": [((0, 0), (0, 6)), ((0, 6), (2.5, 6)), ((2.5, 6), (4, 4.5)), ((4, 4.5), (4, 1.5)), ((4, 1.5), (2.5, 0)), ((2.5, 0), (0, 0))],
    "E": [((4, 6), (0, 6)), ((0, 6), (0, 0)), ((0, 0), (4, 0)), ((0, 3), (3, 3))],
    "F": [((4, 6), (0, 6)), ((0, 6), (0, 0)), ((0, 3), (3, 3))],
    "G": [((4, 5.2), (2.5, 6)), ((2.5, 6), (0.6, 5)), ((0.6, 5), (0, 3)), ((0, 3), (0.8, 0.8)), ((0.8, 0.8), (3.5, 0)), ((3.5, 0), (4, 2.8)), ((4, 2.8), (2.2, 2.8))],
    "H": [((0, 0), (0, 6)), ((4, 0), (4, 6)), ((0, 3), (4, 3))],
    "I": [((0.8, 6), (3.2, 6)), ((2, 6), (2, 0)), ((0.8, 0), (3.2, 0))],
    "J": [((1, 6), (4, 6)), ((3, 6), (3, 1.2)), ((3, 1.2), (1.8, 0)), ((1.8, 0), (0.2, 1.0))],
    "K": [((0, 0), (0, 6)), ((4, 6), (0, 3)), ((0, 3), (4, 0))],
    "L": [((0, 6), (0, 0)), ((0, 0), (4, 0))],
    "M": [((0, 0), (0, 6)), ((0, 6), (2, 2.5)), ((2, 2.5), (4, 6)), ((4, 6), (4, 0))],
    "N": [((0, 0), (0, 6)), ((0, 6), (4, 0)), ((4, 0), (4, 6))],
    "O": [((1, 6), (3, 6)), ((3, 6), (4, 4.5)), ((4, 4.5), (4, 1.5)), ((4, 1.5), (3, 0)), ((3, 0), (1, 0)), ((1, 0), (0, 1.5)), ((0, 1.5), (0, 4.5)), ((0, 4.5), (1, 6))],
    "P": [((0, 0), (0, 6)), ((0, 6), (3, 6)), ((3, 6), (4, 4.8)), ((4, 4.8), (3, 3.2)), ((3, 3.2), (0, 3.2))],
    "Q": [((1, 6), (3, 6)), ((3, 6), (4, 4.5)), ((4, 4.5), (4, 1.5)), ((4, 1.5), (3, 0)), ((3, 0), (1, 0)), ((1, 0), (0, 1.5)), ((0, 1.5), (0, 4.5)), ((0, 4.5), (1, 6)), ((2.5, 1.8), (4.2, -0.2))],
    "R": [((0, 0), (0, 6)), ((0, 6), (3, 6)), ((3, 6), (4, 4.8)), ((4, 4.8), (3, 3.2)), ((3, 3.2), (0, 3.2)), ((2.2, 3.2), (4, 0))],
    "S": [((3.8, 5.2), (2.2, 6)), ((2.2, 6), (0.4, 5)), ((0.4, 5), (0.6, 3.5)), ((0.6, 3.5), (3.4, 2.5)), ((3.4, 2.5), (3.8, 1.0)), ((3.8, 1.0), (2.0, 0)), ((2.0, 0), (0.2, 0.9))],
    "T": [((0, 6), (4, 6)), ((2, 6), (2, 0))],
    "U": [((0, 6), (0, 1.2)), ((0, 1.2), (1.2, 0)), ((1.2, 0), (2.8, 0)), ((2.8, 0), (4, 1.2)), ((4, 1.2), (4, 6))],
    "V": [((0, 6), (2, 0)), ((2, 0), (4, 6))],
    "W": [((0, 6), (0.9, 0)), ((0.9, 0), (2, 3.4)), ((2, 3.4), (3.1, 0)), ((3.1, 0), (4, 6))],
    "X": [((0, 6), (4, 0)), ((4, 6), (0, 0))],
    "Y": [((0, 6), (2, 3)), ((4, 6), (2, 3)), ((2, 3), (2, 0))],
    "Z": [((0, 6), (4, 6)), ((4, 6), (0, 0)), ((0, 0), (4, 0))],
    "0": [((0.8, 6), (3.2, 6)), ((3.2, 6), (4, 4.8)), ((4, 4.8), (4, 1.2)), ((4, 1.2), (3.2, 0)), ((3.2, 0), (0.8, 0)), ((0.8, 0), (0, 1.2)), ((0, 1.2), (0, 4.8)), ((0, 4.8), (0.8, 6)), ((0.6, 1.2), (3.4, 4.8))],
    "1": [((1, 4.8), (2.2, 6)), ((2.2, 6), (2.2, 0)), ((0.8, 0), (3.4, 0))],
    "2": [((0.2, 4.8), (2, 6)), ((2, 6), (3.8, 4.8)), ((3.8, 4.8), (0, 0)), ((0, 0), (4, 0))],
    "3": [((0.4, 5.2), (2.2, 6)), ((2.2, 6), (3.8, 4.6)), ((3.8, 4.6), (2.0, 3.1)), ((2.0, 3.1), (3.8, 1.5)), ((3.8, 1.5), (2.0, 0)), ((2.0, 0), (0.2, 0.8))],
    "4": [((3.2, 0), (3.2, 6)), ((3.2, 6), (0, 2.2)), ((0, 2.2), (4, 2.2))],
    "5": [((3.8, 6), (0.4, 6)), ((0.4, 6), (0.4, 3.4)), ((0.4, 3.4), (3.0, 3.4)), ((3.0, 3.4), (4, 1.8)), ((4, 1.8), (2.2, 0)), ((2.2, 0), (0.2, 0.8))],
    "6": [((3.4, 6), (1.2, 5.4)), ((1.2, 5.4), (0, 2.8)), ((0, 2.8), (0.8, 0.4)), ((0.8, 0.4), (3.2, 0.4)), ((3.2, 0.4), (4, 2.2)), ((4, 2.2), (2.8, 3.4)), ((2.8, 3.4), (0.2, 3.0))],
    "7": [((0, 6), (4, 6)), ((4, 6), (1.4, 0))],
    "8": [((1, 6), (3, 6)), ((3, 6), (3.8, 4.5)), ((3.8, 4.5), (0.2, 1.5)), ((0.2, 1.5), (1, 0)), ((1, 0), (3, 0)), ((3, 0), (3.8, 1.5)), ((3.8, 1.5), (0.2, 4.5)), ((0.2, 4.5), (1, 6))],
    "9": [((0.6, 0), (2.8, 0.6)), ((2.8, 0.6), (4, 3.2)), ((4, 3.2), (3.2, 5.8)), ((3.2, 5.8), (0.8, 5.8)), ((0.8, 5.8), (0, 4.0)), ((0, 4.0), (1.2, 2.8)), ((1.2, 2.8), (3.8, 3.2))],
    "-": [((0.5, 3), (3.5, 3))],
    ".": [((1.6, 0.4), (2.4, 0.4))],
    "_": [((0, 0), (4, 0))],
    "+": [((0.5, 3), (3.5, 3)), ((2, 1.5), (2, 4.5))],
    "/": [((0.4, 0), (3.6, 6))],
    ":": [((1.8, 1.2), (2.2, 1.2)), ((1.8, 4.6), (2.2, 4.6))],
}


def _emboss_file(project_root: Path) -> Path:
    return project_root / "specs" / "emboss.yaml"


def list_emboss_features(project_root: Path) -> list[dict[str, Any]]:
    """Return all saved emboss/deboss features from ``specs/emboss.yaml``."""
    path = _emboss_file(project_root)
    if not path.exists():
        return []
    doc = load_yaml_file(path)
    items = doc.get("features", []) if isinstance(doc, dict) else []
    return [dict(item) for item in items if isinstance(item, dict)]


def add_emboss_feature(
    project_root: Path,
    *,
    part_id: str,
    face: str = "top",
    text: str = "",
    svg_content: str = "",
    depth_mm: float = 0.8,
    height_mm: float = 6.0,
    stroke_width_mm: float = 0.9,
    offset_u_mm: float = 0.0,
    offset_v_mm: float = 0.0,
    color_hex: str | None = None,
) -> dict[str, Any]:
    """Persist a 3D surface emboss (depth > 0) or deboss (depth < 0) feature."""
    face_norm = face.strip().lower()
    if face_norm not in VALID_FACES:
        raise ValueError(f"face must be one of {VALID_FACES}, got {face!r}")
    if not text.strip() and not svg_content.strip():
        raise ValueError("Provide either 'text' or 'svg_content' for emboss/deboss.")
    if abs(depth_mm) < 0.1 or abs(depth_mm) > 8.0:
        raise ValueError("depth_mm magnitude must be between 0.1 and 8.0 mm.")

    features = list_emboss_features(project_root)
    fid = f"emboss_{len(features) + 1:03d}"
    entry: dict[str, Any] = {
        "id": fid,
        "part_id": part_id.strip(),
        "face": face_norm,
        "mode": "emboss" if depth_mm > 0 else "deboss",
        "text": text.strip(),
        "svg_content": svg_content.strip(),
        "depth_mm": round(float(depth_mm), 3),
        "height_mm": round(float(height_mm), 2),
        "stroke_width_mm": round(float(stroke_width_mm), 2),
        "offset_u_mm": round(float(offset_u_mm), 2),
        "offset_v_mm": round(float(offset_v_mm), 2),
        "color_hex": color_hex or ("#f8fafc" if depth_mm > 0 else "#0f172a"),
    }
    features.append(entry)
    dump_yaml_file(_emboss_file(project_root), {"features": features})
    return entry


def remove_emboss_feature(project_root: Path, feature_id: str) -> bool:
    """Delete an emboss feature by ID."""
    features = list_emboss_features(project_root)
    kept = [f for f in features if f.get("id") != feature_id]
    if len(kept) == len(features):
        return False
    dump_yaml_file(_emboss_file(project_root), {"features": kept})
    return True


def _text_to_2d_segments(text: str, height_mm: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Convert text string into centered 2D millimeter line segments ``((u0, v0), (u1, v1))``."""
    clean = text.strip().upper()
    if not clean:
        return []
    scale = height_mm / 6.0
    char_advance = 5.4 * scale
    total_w = max(scale * 4.0, len(clean) * char_advance - 1.4 * scale)
    start_u = -total_w / 2.0
    start_v = -height_mm / 2.0

    segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for idx, ch in enumerate(clean):
        if ch == " ":
            continue
        glyph = _GLYPH_STROKES.get(ch)
        if not glyph:
            continue
        cu = start_u + idx * char_advance
        for (x0, y0), (x1, y1) in glyph:
            segs.append(((cu + x0 * scale, start_v + y0 * scale), (cu + x1 * scale, start_v + y1 * scale)))
    return segs


def parse_svg_primitives(svg_content: str, target_height_mm: float = 12.0) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Parse ``<rect>``, ``<circle>``, ``<ellipse>``, ``<line>``, ``<polygon>``, and ``<path>``
    from an SVG document into centered 2D millimeter stroke segments."""
    try:
        root = ET.fromstring(svg_content)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid SVG XML: {exc}") from exc

    raw_segs: list[tuple[tuple[float, float], tuple[float, float]]] = []

    def _strip_ns(tag: str) -> str:
        return tag.split("}", 1)[-1].lower()

    for elem in root.iter():
        tag = _strip_ns(elem.tag)
        if tag == "rect":
            x = float(elem.attrib.get("x", 0.0))
            y = float(elem.attrib.get("y", 0.0))
            w = float(elem.attrib.get("width", 0.0))
            h = float(elem.attrib.get("height", 0.0))
            if w > 0 and h > 0:
                pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
                for i in range(4):
                    raw_segs.append((pts[i], pts[(i + 1) % 4]))
        elif tag in ("circle", "ellipse"):
            cx = float(elem.attrib.get("cx", 0.0))
            cy = float(elem.attrib.get("cy", 0.0))
            rx = float(elem.attrib.get("r", elem.attrib.get("rx", 0.0)))
            ry = float(elem.attrib.get("r", elem.attrib.get("ry", rx)))
            if rx > 0 and ry > 0:
                n = 16
                pts = [
                    (cx + rx * math.cos(2.0 * math.pi * i / n), cy + ry * math.sin(2.0 * math.pi * i / n))
                    for i in range(n)
                ]
                for i in range(n):
                    raw_segs.append((pts[i], pts[(i + 1) % n]))
        elif tag == "line":
            raw_segs.append(
                (
                    (float(elem.attrib.get("x1", 0.0)), float(elem.attrib.get("y1", 0.0))),
                    (float(elem.attrib.get("x2", 0.0)), float(elem.attrib.get("y2", 0.0))),
                )
            )
        elif tag in ("polygon", "polyline"):
            nums = [float(m) for m in re.findall(r"-?\d+(?:\.\d+)?", elem.attrib.get("points", ""))]
            pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            for i in range(len(pts) - 1):
                raw_segs.append((pts[i], pts[i + 1]))
            if tag == "polygon" and len(pts) >= 3:
                raw_segs.append((pts[-1], pts[0]))
        elif tag == "path":
            d = elem.attrib.get("d", "")
            tokens = re.findall(r"[MmLlHhVvZz]|-?\d+(?:\.\d+)?", d)
            cur = (0.0, 0.0)
            start = (0.0, 0.0)
            cmd = ""
            i = 0
            while i < len(tokens):
                tok = tokens[i]
                if tok.isalpha():
                    cmd = tok
                    i += 1
                    if cmd in ("Z", "z"):
                        if cur != start:
                            raw_segs.append((cur, start))
                        cur = start
                    continue
                if cmd in ("M", "m", "L", "l") and i + 1 < len(tokens):
                    x, y = float(tokens[i]), float(tokens[i + 1])
                    i += 2
                    nxt = (cur[0] + x, cur[1] + y) if cmd.islower() else (x, y)
                    if cmd in ("M", "m"):
                        start = nxt
                        cmd = "l" if cmd == "m" else "L"
                    else:
                        raw_segs.append((cur, nxt))
                    cur = nxt
                elif cmd in ("H", "h"):
                    x = float(tokens[i])
                    i += 1
                    nxt = (cur[0] + x, cur[1]) if cmd == "h" else (x, cur[1])
                    raw_segs.append((cur, nxt))
                    cur = nxt
                elif cmd in ("V", "v"):
                    y = float(tokens[i])
                    i += 1
                    nxt = (cur[0], cur[1] + y) if cmd == "v" else (cur[0], y)
                    raw_segs.append((cur, nxt))
                    cur = nxt
                else:
                    i += 1

    if not raw_segs:
        return []

    xs = [p[0] for seg in raw_segs for p in seg]
    ys = [p[1] for seg in raw_segs for p in seg]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_y = max(max_y - min_y, max_x - min_x, 1e-3)
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5
    scale = target_height_mm / span_y

    # Flip SVG Y-down into engineering V-up centered coordinates
    return [
        (((a[0] - cx) * scale, -(a[1] - cy) * scale), ((b[0] - cx) * scale, -(b[1] - cy) * scale))
        for a, b in raw_segs
    ]


def _face_frame(part: Box3D, face: str) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    """Return ``(origin, u_axis, v_axis, normal)`` on the requested face of ``part``."""
    (x0, y0, z0), (x1, y1, z1) = part.bounds
    cx, cy, cz = part.center
    if face == "top":
        return ((cx, cy, z1), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    if face == "bottom":
        return ((cx, cy, z0), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0))
    if face == "front":
        return ((cx, y1, cz), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    if face == "back":
        return ((cx, y0, cz), (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))
    if face == "right":
        return ((x1, cy, cz), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
    # left
    return ((x0, cy, cz), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0), (-1.0, 0.0, 0.0))


def _map_pt(
    origin: tuple[float, float, float],
    u_ax: tuple[float, float, float],
    v_ax: tuple[float, float, float],
    n_ax: tuple[float, float, float],
    u: float,
    v: float,
    w: float,
) -> list[float]:
    return [
        round(origin[0] + u_ax[0] * u + v_ax[0] * v + n_ax[0] * w, 4),
        round(origin[1] + u_ax[1] * u + v_ax[1] * v + n_ax[1] * w, 4),
        round(origin[2] + u_ax[2] * u + v_ax[2] * v + n_ax[2] * w, 4),
    ]


def _segments_to_3d_triangles(
    part: Box3D,
    face: str,
    segs: list[tuple[tuple[float, float], tuple[float, float]]],
    *,
    depth_mm: float,
    stroke_width_mm: float,
    offset_u_mm: float = 0.0,
    offset_v_mm: float = 0.0,
) -> tuple[list[list[list[float]]], tuple[float, float, float], tuple[float, float, float]]:
    """Extrude 2D stroke segments into watertight 3D prism triangles on a part face."""
    origin, u_ax, v_ax, n_ax = _face_frame(part, face)
    half_t = max(0.25, stroke_width_mm * 0.5)
    # Emboss rises outward [0, +depth]; deboss recesses cleanly inward [-|depth|, +0.05]
    w0 = 0.0 if depth_mm > 0 else depth_mm
    w1 = depth_mm if depth_mm > 0 else 0.05

    triangles: list[list[list[float]]] = []
    all_pts: list[list[float]] = []

    for (u0, v0), (u1, v1) in segs:
        su0, sv0 = u0 + offset_u_mm, v0 + offset_v_mm
        su1, sv1 = u1 + offset_u_mm, v1 + offset_v_mm
        du, dv = su1 - su0, sv1 - sv0
        seg_len = math.hypot(du, dv)
        if seg_len < 1e-4:
            # Render dot as tiny square
            pu, pv = half_t, 0.0
            qu, qv = 0.0, half_t
            corners_2d = [
                (su0 - pu - qu, sv0 - pv - qv),
                (su0 + pu - qu, sv0 + pv - qv),
                (su0 + pu + qu, sv0 + pv + qv),
                (su0 - pu + qu, sv0 - pv + qv),
            ]
        else:
            tx, ty = du / seg_len, dv / seg_len
            px, py = -ty * half_t, tx * half_t
            # Slight miter extension for clean corners
            ex, ey = tx * (half_t * 0.45), ty * (half_t * 0.45)
            corners_2d = [
                (su0 - ex - px, sv0 - ey - py),
                (su1 + ex - px, sv1 + ey - py),
                (su1 + ex + px, sv1 + ey + py),
                (su0 - ex + px, sv0 - ey + py),
            ]

        bot = [_map_pt(origin, u_ax, v_ax, n_ax, cu, cv, w0) for cu, cv in corners_2d]
        top = [_map_pt(origin, u_ax, v_ax, n_ax, cu, cv, w1) for cu, cv in corners_2d]
        all_pts.extend(bot)
        all_pts.extend(top)

        # Top & bottom caps
        triangles.append([top[0], top[1], top[2]])
        triangles.append([top[0], top[2], top[3]])
        triangles.append([bot[0], bot[2], bot[1]])
        triangles.append([bot[0], bot[3], bot[2]])
        # 4 side walls
        for i in range(4):
            j = (i + 1) % 4
            triangles.append([bot[i], bot[j], top[j]])
            triangles.append([bot[i], top[j], top[i]])

    if not all_pts:
        return [], part.center, (1.0, 1.0, 0.5)

    xs = [p[0] for p in all_pts]
    ys = [p[1] for p in all_pts]
    zs = [p[2] for p in all_pts]
    center = ((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5, (min(zs) + max(zs)) * 0.5)
    size = (max(0.2, max(xs) - min(xs)), max(0.2, max(ys) - min(ys)), max(0.2, max(zs) - min(zs)))
    return triangles, center, size


def build_emboss_parts(project_root: Path, base_parts: list[Box3D]) -> list[Box3D]:
    """Compile all saved ``specs/emboss.yaml`` features into 3D ``Box3D`` mesh relief parts."""
    features = list_emboss_features(project_root)
    if not features:
        return []
    by_id = {p.part_id: p for p in base_parts}
    out: list[Box3D] = []

    for feat in features:
        target = by_id.get(str(feat.get("part_id", "")))
        if target is None:
            continue
        face = str(feat.get("face", "top")).lower()
        if face not in VALID_FACES:
            continue
        depth = float(feat.get("depth_mm", 0.8))
        height = float(feat.get("height_mm", 6.0))
        stroke_w = float(feat.get("stroke_width_mm", 0.9))
        off_u = float(feat.get("offset_u_mm", 0.0))
        off_v = float(feat.get("offset_v_mm", 0.0))

        segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
        if feat.get("svg_content"):
            segs = parse_svg_primitives(str(feat["svg_content"]), target_height_mm=height)
        elif feat.get("text"):
            segs = _text_to_2d_segments(str(feat["text"]), height_mm=height)

        if not segs:
            continue

        tris, center, size = _segments_to_3d_triangles(
            target,
            face,
            segs,
            depth_mm=depth,
            stroke_width_mm=stroke_w,
            offset_u_mm=off_u,
            offset_v_mm=off_v,
        )
        if not tris:
            continue

        fid = str(feat.get("id", f"emboss_{len(out) + 1:03d}"))
        is_emboss = depth > 0
        title_txt = str(feat.get("text") or "SVG Logo")
        out.append(
            Box3D(
                part_id=fid,
                label=f"{'Emboss' if is_emboss else 'Deboss'}: {title_txt} ({face})",
                category="enclosure",
                source_file="specs/emboss.yaml",
                semantic_tag="surface_emboss" if is_emboss else "surface_deboss",
                center=center,
                size=size,
                color_hex=str(feat.get("color_hex") or ("#f8fafc" if is_emboss else "#0f172a")),
                density_g_cm3=target.density_g_cm3,
                mass_override_g=round(max(0.05, len(segs) * abs(depth) * 0.03), 2),
                cutaway_lift=target.cutaway_lift,
                material_name=target.material_name,
                shape="imported_mesh",
                emboss_text=title_txt,
                mesh_triangles=tris,
            )
        )
    return out
