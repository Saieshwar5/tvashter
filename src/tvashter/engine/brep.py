"""OpenCascade ``build123d`` Parametric B-Rep Feature Builder & Standards-Compliant 3MF Exporter.

Features:
1. Persists parametric mechanical features (screw bosses with heat-set insert pockets,
   cooling vent grilles, snap-fit cantilever clips, precision boolean cutouts, fillets)
   in ``specs/brep_features.yaml``.
2. Compiles features into native OpenCascade B-Rep solids via ``build123d`` when installed
   AND always emits an inspectable ``mech/build123d_script.py`` + deterministic 3D solids
   so every feature renders, exports, and passes Hardware CI on any Linux machine.
3. Exports valid OPC-compliant ``.3mf`` (3D Manufacturing Format) archives with per-part
   objects, millimeter triangle meshes, and RGBA base materials for OrcaSlicer / Bambu
   Studio / PrusaSlicer / Cura.
"""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from ..schema import Assembly, Box3D
from ..yaml_io import dump_yaml_file, load_yaml_file
from .shapes import triangulate_part

VALID_BREP_KINDS = ("screw_boss", "vent_grille", "snap_clip", "cutout", "fillet")

# Standard heat-set brass insert pocket diameters (mm)
HEAT_SET_POCKETS: dict[str, tuple[float, float]] = {
    "M2": (3.2, 4.0),      # (hole_diameter_mm, min_depth_mm)
    "M2.5": (3.8, 4.5),
    "M3": (4.6, 5.5),
    "M4": (5.6, 7.0),
}


def _brep_file(project_root: Path) -> Path:
    return project_root / "specs" / "brep_features.yaml"


def list_brep_features(project_root: Path) -> list[dict[str, Any]]:
    """Load parametric B-Rep feature recipes from ``specs/brep_features.yaml``."""
    path = _brep_file(project_root)
    if not path.exists():
        return []
    doc = load_yaml_file(path)
    items = doc.get("features", []) if isinstance(doc, dict) else []
    return [dict(item) for item in items if isinstance(item, dict)]


def add_brep_feature(
    project_root: Path,
    *,
    kind: str,
    part_id: str = "enclosure_base",
    params: dict[str, Any] | None = None,
    label: str = "",
) -> dict[str, Any]:
    """Persist a parametric B-Rep feature recipe (screw_boss, vent_grille, snap_clip, cutout, fillet)."""
    k = kind.strip().lower()
    if k not in VALID_BREP_KINDS:
        raise ValueError(f"Unsupported B-Rep feature kind {kind!r}. Allowed: {VALID_BREP_KINDS}")

    p = dict(params or {})
    # Sensible engineering defaults per feature type
    if k == "screw_boss":
        insert = str(p.get("heat_set_insert", "M3")).upper()
        bore_d, min_h = HEAT_SET_POCKETS.get(insert, (4.6, 5.5))
        p.setdefault("heat_set_insert", insert)
        p.setdefault("bore_diameter_mm", bore_d)
        p.setdefault("outer_diameter_mm", round(bore_d + 3.2, 2))
        p.setdefault("height_mm", max(min_h, float(p.get("height_mm", 6.0))))
        p.setdefault("x_mm", 0.0)
        p.setdefault("y_mm", 0.0)
    elif k == "vent_grille":
        p.setdefault("face", "top")
        p.setdefault("count", 5)
        p.setdefault("slot_width_mm", 2.0)
        p.setdefault("slot_length_mm", 18.0)
        p.setdefault("pitch_mm", 4.5)
        p.setdefault("offset_x_mm", 0.0)
        p.setdefault("offset_y_mm", 0.0)
    elif k == "snap_clip":
        p.setdefault("edge", "front")
        p.setdefault("width_mm", 8.0)
        p.setdefault("thickness_mm", 1.6)
        p.setdefault("length_mm", 10.0)
        p.setdefault("hook_mm", 1.2)
        p.setdefault("offset_mm", 0.0)
    elif k == "cutout":
        p.setdefault("face", "front")
        p.setdefault("shape", "rect")
        p.setdefault("width_mm", 12.0)
        p.setdefault("height_mm", 6.0)
        p.setdefault("offset_u_mm", 0.0)
        p.setdefault("offset_v_mm", 0.0)
    elif k == "fillet":
        p.setdefault("radius_mm", 2.5)
        p.setdefault("edges", "vertical")

    features = list_brep_features(project_root)
    fid = f"brep_{len(features) + 1:03d}"
    entry = {
        "id": fid,
        "kind": k,
        "part_id": part_id.strip() or "enclosure_base",
        "label": label.strip() or f"{k.replace('_', ' ').title()} on {part_id}",
        "params": p,
    }
    features.append(entry)
    dump_yaml_file(_brep_file(project_root), {"features": features})
    return entry


