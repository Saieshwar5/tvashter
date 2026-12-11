"""Headless offscreen multi-angle + cutaway PNG renderer (agent eyes!).

Produces clean shaded orthographic, isometric, and cutaway PNG previews in
``.tvashter/renders/`` using Pillow so Claude CLI, Codex CLI, and Antigravity
CLI can visually inspect every geometry build without a GUI display server.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw

from ..schema import Assembly, Box3D, VerificationReport


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (120, 130, 145)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _shade(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (
        max(0, min(255, int(rgb[0] * factor))),
        max(0, min(255, int(rgb[1] * factor))),
        max(0, min(255, int(rgb[2] * factor))),
    )


def _project_point(
    x: float,
    y: float,
    z: float,
    yaw: float,
    pitch: float,
    cx: float,
    cy: float,
    scale: float,
) -> tuple[float, float, float]:
    # Rotate Z-up CAD point (x, y, z) around Z (yaw), then tilt by pitch
    cos_y, sin_y = math.cos(yaw), math.sin(yaw)
    x1 = x * cos_y - y * sin_y
    y1 = x * sin_y + y * cos_y
    cos_p, sin_p = math.cos(pitch), math.sin(pitch)
    z2 = z * cos_p - y1 * sin_p
    depth = z * sin_p + y1 * cos_p
    return (cx + x1 * scale, cy - z2 * scale, depth)


def _render_single_view(
    assembly: Assembly,
    out_path: Path,
    title: str,
    yaw: float,
    pitch: float,
    cutaway: bool,
    colliding_ids: set[str],
    size: tuple[int, int] = (720, 480),
) -> Path:
    w, h = size
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle background grid
    for gx in range(0, w, 36):
        draw.line([(gx, 0), (gx, h)], fill=(30, 41, 59, 140), width=1)
    for gy in range(0, h, 36):
        draw.line([(0, gy), (w, gy)], fill=(30, 41, 59, 140), width=1)

    if not assembly.parts:
        draw.rectangle([(12, 12), (w - 12, 52)], fill=(15, 23, 42, 220), outline=(51, 65, 85, 255))
        draw.text((24, 24), f"TVASHTER | {assembly.project_name} | Empty Studio Workspace", fill=(241, 245, 249, 255))
        draw.text((w * 0.28, h * 0.48), "Describe your product in Chat to start building.", fill=(148, 163, 184, 255))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, format="PNG")
        return out_path

    lx, ly, lz = assembly.outer_envelope_mm
    max_dim = max(lx, ly, lz, 40.0)
    scale = min(w, h) / (max_dim * 1.9)
    cx, cy = w * 0.5, h * 0.58

    # Center assembly vertically around Z midpoint
    z_mid = lz / 2.0
    faces_to_draw: list[
        tuple[int, float, list[tuple[float, float]], tuple[int, int, int, int], tuple[int, int, int, int]]
    ] = []

    for part in assembly.parts:
        # In cutaway view, lift the lid up and hide front wall so internals are clearly visible
        if cutaway and part.part_id == "wall_front":
            continue
        z_lift = 18.0 if (cutaway and part.cutaway_lift) else 0.0
        layer = 0 if part.part_id == "enclosure_base" else (2 if (cutaway and part.cutaway_lift) else 1)

        (x0, y0, z0), (x1, y1, z1) = part.bounds
        z0 = z0 - z_mid + z_lift
        z1 = z1 - z_mid + z_lift

        is_hit = part.part_id in colliding_ids
        base_rgb = (239, 68, 68) if is_hit else _hex_to_rgb(part.color_hex)
        alpha = 115 if (cutaway and part.cutaway_lift) else 235
        outline = (254, 202, 202, 255) if is_hit else (226, 232, 240, 210)

        quads = [
            (1.12, [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),  # top
            (0.65, [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)]),  # bottom
            (0.92, [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)]),  # front
            (0.75, [(x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (x0, y0, z0)]),  # back
            (0.84, [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),  # right
            (1.00, [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)]),  # left
        ]

        for shade_k, verts in quads:
            proj = [_project_point(vx, vy, vz, yaw, pitch, cx, cy, scale) for vx, vy, vz in verts]
            avg_depth = sum(p[2] for p in proj) / 4.0
            pts2d = [(p[0], p[1]) for p in proj]
            r, g, b = _shade(base_rgb, shade_k)
            faces_to_draw.append((layer, avg_depth, pts2d, (r, g, b, alpha), outline))

    # Painter's algorithm: base floor first, then back-to-front internals/walls, then lifted cutaway lid
    faces_to_draw.sort(key=lambda item: (item[0], item[1]))
    for _, _, pts2d, fill_rgba, stroke_rgba in faces_to_draw:
        draw.polygon(pts2d, fill=fill_rgba, outline=stroke_rgba)

    # Header bar + metadata text
    draw.rectangle([(0, 0), (w, 42)], fill=(15, 23, 42, 230))
    draw.line([(0, 42), (w, 42)], fill=(51, 65, 85, 255), width=1)
    draw.text((16, 13), f"TVASHTER  |  {assembly.project_name}  |  {title}", fill=(248, 250, 252, 255))

    status_color = (239, 68, 68, 255) if colliding_ids else (34, 197, 94, 255)
    status_label = f"COLLISION: {', '.join(sorted(colliding_ids))}" if colliding_ids else "PASS: 0 Collisions"
    draw.text((16, h - 28), f"Envelope: {lx} x {ly} x {lz} mm  |  Mass: {assembly.total_mass_g} g  |  {status_label}", fill=status_color)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


VIEW_PRESETS: dict[str, tuple[str, float, float, bool]] = {
    "iso": ("Isometric View", -0.68, 0.52, False),
    "cutaway": ("Cutaway View (Internal Inspection)", -0.68, 0.48, True),
    "front": ("Front Elevation (+Y)", 0.0, 0.05, False),
    "top": ("Top Plan View (+Z)", 0.0, 1.52, True),
}


def render_views(
    assembly: Assembly,
    project_root: Path,
    report: VerificationReport | None = None,
    views: Iterable[str] | None = None,
) -> dict[str, str]:
    """Render multi-angle PNG views into ``.tvashter/renders/``."""
    render_dir = project_root / ".tvashter" / "renders"
    render_dir.mkdir(parents=True, exist_ok=True)

    selected = list(views) if views else ["iso", "cutaway", "front", "top"]
    colliding = set(report.colliding_part_ids) if report else set()
    outputs: dict[str, str] = {}

    for view_name in selected:
        if view_name not in VIEW_PRESETS:
            continue
        title, yaw, pitch, cutaway = VIEW_PRESETS[view_name]
        out_file = _render_single_view(
            assembly=assembly,
            out_path=render_dir / f"{view_name}.png",
            title=title,
            yaw=yaw,
            pitch=pitch,
            cutaway=cutaway,
            colliding_ids=colliding,
        )
        outputs[view_name] = str(out_file.relative_to(project_root))

    return outputs
