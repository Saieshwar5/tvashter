"""Photoreal Blender Studio Render Script Generator + High-Res Pillow Hero Render Worker."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from ..engine.renderer import _hex_to_rgb, _project_point, _shade
from ..schema import Assembly


def _write_blender_script(glb_path: Path, out_png: Path, project_name: str) -> str:
    return (
        f'"""Auto-generated Blender 4.x headless studio showcase script for {project_name}."""\n'
        "import math\n"
        "import bpy\n\n"
        "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
        f"bpy.ops.import_scene.gltf(filepath={str(glb_path)!r})\n\n"
        "# Studio 3-point softbox lighting\n"
        "for name, loc, energy, size in [\n"
        "    ('KeyLight', (0.35, -0.35, 0.45), 45.0, 0.25),\n"
        "    ('FillLight', (-0.40, -0.20, 0.30), 20.0, 0.35),\n"
        "    ('RimLight', (0.0, 0.45, 0.35), 28.0, 0.20),\n"
        "]:\n"
        "    ldata = bpy.data.lights.new(name=name, type='AREA')\n"
        "    ldata.energy = energy\n"
        "    ldata.size = size\n"
        "    lobj = bpy.data.objects.new(name=name, object_data=ldata)\n"
        "    lobj.location = loc\n"
        "    bpy.context.collection.objects.link(lobj)\n\n"
        "# Studio Camera\n"
        "cam_data = bpy.data.cameras.new('StudioCam')\n"
        "cam = bpy.data.objects.new('StudioCam', cam_data)\n"
        "cam.location = (0.18, -0.22, 0.14)\n"
        "cam.rotation_euler = (math.radians(62), 0.0, math.radians(38))\n"
        "bpy.context.collection.objects.link(cam)\n"
        "bpy.context.scene.camera = cam\n"
        "bpy.context.scene.render.engine = 'CYCLES'\n"
        "bpy.context.scene.cycles.samples = 48\n"
        "bpy.context.scene.render.resolution_x = 1280\n"
        "bpy.context.scene.render.resolution_y = 720\n"
        f"bpy.context.scene.render.filepath = {str(out_png)!r}\n"
        "bpy.ops.render.render(write_still=True)\n"
    )


def _render_pillow_hero(assembly: Assembly, out_path: Path) -> Path:
    """High-resolution 1280x720 studio-gradient hero product render with soft ground shadow."""
    w, h = 1280, 720
    img = Image.new("RGB", (w, h), (18, 20, 26))
    draw = ImageDraw.Draw(img, "RGBA")

    # Smooth studio backdrop gradient
    for y in range(h):
        t = y / float(h)
        r = int(28 - 14 * t)
        g = int(31 - 15 * t)
        b = int(40 - 18 * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b, 255))

    # Subtle studio floor sweep & soft shadow ellipse
    draw.ellipse([(w * 0.24, h * 0.56), (w * 0.76, h * 0.84)], fill=(6, 8, 12, 145))

    lx, ly, lz = assembly.outer_envelope_mm
    max_dim = max(lx, ly, lz, 40.0)
    scale = min(w, h) / (max_dim * 1.95)
    cx, cy = w * 0.5, h * 0.55
    z_mid = lz / 2.0
    yaw, pitch = 0.62, 0.44

    faces = []
    for part in assembly.parts:
        (x0, y0, z0), (x1, y1, z1) = part.bounds
        z0 -= z_mid
        z1 -= z_mid
        base_rgb = _hex_to_rgb(part.color_hex)
        layer = 0 if part.part_id == "enclosure_base" else 1
        quads = [
            (1.18, [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
            (0.60, [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)]),
            (0.95, [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)]),
            (0.72, [(x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (x0, y0, z0)]),
            (0.84, [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),
            (1.04, [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)]),
        ]
        for k, verts in quads:
            proj = [_project_point(vx, vy, vz, yaw, pitch, cx, cy, scale) for vx, vy, vz in verts]
            avg_d = sum(p[2] for p in proj) / 4.0
            pts2d = [(p[0], p[1]) for p in proj]
            r, g, b = _shade(base_rgb, k)
            faces.append((layer, avg_d, pts2d, (r, g, b, 245)))

    faces.sort(key=lambda item: (item[0], item[1]))
    for _, _, pts2d, fill in faces:
        draw.polygon(pts2d, fill=fill, outline=(248, 250, 252, 85))

    # Minimal clean product nameplate bottom-left
    draw.rounded_rectangle([(28, h - 84), (470, h - 24)], radius=10, fill=(14, 17, 23, 210), outline=(249, 115, 22, 180))
    draw.text((44, h - 70), f"TVASHTER STUDIO SHOWCASE  |  {assembly.project_name}", fill=(248, 250, 252, 255))
    draw.text((44, h - 48), f"{lx} x {ly} x {lz} mm  •  {assembly.total_mass_g:.1f} g  •  {len(assembly.parts)} parts", fill=(156, 163, 175, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


def render_studio_showcase(assembly: Assembly, project_root: Path, use_blender: bool = True) -> dict[str, Any]:
    """Generate Blender studio render script and high-res 1280x720 showcase PNG."""
    renders_dir = project_root / ".tvashter" / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    glb_path = project_root / ".tvashter" / "build" / "assembly.glb"
    script_path = renders_dir / "studio_scene.py"
    hero_png = renders_dir / "studio_hero.png"

    script_path.write_text(_write_blender_script(glb_path, hero_png, assembly.project_name), encoding="utf-8")

    blender_bin = shutil.which("blender")
    engine_used = "pillow-studio-1280x720"
    if use_blender and blender_bin and glb_path.exists():
        try:
            proc = subprocess.run(
                [blender_bin, "--background", "--python", str(script_path)],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if proc.returncode == 0 and hero_png.exists():
                engine_used = "blender-cycles"
        except (OSError, subprocess.SubprocessError):
            pass

    if engine_used != "blender-cycles":
        _render_pillow_hero(assembly, hero_png)

    return {
        "engine": engine_used,
        "blender_installed": blender_bin is not None,
        "blender_script": str(script_path.relative_to(project_root)),
        "hero_png": str(hero_png.relative_to(project_root)),
        "resolution": [1280, 720],
    }