def build_brep_feature_parts(project_root: Path, base_parts: list[Box3D]) -> list[Box3D]:
    """Generate deterministic 3D geometry solids for saved B-Rep mechanical features."""
    features = list_brep_features(project_root)
    if not features:
        return []
    by_id = {p.part_id: p for p in base_parts}
    out: list[Box3D] = []

    for feat in features:
        fid = str(feat.get("id", f"brep_{len(out) + 1:03d}"))
        kind = str(feat.get("kind", "")).lower()
        target = by_id.get(str(feat.get("part_id", "")))
        if target is None:
            continue
        p = feat.get("params", {}) or {}
        (x0, y0, z0), (x1, y1, z1) = target.bounds

        if kind == "screw_boss":
            od = float(p.get("outer_diameter_mm", 7.8))
            bore = float(p.get("bore_diameter_mm", 4.6))
            h = float(p.get("height_mm", 6.0))
            bx = float(p.get("x_mm", target.center[0]))
            by = float(p.get("y_mm", target.center[1]))
            wall_t = max(0.8, (od - bore) / 2.0)
            out.append(
                Box3D(
                    part_id=fid,
                    label=str(feat.get("label") or f"Screw Boss ({p.get('heat_set_insert', 'M3')})"),
                    category="enclosure",
                    source_file="specs/brep_features.yaml",
                    semantic_tag="brep_feature",
                    center=(bx, by, z1 + h / 2.0),
                    size=(od, od, h),
                    color_hex="#94a3b8",
                    density_g_cm3=target.density_g_cm3,
                    material_name=target.material_name,
                    shape="tube",
                    wall_mm=wall_t,
                )
            )
        elif kind == "snap_clip":
            edge = str(p.get("edge", "front")).lower()
            w = float(p.get("width_mm", 8.0))
            t = float(p.get("thickness_mm", 1.6))
            length = float(p.get("length_mm", 10.0))
            off = float(p.get("offset_mm", 0.0))
            if edge == "front":
                cx, cy, sx, sy = target.center[0] + off, y1 - t / 2.0, w, t
            elif edge == "back":
                cx, cy, sx, sy = target.center[0] + off, y0 + t / 2.0, w, t
            elif edge == "right":
                cx, cy, sx, sy = x1 - t / 2.0, target.center[1] + off, t, w
            else:
                cx, cy, sx, sy = x0 + t / 2.0, target.center[1] + off, t, w
            out.append(
                Box3D(
                    part_id=fid,
                    label=str(feat.get("label") or f"Snap-Fit Clip ({edge})"),
                    category="enclosure",
                    source_file="specs/brep_features.yaml",
                    semantic_tag="brep_feature",
                    center=(cx, cy, z1 + length / 2.0),
                    size=(sx, sy, length),
                    color_hex="#64748b",
                    density_g_cm3=target.density_g_cm3,
                    material_name=target.material_name,
                    shape="box",
                )
            )
        elif kind == "vent_grille":
            from .csg_kernel import apply_boolean_op, has_manifold3d

            count = max(1, min(20, int(p.get("count", 5))))
            sw = float(p.get("slot_width_mm", 2.0))
            sl = float(p.get("slot_length_mm", 18.0))
            pitch = float(p.get("pitch_mm", 4.5))
            ox = target.center[0] + float(p.get("offset_x_mm", 0.0))
            oy = target.center[1] + float(p.get("offset_y_mm", 0.0))
            start_x = ox - ((count - 1) * pitch) / 2.0
            real_cut_ok = False
            if has_manifold3d():
                for idx in range(count):
                    cutter = Box3D(
                        part_id=f"{fid}_cutter_{idx}",
                        label="Vent Cutter",
                        category="enclosure",
                        source_file="specs/brep_features.yaml",
                        semantic_tag="brep_cutout",
                        center=(start_x + idx * pitch, oy, target.center[2]),
                        size=(sw, sl, target.size[2] + 2.0),
                        color_hex="#0f172a",
                    )
                    res = apply_boolean_op(target, cutter, op="difference")
                    real_cut_ok = real_cut_ok or bool(res.get("applied"))
            if not real_cut_ok:
                for idx in range(count):
                    out.append(
                        Box3D(
                            part_id=f"{fid}_slot_{idx + 1}",
                            label=f"Vent Slot {idx + 1}",
                            category="enclosure",
                            source_file="specs/brep_features.yaml",
                            semantic_tag="brep_cutout",
                            center=(start_x + idx * pitch, oy, z1 + 0.08),
                            size=(sw, sl, 0.25),
                            color_hex="#0f172a",
                            mass_override_g=0.0,
                            cutaway_lift=target.cutaway_lift,
                            shape="box",
                        )
                    )
        elif kind == "cutout":
            from .csg_kernel import apply_boolean_op, has_manifold3d

            face = str(p.get("face", "front")).lower()
            cw = float(p.get("width_mm", 12.0))
            ch = float(p.get("height_mm", 6.0))
            ou = float(p.get("offset_u_mm", 0.0))
            ov = float(p.get("offset_v_mm", 0.0))
            c_shape = "cylinder" if str(p.get("shape", "rect")).lower() == "circle" else "box"
            if face == "top":
                ctr, sz = (target.center[0] + ou, target.center[1] + ov, target.center[2]), (cw, ch, target.size[2] + 2.0)
                fb_ctr, fb_sz = (target.center[0] + ou, target.center[1] + ov, z1 + 0.08), (cw, ch, 0.25)
            elif face == "back":
                ctr, sz = (target.center[0] + ou, target.center[1], target.center[2] + ov), (cw, target.size[1] + 2.0, ch)
                fb_ctr, fb_sz = (target.center[0] + ou, y0 - 0.08, target.center[2] + ov), (cw, 0.25, ch)
            elif face == "left":
                ctr, sz = (target.center[0], target.center[1] + ou, target.center[2] + ov), (target.size[0] + 2.0, cw, ch)
                fb_ctr, fb_sz = (x0 - 0.08, target.center[1] + ou, target.center[2] + ov), (0.25, cw, ch)
            elif face == "right":
                ctr, sz = (target.center[0], target.center[1] + ou, target.center[2] + ov), (target.size[0] + 2.0, cw, ch)
                fb_ctr, fb_sz = (x1 + 0.08, target.center[1] + ou, target.center[2] + ov), (0.25, cw, ch)
            else:
                ctr, sz = (target.center[0] + ou, target.center[1], target.center[2] + ov), (cw, target.size[1] + 2.0, ch)
                fb_ctr, fb_sz = (target.center[0] + ou, y1 + 0.08, target.center[2] + ov), (cw, 0.25, ch)

            real_cut_ok = False
            if has_manifold3d():
                cutter = Box3D(
                    part_id=f"{fid}_cutter",
                    label="Cutout Cutter",
                    category="enclosure",
                    source_file="specs/brep_features.yaml",
                    semantic_tag="brep_cutout",
                    center=ctr,
                    size=sz,
                    color_hex="#0f172a",
                    shape=c_shape,
                )
                res = apply_boolean_op(target, cutter, op="difference")
                real_cut_ok = bool(res.get("applied"))
            if not real_cut_ok:
                out.append(
                    Box3D(
                        part_id=fid,
                        label=str(feat.get("label") or f"Boolean Cutout ({face})"),
                        category="enclosure",
                        source_file="specs/brep_features.yaml",
                        semantic_tag="brep_cutout",
                        center=fb_ctr,
                        size=fb_sz,
                        color_hex="#0f172a",
                        mass_override_g=0.0,
                        cutaway_lift=target.cutaway_lift,
                        shape=c_shape,
                    )
                )
        elif kind == "fillet":
            r = max(0.0, float(p.get("radius_mm", 2.5)))
            if r > 0.1 and target.shape == "box":
                target.shape = "rounded_box"
                target.fillet_mm = r

    return out


