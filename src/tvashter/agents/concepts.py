"""First-Concept 3-Direction Explorer and Interactive Human Lock Trade-Off Resolver."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..chat_store import append_chat_message, create_snapshot
from ..engine import build_assembly, export_assembly, render_views, verify_assembly
from ..workspace import set_param_lock, update_params
from ..yaml_io import dump_yaml_file, load_yaml_file


def explore_concept_directions(project_root: Path, brief: str) -> dict[str, Any]:
    """Generate 3 distinct, concrete, manufacturable concept directions for a product brief."""
    text = brief.lower()
    if any(k in text for k in ("lamp", "light", "desk")):
        directions = [
            {
                "id": "compact_halo",
                "title": "Direction 1 — Compact Desk Halo",
                "tagline": "Low-profile aluminum base with warm frosted diffuser",
                "template": "desk-lamp",
                "updates": {"base_diameter_mm": 96.0, "stem_height_mm": 135.0, "shade_diameter_mm": 110.0},
                "est_mass_g": 420.0,
                "est_unit_cost_q100_usd": 88.0,
                "tradeoff": "Smallest desk footprint, softer ambient pool.",
            },
            {
                "id": "studio_architect",
                "title": "Direction 2 — Studio Architect Tower",
                "tagline": "Tall weighted base for wide workstation illumination",
                "template": "desk-lamp",
                "updates": {"base_diameter_mm": 116.0, "stem_height_mm": 185.0, "shade_diameter_mm": 135.0},
                "est_mass_g": 560.0,
                "est_unit_cost_q100_usd": 112.0,
                "tradeoff": "Wider light coverage & higher ballast weight.",
            },
            {
                "id": "rugged_workshop",
                "title": "Direction 3 — Heavy CNC Workshop Lamp",
                "tagline": "Thick 4.0 mm shell for garage/bench durability",
                "template": "desk-lamp",
                "updates": {"base_diameter_mm": 122.0, "stem_height_mm": 160.0, "wall_thickness_mm": 4.0},
                "est_mass_g": 640.0,
                "est_unit_cost_q100_usd": 128.0,
                "tradeoff": "Maximum stability and impact strength.",
            },
        ]
    elif any(k in text for k in ("drone", "quad", "uav")):
        directions = [
            {
                "id": "micro_agile",
                "title": "Direction 1 — Agile 125mm Micro Racer",
                "tagline": "Lightweight 2.5mm plate for tight indoor agility",
                "template": "mini-drone-frame",
                "updates": {"arm_span_mm": 125.0, "wall_thickness_mm": 2.5},
                "est_mass_g": 138.0,
                "est_unit_cost_q100_usd": 36.0,
                "tradeoff": "Fastest response, tighter internal flight stack.",
            },
            {
                "id": "balanced_freestyle",
                "title": "Direction 2 — Balanced 150mm Freestyle",
                "tagline": "Rigid 3.5mm carbon-nylon X-frame",
                "template": "mini-drone-frame",
                "updates": {"arm_span_mm": 150.0, "wall_thickness_mm": 3.5},
                "est_mass_g": 152.0,
                "est_unit_cost_q100_usd": 39.7,
                "tradeoff": "Best mix of crash resistance and flight time.",
            },
            {
                "id": "heavy_payload",
                "title": "Direction 3 — 180mm Heavy-Lift Platform",
                "tagline": "5.0mm reinforced frame for camera / LiDAR payload",
                "template": "mini-drone-frame",
                "updates": {"arm_span_mm": 180.0, "wall_thickness_mm": 5.0},
                "est_mass_g": 192.0,
                "est_unit_cost_q100_usd": 47.0,
                "tradeoff": "Carries heavier sensors, larger transport envelope.",
            },
        ]
    else:
        directions = [
            {
                "id": "pocket_slim",
                "title": "Direction 1 — Ultra-Slim Pocket (LiPo)",
                "tagline": "76 × 50 × 22 mm PETG shell with 1000 mAh flat LiPo",
                "template": "smart-enclosure",
                "updates": {"case_length_mm": 76.0, "case_depth_mm": 50.0, "case_height_mm": 22.0, "wall_thickness_mm": 2.0, "battery_type": "lipo_603450", "shell_material": "PETG"},
                "est_mass_g": 78.0,
                "est_unit_cost_q100_usd": 29.5,
                "tradeoff": "Slimmest pocket comfort (~34 hr battery).",
            },
            {
                "id": "endurance_18650",
                "title": "Direction 2 — Multi-Day Endurance (18650)",
                "tagline": "82 × 72 × 26 mm rugged shell with 3200 mAh 18650 cell",
                "template": "smart-enclosure",
                "updates": {"case_length_mm": 82.0, "case_depth_mm": 72.0, "case_height_mm": 26.0, "wall_thickness_mm": 2.4, "battery_type": "cell_18650", "shell_material": "PETG"},
                "est_mass_g": 122.0,
                "est_unit_cost_q100_usd": 33.2,
                "tradeoff": "3.2× longer battery runtime, slightly deeper body.",
            },
            {
                "id": "cnc_pro_alu",
                "title": "Direction 3 — Precision CNC Aluminum 6061",
                "tagline": "78 × 52 × 24 mm anodized metal housing with superior thermal cooling",
                "template": "smart-enclosure",
                "updates": {"case_length_mm": 78.0, "case_depth_mm": 52.0, "case_height_mm": 24.0, "wall_thickness_mm": 2.0, "battery_type": "lipo_603450", "shell_material": "ALU6061"},
                "est_mass_g": 116.0,
                "est_unit_cost_q100_usd": 49.0,
                "tradeoff": "Premium metal finish & 5× higher strength, higher unit cost.",
            },
        ]

    append_chat_message(
        project_root,
        role="assistant",
        text=f"Here are **3 concrete product directions** for *\"{brief}\"*. Click any card below to compile its live 3D workspace immediately:",
        provider="claude",
        effort="balanced",
        metadata={"concept_directions": directions, "brief": brief},
    )
    return {"brief": brief, "directions": directions}


def apply_concept_direction(
    project_root: Path,
    direction_id: str,
    template: str,
    updates: dict[str, Any],
    title: str = "",
) -> dict[str, Any]:
    """Activate and compile a selected concept direction cleanly into the workspace."""
    manifest_path = project_root / "tvashter.yaml"
    if manifest_path.exists():
        doc = load_yaml_file(manifest_path)
        proj = doc.get("project", {})
        proj["built"] = True
        proj["template"] = template
        doc["project"] = proj
        dump_yaml_file(manifest_path, doc)

    # Apply valid parameter updates present in specs/params.yaml
    params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
    known = params_doc.get("parameters", {})
    valid_updates = {k: v for k, v in updates.items() if k in known}
    if valid_updates:
        update_params(project_root, valid_updates, actor="human")

    assembly = build_assembly(project_root)
    exports = export_assembly(assembly, project_root)
    report = verify_assembly(assembly, project_root)
    render_views(assembly, project_root, report=report)
    snap = create_snapshot(project_root, label=f"Selected concept: {title or direction_id}", provider="human")
    append_chat_message(
        project_root,
        role="assistant",
        text=f"Built **{title or direction_id}** ({assembly.outer_envelope_mm[0]} × {assembly.outer_envelope_mm[1]} × {assembly.outer_envelope_mm[2]} mm, {assembly.total_mass_g} g, Hardware CI: {'PASS' if report.passed else 'CHECK'}).",
        provider="human",
        snapshot_id=snap["id"],
    )
    return {"direction_id": direction_id, "snapshot": snap, "exports": exports, "passed": report.passed}


def build_lock_tradeoff_card(
    locked_keys: list[str],
    requested_updates: dict[str, Any],
) -> dict[str, Any]:
    """Build a structured Human Lock Trade-Off Card for interactive 1-click Chat resolution."""
    keys_str = ", ".join(locked_keys)
    return {
        "locked_keys": locked_keys,
        "requested_updates": requested_updates,
        "explanation": (
            f"You locked `{keys_str}`, so the AI refused to overwrite it silently. "
            "Choose how you want to resolve this physical trade-off:"
        ),
        "choices": [
            {
                "id": "unlock_and_apply",
                "label": f"Temporarily unlock {keys_str} & apply change",
                "locked_keys": locked_keys,
                "updates": requested_updates,
            },
            {
                "id": "keep_locked_compact",
                "label": f"Keep {keys_str} locked & switch to compact LiPo 603450",
                "locked_keys": locked_keys,
                "updates": {"battery_type": "lipo_603450"},
            },
        ],
    }


def apply_lock_tradeoff_choice(
    project_root: Path,
    choice_id: str,
    locked_keys: list[str],
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Execute the human's 1-click choice from a Human Lock Trade-Off Card."""
    if choice_id == "unlock_and_apply":
        for k in locked_keys:
            set_param_lock(project_root, k, False)
        applied = update_params(project_root, updates, actor="human")["applied"]
        for k in locked_keys:
            set_param_lock(project_root, k, True)
        note = f"Temporarily unlocked {', '.join(locked_keys)}, applied {applied}, and re-locked safely."
    else:
        params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
        valid = {k: v for k, v in updates.items() if k in params_doc.get("parameters", {})}
        applied = update_params(project_root, valid, actor="human")["applied"] if valid else {}
        note = f"Kept {', '.join(locked_keys)} locked and applied compact alternative: {applied}."

    assembly = build_assembly(project_root)
    exports = export_assembly(assembly, project_root)
    report = verify_assembly(assembly, project_root)
    render_views(assembly, project_root, report=report)
    snap = create_snapshot(project_root, label=f"Lock tradeoff: {choice_id}", provider="human")
    append_chat_message(
        project_root,
        role="assistant",
        text=f"{note} Hardware CI: {'ALL PASS' if report.passed else 'Check issues'}.",
        provider="human",
        snapshot_id=snap["id"],
    )
    return {"applied": applied, "snapshot": snap, "passed": report.passed, "note": note}
