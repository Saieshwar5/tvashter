"""Photoreal Blender 4.x Cycles Studio Render Worker + High-Res Pillow Hero Fallback."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from ..engine.renderer import _hex_to_rgb, _project_point, _shade
from ..schema import Assembly


def _write_blender_script(
    glb_path: Path,
    out_png: Path,
    project_name: str,
    *,
    samples: int = 32,
    width: int = 1280,
    height: int = 720,
) -> str:
    return (
        f'"""Auto-generated Blender 4.x headless studio showcase script for {project_name}."""\n'
        "import math\n"
        "import sys\n"
        "from pathlib import Path\n"
        "for _sp in ('/usr/lib/python3/dist-packages', '/usr/local/lib/python3.12/dist-packages'):\n"
        "    if _sp not in sys.path:\n"
        "        sys.path.append(_sp)\n"
        "import bpy\n"
        "from mathutils import Vector\n\n"
        "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
        "scene = bpy.context.scene\n"
        f"glb_p = Path({str(glb_path.resolve())!r})\n"
        f"stl_p = glb_p.with_name('enclosure.stl')\n"
        "imported = False\n"
        "try:\n"
        "    bpy.ops.import_scene.gltf(filepath=str(glb_p))\n"
        "    imported = True\n"
        "except Exception:\n"
        "    if stl_p.exists():\n"
        "        if hasattr(bpy.ops.wm, 'stl_import'):\n"
        "            bpy.ops.wm.stl_import(filepath=str(stl_p), global_scale=0.001)\n"
        "        else:\n"
        "            bpy.ops.import_mesh.stl(filepath=str(stl_p), global_scale=0.001)\n"
        "        imported = True\n\n"
        "# Compute exact imported assembly bounding box so any product size frames cleanly\n"
        "mesh_objs = [o for o in scene.objects if o.type == 'MESH']\n"
        "if mesh_objs:\n"
        "    corners = [o.matrix_world @ Vector(c) for o in mesh_objs for c in o.bound_box]\n"
        "    bmin = Vector((min(v.x for v in corners), min(v.y for v in corners), min(v.z for v in corners)))\n"
        "    bmax = Vector((max(v.x for v in corners), max(v.y for v in corners), max(v.z for v in corners)))\n"
        "    center = (bmin + bmax) * 0.5\n"
        "    radius = max(0.03, (bmax - bmin).length * 0.5)\n"
        "else:\n"
        "    center = Vector((0.0, 0.0, 0.02))\n"
        "    radius = 0.08\n\n"
        "# Studio neutral dark backdrop world\n"
        "world = bpy.data.worlds.new('TvashterStudioWorld')\n"
        "scene.world = world\n"
        "world.use_nodes = True\n"
        "bg = world.node_tree.nodes.get('Background')\n"
        "if bg:\n"
        "    bg.inputs['Color'].default_value = (0.04, 0.05, 0.07, 1.0)\n"
        "    bg.inputs['Strength'].default_value = 0.7\n\n"
        "# Studio 3-point softbox lighting scaled to product radius\n"
        "for name, offset, energy, size in [\n"
        "    ('KeyLight', Vector((2.6, -2.4, 3.0)), 65.0 * (radius / 0.08) ** 2, radius * 2.5),\n"
        "    ('FillLight', Vector((-3.0, -1.6, 2.0)), 28.0 * (radius / 0.08) ** 2, radius * 3.5),\n"
        "    ('RimLight', Vector((0.2, 3.2, 2.4)), 40.0 * (radius / 0.08) ** 2, radius * 2.0),\n"
        "]:\n"
        "    ldata = bpy.data.lights.new(name=name, type='AREA')\n"
        "    ldata.energy = max(5.0, energy)\n"
        "    ldata.size = max(0.05, size)\n"
        "    lobj = bpy.data.objects.new(name=name, object_data=ldata)\n"
        "    lobj.location = center + offset * radius\n"
        "    direction = center - lobj.location\n"
        "    lobj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()\n"
        "    bpy.context.collection.objects.link(lobj)\n\n"
        "# Auto-framed studio camera\n"
        "cam_data = bpy.data.cameras.new('StudioCam')\n"
        "cam_data.lens = 50.0\n"
        "cam = bpy.data.objects.new('StudioCam', cam_data)\n"
        "cam.location = center + Vector((2.2, -2.5, 1.55)) * radius\n"
        "cam.rotation_euler = (center - cam.location).to_track_quat('-Z', 'Y').to_euler()\n"
        "bpy.context.collection.objects.link(cam)\n"
        "scene.camera = cam\n\n"
        "scene.render.engine = 'CYCLES'\n"
        "scene.cycles.device = 'CPU'\n"
        f"scene.cycles.samples = {int(samples)}\n"
        "scene.cycles.use_denoising = False\n"
        "scene.render.image_settings.file_format = 'PNG'\n"
        f"scene.render.resolution_x = {int(width)}\n"
        f"scene.render.resolution_y = {int(height)}\n"
        f"scene.render.filepath = {str(out_png.resolve())!r}\n"
        "bpy.ops.render.render(write_still=True)\n"
    )


def _render_pillow_hero(assembly: Assembly, out_path: Path) -> Path:
    """High-resolution 1280x720 studio-gradient hero product render with soft ground shadow."""
    w, h = 1280, 720
    img = Image.new("RGB", (w, h), (18, 20, 26))
    draw = ImageDraw.Draw(img, "RGBA")

    for y in range(h):
        t = y / float(h)
        r = int(28 - 14 * t)
        g = int(31 - 15 * t)
        b = int(40 - 18 * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b, 255))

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

    draw.rounded_rectangle([(28, h - 84), (470, h - 24)], radius=10, fill=(14, 17, 23, 210), outline=(249, 115, 22, 180))
    draw.text((44, h - 70), f"TVASHTER STUDIO SHOWCASE  |  {assembly.project_name}", fill=(248, 250, 252, 255))
    draw.text((44, h - 48), f"{lx} x {ly} x {lz} mm  |  {assembly.total_mass_g:.1f} g  |  {len(assembly.parts)} parts", fill=(156, 163, 175, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


def render_studio_showcase(
    assembly: Assembly,
    project_root: Path,
    use_blender: bool = True,
    *,
    fast_preview: bool = False,
) -> dict[str, Any]:
    """Generate Blender 4.x studio render script and render real Cycles PNG (or Pillow fallback)."""
    renders_dir = project_root / ".tvashter" / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    glb_path = project_root / ".tvashter" / "build" / "assembly.glb"
    script_path = renders_dir / "studio_scene.py"
    hero_png = renders_dir / "studio_hero.png"

    samples = 8 if fast_preview else 32
    width = 640 if fast_preview else 1280
    height = 360 if fast_preview else 720

    script_path.write_text(
        _write_blender_script(glb_path, hero_png, assembly.project_name, samples=samples, width=width, height=height),
        encoding="utf-8",
    )

    blender_bin = shutil.which("blender")
    engine_used = "pillow-studio-1280x720"
    if use_blender and blender_bin and glb_path.exists():
        try:
            if hero_png.exists():
                hero_png.unlink()
            proc = subprocess.run(
                [blender_bin, "--background", "--python", str(script_path)],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if proc.returncode == 0 and hero_png.exists() and hero_png.stat().st_size > 1000:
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
        "resolution": [width, height] if engine_used == "blender-cycles" else [1280, 720],
    }