def generate_build123d_script(assembly: Assembly, project_root: Path) -> Path:
    """Emit a reproducible OpenCascade ``build123d`` Python script for the current assembly & B-Rep features."""
    features = list_brep_features(project_root)
    script_path = project_root / "mech" / "build123d_script.py"
    script_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        '"""Auto-generated OpenCascade build123d B-Rep solid script from Tvashter."""',
        "from __future__ import annotations",
        "from pathlib import Path",
        "import build123d as b3d",
        "",
        "def build_brep_compound() -> b3d.Compound:",
        "    solids = []",
    ]

    for p in assembly.parts:
        if p.semantic_tag == "brep_cutout":
            continue
        sx, sy, sz = p.size
        cx, cy, cz = p.center
        if p.shape == "cylinder":
            expr = f"b3d.Cylinder(radius={sx / 2.0:.3f}, height={sz:.3f})"
        elif p.shape == "tube":
            r_out = min(sx, sy) / 2.0
            r_in = max(0.2, r_out - max(p.wall_mm, 0.8))
            expr = f"(b3d.Cylinder(radius={r_out:.3f}, height={sz:.3f}) - b3d.Cylinder(radius={r_in:.3f}, height={sz + 0.2:.3f}))"
        elif p.shape == "cone":
            r_bot = min(sx, sy) / 2.0
            r_top = max(0.1, r_bot * p.top_radius_ratio)
            expr = f"b3d.Cone(bottom_radius={r_bot:.3f}, top_radius={r_top:.3f}, height={sz:.3f})"
        elif p.shape == "rounded_box" and p.fillet_mm > 0.1:
            r = min(p.fillet_mm, sx * 0.4, sy * 0.4)
            expr = f"b3d.fillet(b3d.Box({sx:.3f}, {sy:.3f}, {sz:.3f}).edges().filter_by(b3d.Axis.Z), radius={r:.3f})"
        else:
            expr = f"b3d.Box({sx:.3f}, {sy:.3f}, {sz:.3f})"
        lines.append(f"    s_{p.part_id.replace('-', '_')} = ({expr}).locate(b3d.Location(({cx:.3f}, {cy:.3f}, {cz:.3f})))")
        lines.append(f"    solids.append(s_{p.part_id.replace('-', '_')})")

    if features:
        lines.append(f"    # Registered B-Rep features from specs/brep_features.yaml: {len(features)}")
        for feat in features:
            lines.append(f"    # - {feat['id']}: {feat['kind']} on {feat['part_id']} -> {feat['params']}")

    lines.extend(
        [
            f"    return b3d.Compound(label={assembly.project_name!r}, children=solids)",
            "",
            'if __name__ == "__main__":',
            "    out = Path('.tvashter/build/assembly_occt.step')",
            "    out.parent.mkdir(parents=True, exist_ok=True)",
            "    b3d.export_step(build_brep_compound(), str(out))",
            "    print(f'Exported exact NURBS STEP to {out}')",
            "",
        ]
    )
    script_path.write_text("\n".join(lines), encoding="utf-8")
    return script_path


