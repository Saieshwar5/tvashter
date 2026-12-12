"""Editable Parametric Feature Tree with History Rollback & Live CSG Rebuild (`specs/feature_tree.yaml`).

Gives both beginners and CAD professionals a Fusion/SolidWorks-style ordered feature history:
  - ``sketch_extrude``  (extrude a solved 2D sketch or inline polygon into a 3D solid)
  - ``revolve``         (revolve a 2D (r, z) profile around the Z axis)
  - ``loft``            (loft smooth transitions across multiple Z cross-sections)
  - ``chamfer_box``     (45-degree edge-chamfered solid)
  - ``boolean_cut``     (real Manifold3D subtraction of a box/cylinder tool from a target part)
  - ``boolean_union``   (real Manifold3D union fusing two parts)
  - ``boolean_intersect`` (real Manifold3D intersection)
  - ``fillet``          (vertical corner rounding on target part)
Supports add, edit-in-place, delete, toggle enabled, reorder, and rollback_index!
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..schema import Box3D
from ..yaml_io import dump_yaml_file, load_yaml_file
from .csg_kernel import (
    apply_boolean_op,
    build_chamfered_box_part,
    build_extruded_polygon_part,
    build_lofted_part,
    build_revolved_part,
    evaluate_bezier_spline,
)
from .sketch import get_sketch, solve_sketch

VALID_TREE_KINDS = (
    "sketch_extrude",
    "revolve",
    "loft",
    "chamfer_box",
    "boolean_cut",
    "boolean_union",
    "boolean_intersect",
    "fillet",
)


def _tree_file(project_root: Path) -> Path:
    return project_root / "specs" / "feature_tree.yaml"


def load_feature_tree(project_root: Path) -> dict[str, Any]:
    path = _tree_file(project_root)
    if not path.exists():
        return {"rollback_index": None, "features": []}
    doc = load_yaml_file(path)
    if not isinstance(doc, dict):
        return {"rollback_index": None, "features": []}
    feats = [dict(f) for f in (doc.get("features") or []) if isinstance(f, dict)]
    return {"rollback_index": doc.get("rollback_index"), "features": feats}


def save_feature_tree(project_root: Path, tree: dict[str, Any]) -> dict[str, Any]:
    dump_yaml_file(_tree_file(project_root), tree)
    return tree


def add_tree_feature(
    project_root: Path,
    *,
    kind: str,
    name: str = "",
    params: dict[str, Any] | None = None,
    enabled: bool = True,
) -> dict[str, Any]:
    k = kind.strip().lower()
    if k not in VALID_TREE_KINDS:
        raise ValueError(f"Unsupported feature tree kind {kind!r}. Allowed: {VALID_TREE_KINDS}")
    tree = load_feature_tree(project_root)
    feats = tree["features"]
    existing_nums = [int(f["id"].split("_")[1]) for f in feats if str(f.get("id", "")).startswith("ft_") and f["id"].split("_")[1].isdigit()]
    next_n = (max(existing_nums) + 1) if existing_nums else (len(feats) + 1)
    fid = f"ft_{next_n:03d}"
    entry = {
        "id": fid,
        "kind": k,
        "name": name.strip() or f"{k.replace('_', ' ').title()} {next_n}",
        "enabled": bool(enabled),
        "params": dict(params or {}),
    }
    feats.append(entry)
    tree["features"] = feats
    save_feature_tree(project_root, tree)
    return entry


def update_tree_feature(
    project_root: Path,
    feature_id: str,
    *,
    params: dict[str, Any] | None = None,
    enabled: bool | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    tree = load_feature_tree(project_root)
    for feat in tree["features"]:
        if feat.get("id") == feature_id:
            if params is not None:
                merged = dict(feat.get("params") or {})
                merged.update(params)
                feat["params"] = merged
            if enabled is not None:
                feat["enabled"] = bool(enabled)
            if name is not None:
                feat["name"] = name.strip() or feat["name"]
            save_feature_tree(project_root, tree)
            return feat
    raise FileNotFoundError(f"Feature {feature_id!r} not found.")


def delete_tree_feature(project_root: Path, feature_id: str) -> bool:
    tree = load_feature_tree(project_root)
    before = len(tree["features"])
    tree["features"] = [f for f in tree["features"] if f.get("id") != feature_id]
    if len(tree["features"]) == before:
        return False
    if tree["rollback_index"] is not None and int(tree["rollback_index"]) > len(tree["features"]):
        tree["rollback_index"] = None
    save_feature_tree(project_root, tree)
    return True


def set_feature_rollback(project_root: Path, rollback_index: int | None) -> dict[str, Any]:
    """Set the parametric history rollback bar (execute only the first ``rollback_index`` features, or None for all)."""
    tree = load_feature_tree(project_root)
    if rollback_index is not None:
        idx = max(0, min(len(tree["features"]), int(rollback_index)))
        tree["rollback_index"] = idx
    else:
        tree["rollback_index"] = None
    return save_feature_tree(project_root, tree)


def execute_feature_tree(project_root: Path, parts: list[Box3D]) -> tuple[list[Box3D], list[dict[str, Any]]]:
    """Execute the ordered parametric feature tree up to ``rollback_index``, mutating/appending solids."""
    tree = load_feature_tree(project_root)
    feats = tree["features"]
    if not feats:
        return parts, []

    limit = len(feats) if tree["rollback_index"] is None else max(0, min(len(feats), int(tree["rollback_index"])))
    by_id = {p.part_id: p for p in parts}
    exec_log: list[dict[str, Any]] = []

    for idx, feat in enumerate(feats):
        fid = str(feat.get("id", f"ft_{idx + 1:03d}"))
        if idx >= limit:
            exec_log.append({"id": fid, "status": "rolled_back"})
            continue
        if not feat.get("enabled", True):
            exec_log.append({"id": fid, "status": "suppressed"})
            continue

        kind = str(feat.get("kind", "")).lower()
        p = dict(feat.get("params") or {})

        try:
            if kind == "sketch_extrude":
                poly = p.get("polygon")
                if not poly and p.get("sketch_id"):
                    sk = get_sketch(project_root, str(p["sketch_id"]))
                    if sk is not None:
                        solved = solve_sketch(sk)
                        poly = solved["polygon_mm"]
                if p.get("spline_points") and not poly:
                    poly = evaluate_bezier_spline(p["spline_points"], closed=True)
                if not poly or len(poly) < 3:
                    exec_log.append({"id": fid, "status": "skipped", "reason": "missing_polygon"})
                    continue
                part_id = str(p.get("part_id") or fid)
                solid = build_extruded_polygon_part(
                    part_id=part_id,
                    label=str(feat.get("name") or part_id),
                    polygon_2d=[(float(pt[0]), float(pt[1])) for pt in poly],
                    height_mm=float(p.get("height_mm", 8.0)),
                    z_base_mm=float(p.get("z_base_mm", 0.0)),
                    color_hex=str(p.get("color_hex", "#38bdf8")),
                    category=str(p.get("category", "enclosure")),
                )
                parts.append(solid)
                by_id[solid.part_id] = solid
                exec_log.append({"id": fid, "status": "ok", "part_id": solid.part_id, "volume_mm3": round(solid.volume_mm3, 2)})

            elif kind == "revolve":
                profile = p.get("profile_rz") or [[4.0, 0.0], [10.0, 0.0], [8.0, 14.0], [4.0, 14.0]]
                part_id = str(p.get("part_id") or fid)
                solid = build_revolved_part(
                    part_id=part_id,
                    label=str(feat.get("name") or part_id),
                    rz_profile=[(float(pt[0]), float(pt[1])) for pt in profile],
                    segments=int(p.get("segments", 36)),
                    revolve_degrees=float(p.get("degrees", 360.0)),
                    center_xy=(float(p.get("x_mm", 0.0)), float(p.get("y_mm", 0.0))),
                    z_offset_mm=float(p.get("z_mm", 0.0)),
                    color_hex=str(p.get("color_hex", "#94a3b8")),
                )
                parts.append(solid)
                by_id[solid.part_id] = solid
                exec_log.append({"id": fid, "status": "ok", "part_id": solid.part_id, "volume_mm3": round(solid.volume_mm3, 2)})

            elif kind == "loft":
                sections = p.get("sections") or []
                part_id = str(p.get("part_id") or fid)
                solid = build_lofted_part(
                    part_id=part_id,
                    label=str(feat.get("name") or part_id),
                    sections=sections,
                    color_hex=str(p.get("color_hex", "#38bdf8")),
                )
                parts.append(solid)
                by_id[solid.part_id] = solid
                exec_log.append({"id": fid, "status": "ok", "part_id": solid.part_id, "volume_mm3": round(solid.volume_mm3, 2)})

            elif kind == "chamfer_box":
                part_id = str(p.get("part_id") or fid)
                ctr = p.get("center_mm", [0.0, 0.0, 6.0])
                sz = p.get("size_mm", [20.0, 20.0, 12.0])
                solid = build_chamfered_box_part(
                    part_id=part_id,
                    label=str(feat.get("name") or part_id),
                    center=(float(ctr[0]), float(ctr[1]), float(ctr[2])),
                    size=(float(sz[0]), float(sz[1]), float(sz[2])),
                    chamfer_mm=float(p.get("chamfer_mm", 2.0)),
                    color_hex=str(p.get("color_hex", "#64748b")),
                )
                parts.append(solid)
                by_id[solid.part_id] = solid
                exec_log.append({"id": fid, "status": "ok", "part_id": solid.part_id, "volume_mm3": round(solid.volume_mm3, 2)})

            elif kind in ("boolean_cut", "boolean_union", "boolean_intersect"):
                target_id = str(p.get("target_part_id", ""))
                target = by_id.get(target_id)
                if target is None:
                    exec_log.append({"id": fid, "status": "skipped", "reason": f"target_not_found:{target_id}"})
                    continue
                tool_part_id = p.get("tool_part_id")
                if tool_part_id and tool_part_id in by_id:
                    tool = by_id[str(tool_part_id)]
                else:
                    ctr = p.get("center_mm", list(target.center))
                    sz = p.get("size_mm", [8.0, 8.0, max(target.size[2] + 4.0, 10.0)])
                    tool = Box3D(
                        part_id=f"{fid}_tool",
                        label="Boolean Tool",
                        category="enclosure",
                        source_file="specs/feature_tree.yaml",
                        semantic_tag="csg_tool",
                        center=(float(ctr[0]), float(ctr[1]), float(ctr[2])),
                        size=(float(sz[0]), float(sz[1]), float(sz[2])),
                        color_hex="#0f172a",
                        shape=str(p.get("tool_shape", "cylinder")),
                    )
                op_map = {"boolean_cut": "difference", "boolean_union": "union", "boolean_intersect": "intersection"}
                res = apply_boolean_op(target, tool, op=op_map[kind])
                exec_log.append({"id": fid, "status": "ok" if res.get("applied") else "skipped", **res})

            elif kind == "fillet":
                target = by_id.get(str(p.get("target_part_id", "")))
                if target is not None and target.shape == "box":
                    target.shape = "rounded_box"
                    target.fillet_mm = max(0.2, float(p.get("radius_mm", 2.5)))
                    exec_log.append({"id": fid, "status": "ok", "target_part_id": target.part_id})
                else:
                    exec_log.append({"id": fid, "status": "skipped"})
        except Exception as exc:
            exec_log.append({"id": fid, "status": "error", "error": str(exc)})

    return parts, exec_log