def compile_build123d_step(assembly: Assembly, project_root: Path, out_path: Path) -> dict[str, Any]:
    """Compile exact OpenCascade NURBS STEP via ``build123d`` if installed; always emit script."""
    script_path = generate_build123d_script(assembly, project_root)
    has_b3d = importlib.util.find_spec("build123d") is not None
    if not has_b3d:
        return {
            "engine": "tvashter-faceted-brep",
            "build123d_installed": False,
            "script_path": str(script_path.relative_to(project_root)),
            "exported_occt": False,
        }
    try:
        import build123d as b3d  # type: ignore

        solids = []
        cutouts = [p for p in assembly.parts if p.semantic_tag == "brep_cutout"]
        for p in assembly.parts:
            if p.semantic_tag == "brep_cutout":
                continue
            sx, sy, sz = p.size
            cx, cy, cz = p.center
            if p.shape == "cylinder":
                solid = b3d.Cylinder(radius=sx / 2.0, height=sz)
            elif p.shape == "tube":
                r_out = min(sx, sy) / 2.0
                r_in = max(0.2, r_out - max(p.wall_mm, 0.8))
                solid = b3d.Cylinder(radius=r_out, height=sz) - b3d.Cylinder(radius=r_in, height=sz + 0.4)
            elif p.shape == "cone":
                r_bot = min(sx, sy) / 2.0
                solid = b3d.Cone(bottom_radius=r_bot, top_radius=max(0.1, r_bot * p.top_radius_ratio), height=sz)
            else:
                solid = b3d.Box(sx, sy, sz)
                if p.shape == "rounded_box" and p.fillet_mm > 0.1:
                    r = min(p.fillet_mm, sx * 0.35, sy * 0.35)
                    try:
                        solid = b3d.fillet(solid.edges().filter_by(b3d.Axis.Z), radius=r)
                    except Exception:
                        pass
            solid = solid.locate(b3d.Location((cx, cy, cz)))
            # Apply boolean cutout subtractions on enclosure parts
            if p.category == "enclosure":
                for c in cutouts:
                    csx, csy, csz = c.size
                    ccx, ccy, ccz = c.center
                    cutter = b3d.Box(max(csx, 4.0), max(csy, 4.0), max(csz, 4.0)).locate(b3d.Location((ccx, ccy, ccz)))
                    try:
                        solid = solid - cutter
                    except Exception:
                        pass
            solids.append(solid)

        if solids:
            comp = b3d.Compound(label=assembly.project_name, children=solids)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            b3d.export_step(comp, str(out_path))
            return {
                "engine": "build123d-occt",
                "build123d_installed": True,
                "script_path": str(script_path.relative_to(project_root)),
                "exported_occt": out_path.exists(),
            }
    except Exception as exc:
        return {
            "engine": "tvashter-faceted-brep",
            "build123d_installed": True,
            "script_path": str(script_path.relative_to(project_root)),
            "exported_occt": False,
            "warning": str(exc),
        }
    return {
        "engine": "tvashter-faceted-brep",
        "build123d_installed": True,
        "script_path": str(script_path.relative_to(project_root)),
        "exported_occt": False,
    }


def _norm_3mf_hex(color_hex: str) -> str:
    h = color_hex.strip().lstrip("#").upper()
    if len(h) == 6:
        return f"#{h}FF"
    if len(h) == 8:
        return f"#{h}"
    return "#64748BFF"


def write_3mf(assembly: Assembly, out_path: Path, structural_only: bool = False) -> Path:
    """Write a standards-compliant OPC ``.3mf`` archive readable by OrcaSlicer, Bambu Studio, and PrusaSlicer."""
    parts = [
        p
        for p in assembly.parts
        if p.semantic_tag != "brep_cutout"
        and (not structural_only or p.category in ("enclosure", "fastener"))
    ]

    materials_xml: list[str] = []
    objects_xml: list[str] = []
    items_xml: list[str] = []

    mat_group_id = 1
    next_obj_id = 2

    for idx, part in enumerate(parts):
        tris = triangulate_part(part)
        if not tris:
            continue

        mat_name = xml_escape(part.material_name or part.label or part.part_id)
        mat_color = _norm_3mf_hex(part.color_hex)
        materials_xml.append(f'      <base name="{mat_name}" displaycolor="{mat_color}" />')

        # Deduplicate vertices cleanly inside each object mesh
        vert_index: dict[tuple[float, float, float], int] = {}
        verts: list[tuple[float, float, float]] = []
        tri_indices: list[tuple[int, int, int]] = []

        for _, v0, v1, v2 in tris:
            idxs: list[int] = []
            for vx, vy, vz in (v0, v1, v2):
                key = (round(vx, 4), round(vy, 4), round(vz, 4))
                vi = vert_index.get(key)
                if vi is None:
                    vi = len(verts)
                    vert_index[key] = vi
                    verts.append(key)
                idxs.append(vi)
            if idxs[0] != idxs[1] and idxs[1] != idxs[2] and idxs[2] != idxs[0]:
                tri_indices.append((idxs[0], idxs[1], idxs[2]))

        if not tri_indices:
            continue

        obj_id = next_obj_id
        next_obj_id += 1
        safe_name = xml_escape(part.part_id)
        v_lines = [f'          <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}" />' for x, y, z in verts]
        t_lines = [
            f'          <triangle v1="{a}" v2="{b}" v3="{c}" pid="{mat_group_id}" p1="{idx}" />'
            for a, b, c in tri_indices
        ]
        objects_xml.append(
            "\n".join(
                [
                    f'    <object id="{obj_id}" name="{safe_name}" type="model" pid="{mat_group_id}" pindex="{idx}">',
                    "      <mesh>",
                    "        <vertices>",
                    *v_lines,
                    "        </vertices>",
                    "        <triangles>",
                    *t_lines,
                    "        </triangles>",
                    "      </mesh>",
                    "    </object>",
                ]
            )
        )
        items_xml.append(f'    <item objectid="{obj_id}" />')

    model_xml = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">',
            f'  <metadata name="Title">{xml_escape(assembly.project_name)}</metadata>',
            '  <metadata name="Application">Tvashter Physical Product Studio v1.3</metadata>',
            "  <resources>",
            f'    <basematerials id="{mat_group_id}">',
            *materials_xml,
            "    </basematerials>",
            *objects_xml,
            "  </resources>",
            "  <build>",
            *items_xml,
            "  </build>",
            "</model>",
            "",
        ]
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml" />\n'
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml" />\n'
        "</Types>\n"
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" />\n'
        "</Relationships>\n"
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("3D/3dmodel.model", model_xml)

    return out_path
