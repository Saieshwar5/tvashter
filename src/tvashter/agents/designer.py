"""Autonomous Natural-Language-to-Engineering Planner & Closed-Loop Design-Simulate-Repair Engine.

Bridges frontier CLI agents (`claude`, `codex`, `agy`) and direct LLM HTTP APIs
(Anthropic / OpenAI / Gemini when keys are configured) with Tvashter's deterministic
physics solvers (CalculiX FEA, SciPy 3D FVM Thermal, MuJoCo Dynamics, Pin-Level ECAD DRC,
3D PCB Co-Sim, and Hardware CI) so an arbitrary natural-language product brief compiles
into a verified, factory-ready physical product — automatically diagnosing and repairing
collisions, structural stress failures, thermal overheating, and clearance clashes.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ..ecad import build_kicad_and_fab_pack, run_pcb_mechanical_cosim
from ..engine import (
    add_brep_feature,
    add_emboss_feature,
    add_tree_feature,
    build_assembly,
    export_assembly,
    list_brep_features,
    render_views,
    run_dfm_analysis,
    verify_assembly,
)
from ..history import ensure_baseline_history, record_history_point
from ..sim import run_industrial_sim_suite
from ..yaml_io import dump_yaml_file, load_yaml_file
from .concepts import build_lock_tradeoff_card
from .runner import stream_provider_turn


def parse_freeform_product_brief(brief: str) -> dict[str, Any]:
    """Parse an arbitrary free-form natural-language product description into a complete engineering spec."""
    text = brief.strip()
    low = text.lower()

    # 1. Domain / Base template selection
    has_enclosure_noun = any(k in low for k in ("enclosure", "sensor box", "box", "case", "housing", "pod"))
    if any(k in low for k in ("drone", "quadcopter", "uav", "fpv", "multirotor")) and not has_enclosure_noun:
        template = "mini-drone-frame"
    elif any(k in low for k in ("robot arm", "robotic arm", "servo arm", "manipulator", "gripper link")):
        template = "robot-arm-link"
    elif any(k in low for k in ("lamp", "light", "lantern", "luminaire")) and not has_enclosure_noun:
        template = "desk-lamp"
    elif any(k in low for k in ("bracket", "mount plate", "gimbal", "cnc plate", "gusset")) and not has_enclosure_noun:
        template = "cnc-bracket"
    else:
        template = "smart-enclosure"

    # 2. Extract material preference
    material = None
    if any(k in low for k in ("aluminum", "aluminium", "alu6061", "cnc metal", "machined metal")):
        material = "ALU6061"
    elif "carbon" in low:
        material = "CARBON"
    elif "abs" in low:
        material = "ABS"
    elif "pla" in low:
        material = "PLA"
    elif "petg" in low or "outdoor" in low or "waterproof" in low or "weather" in low:
        material = "PETG"

    # 3. Extract battery preference
    battery_type = None
    if "18650" in low:
        battery_type = "cell_18650"
    elif "18350" in low:
        battery_type = "cell_18350"
    elif any(k in low for k in ("lipo", "flat battery", "603450", "slim battery")):
        battery_type = "lipo_603450"

    # 4. Extract explicit dimensions (e.g. "90x60x28mm" or "length 88mm")
    params: dict[str, Any] = {}
    if material:
        params["shell_material"] = material
    if battery_type and template == "smart-enclosure":
        params["battery_type"] = battery_type

    m_triple = re.search(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*mm", low)
    if m_triple and template == "smart-enclosure":
        params["case_length_mm"] = float(m_triple.group(1))
        params["case_depth_mm"] = float(m_triple.group(2))
        params["case_height_mm"] = float(m_triple.group(3))

    dim_regexes = {
        "case_length_mm": r"(?:length|long|wide|width)\s*(?:of|to|=|:)?\s*(\d+(?:\.\d+)?)\s*mm",
        "case_depth_mm": r"(?:depth|deep)\s*(?:of|to|=|:)?\s*(\d+(?:\.\d+)?)\s*mm",
        "case_height_mm": r"(?:height|tall)\s*(?:of|to|=|:)?\s*(\d+(?:\.\d+)?)\s*mm",
        "wall_thickness_mm": r"(?:wall(?:\s+thickness)?)\s*(?:of|to|=|:)?\s*(\d+(?:\.\d+)?)\s*mm",
        "arm_span_mm": r"(?:span|wheelbase)\s*(?:of|to|=|:)?\s*(\d+(?:\.\d+)?)\s*mm",
        "arm_length_mm": r"(?:arm\s+length|reach)\s*(?:of|to|=|:)?\s*(\d+(?:\.\d+)?)\s*mm",
    }
    for k, pat in dim_regexes.items():
        m = re.search(pat, low)
        if m:
            params[k] = float(m.group(1))

    # 5. Extract target engineering loads (Newtons, Watts, payload grams)
    m_load = re.search(r"(\d+(?:\.\d+)?)\s*(?:n\b|newton)", low)
    load_n = float(m_load.group(1)) if m_load else (45.0 if any(k in low for k in ("heavy", "rugged", "industrial")) else 25.0)

    m_watts = re.search(r"(\d+(?:\.\d+)?)\s*(?:w\b|watt)", low)
    power_w = float(m_watts.group(1)) if m_watts else (3.2 if any(k in low for k in ("high power", "solar", "charger", "motor", "purifier")) else 1.8)

    m_payload = re.search(r"(\d+(?:\.\d+)?)\s*(?:g\b|gram)", low)
    payload_g = float(m_payload.group(1)) if m_payload else 150.0

    # 6. Extract mechanical B-Rep & CSG features from natural language
    brep_features: list[dict[str, Any]] = []
    tree_features: list[dict[str, Any]] = []
    emboss_items: list[dict[str, Any]] = []

    if any(k in low for k in ("vent", "grille", "airflow", "cooling", "air quality", "plant", "sensor", "purifier")):
        brep_features.append(
            {
                "kind": "vent_grille",
                "part_id": "enclosure_lid" if template == "smart-enclosure" else "enclosure_base",
                "label": "Cooling & Sensor Vent Grille",
                "params": {"count": 5, "slot_width_mm": 2.0, "slot_length_mm": 16.0, "pitch_mm": 4.2},
            }
        )

    if any(k in low for k in ("screw boss", "heat-set", "heat set", "m3", "m2", "bolted", "serviceable")):
        insert = "M2.5" if "m2.5" in low else ("M2" if "m2" in low else ("M4" if "m4" in low else "M3"))
        brep_features.append(
            {
                "kind": "screw_boss",
                "part_id": "enclosure_base",
                "label": f"{insert} Heat-Set Mounting Boss",
                "params": {"heat_set_insert": insert, "x_mm": -26.0, "y_mm": -16.0},
            }
        )

    if any(k in low for k in ("snap", "snap-fit", "clip", "tool-less")):
        brep_features.append(
            {
                "kind": "snap_clip",
                "part_id": "enclosure_base",
                "label": "Snap-Fit Closure Clip",
                "params": {"edge": "front", "width_mm": 8.0},
            }
        )

    if any(k in low for k in ("rounded", "fillet", "ergonomic", "smooth", "handheld")):
        brep_features.append(
            {
                "kind": "fillet",
                "part_id": "enclosure_base",
                "label": "Ergonomic Corner Fillet",
                "params": {"radius_mm": 3.0},
            }
        )

    if any(k in low for k in ("wall-mount", "wall mount", "mounting ear", "mounting tab", "flange")):
        tree_features.append(
            {
                "kind": "sketch_extrude",
                "name": "Wall-Mount Left Flange",
                "params": {
                    "part_id": "wall_mount_flange_l",
                    "polygon": [[-50.0, -10.0], [-39.0, -10.0], [-39.0, 10.0], [-50.0, 10.0]],
                    "height_mm": 3.0,
                    "z_base_mm": 0.0,
                    "color_hex": "#475569",
                },
            }
        )
        tree_features.append(
            {
                "kind": "boolean_cut",
                "name": "Wall-Mount Screw Hole",
                "params": {
                    "target_part_id": "wall_mount_flange_l",
                    "center_mm": [-45.0, 0.0, 1.5],
                    "size_mm": [4.2, 4.2, 8.0],
                    "tool_shape": "cylinder",
                },
            }
        )

    if any(k in low for k in ("knob", "dial", "rotary", "encoder")):
        tree_features.append(
            {
                "kind": "revolve",
                "name": "Ergonomic Rotary Dial Knob",
                "params": {
                    "part_id": "rotary_knob",
                    "profile_rz": [[2.0, 0.0], [9.5, 0.0], [8.5, 9.0], [2.0, 9.0]],
                    "x_mm": 0.0,
                    "y_mm": 0.0,
                    "z_mm": 24.5,
                    "color_hex": "#f97316",
                },
            }
        )

    if any(k in low for k in ("chamfer", "bezel")):
        tree_features.append(
            {
                "kind": "chamfer_box",
                "name": "Chamfered Top Bezel",
                "params": {
                    "part_id": "chamfer_bezel",
                    "center_mm": [0.0, 0.0, 26.0],
                    "size_mm": [32.0, 18.0, 3.0],
                    "chamfer_mm": 1.0,
                    "color_hex": "#334155",
                },
            }
        )

    # Extract quoted emboss label (e.g. embossed "FLORA" or label 'NOVA')
    m_emb = re.search(r"(?:emboss(?:ed)?|deboss(?:ed)?|engrave(?:d)?|logo|label)\s+['\"]([A-Za-z0-9 _-]{2,20})['\"]", text, flags=re.IGNORECASE)
    if m_emb:
        emboss_items.append(
            {
                "part_id": "enclosure_lid" if template == "smart-enclosure" else "enclosure_base",
                "face": "top",
                "text": m_emb.group(1).strip(),
                "depth_mm": -0.6 if "deboss" in low or "engrave" in low else 0.8,
            }
        )

    return {
        "brief": text,
        "template": template,
        "params": params,
        "load_n": load_n,
        "power_w": power_w,
        "payload_g": payload_g,
        "brep_features": brep_features,
        "tree_features": tree_features,
        "emboss_items": emboss_items,
        "fab_preset": "XOMETRY_CNC_3AXIS" if material == "ALU6061" else "DEFAULT_FDM",
        "planner_engine": "tvashter-nl-engineering-planner-v1.9",
    }


def plan_with_frontier_provider(
    project_root: Path,
    brief: str,
    *,
    provider: str = "auto",
    timeout_s: int = 45,
) -> dict[str, Any]:
    """Attempt live frontier CLI / LLM API structured planning when credentials are available, falling back cleanly to NL planner."""
    base_plan = parse_freeform_product_brief(brief)

    # 1. Optional direct Anthropic / OpenAI API structured JSON planning if env keys exist
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

    if provider in ("auto", "anthropic") and anthropic_key and provider != "offline":
        try:
            body = json.dumps(
                {
                    "model": os.environ.get("TVASHTER_ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
                    "max_tokens": 600,
                    "messages": [
                        {
                            "role": "user",
                            "content": (
                                "Return ONLY compact JSON with keys: template (smart-enclosure|desk-lamp|mini-drone-frame|robot-arm-link|cnc-bracket), "
                                "params (object), load_n (number), power_w (number). Product brief: " + brief
                            ),
                        }
                    ],
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=body,
                headers={"x-api-key": anthropic_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            txt = "".join(b.get("text", "") for b in data.get("content", []) if isinstance(b, dict))
            m = re.search(r"\{.*\}", txt, flags=re.DOTALL)
            if m:
                parsed = json.loads(m.group(0))
                if isinstance(parsed.get("params"), dict):
                    base_plan["params"].update(parsed["params"])
                base_plan["planner_engine"] = "anthropic-live-api"
                return base_plan
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass

    if provider in ("auto", "openai") and openai_key and provider != "offline":
        try:
            body = json.dumps(
                {
                    "model": os.environ.get("TVASHTER_OPENAI_MODEL", "gpt-4o-mini"),
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": "Output valid JSON with keys template, params, load_n, power_w."},
                        {"role": "user", "content": brief},
                    ],
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=body,
                headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            txt = data["choices"][0]["message"]["content"]
            parsed = json.loads(txt)
            if isinstance(parsed.get("params"), dict):
                base_plan["params"].update(parsed["params"])
            base_plan["planner_engine"] = "openai-live-api"
            return base_plan
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError):
            pass

    # 2. Optional live installed CLI stream (`claude`, `codex`, `agy`) when explicitly requested
    if provider in ("claude", "codex", "agy"):
        tokens: list[str] = []
        for ev in stream_provider_turn(project_root, provider, f"Plan JSON parameters for: {brief}", effort="balanced"):
            if ev.get("type") == "token" and ev.get("text"):
                tokens.append(str(ev["text"]))
        joined = "\n".join(tokens)
        m = re.search(r"\{.*\}", joined, flags=re.DOTALL)
        if m:
            try:
                parsed = json.loads(m.group(0))
                if isinstance(parsed.get("params"), dict):
                    base_plan["params"].update(parsed["params"])
                base_plan["planner_engine"] = f"cli-{provider}-live"
                base_plan["cli_transcript"] = joined[:1200]
            except json.JSONDecodeError:
                base_plan["cli_transcript"] = joined[:1200]

    return base_plan


def _diagnose_and_compute_repairs(
    project_root: Path,
    ci_report: dict[str, Any],
    cosim_report: dict[str, Any] | None,
    sim_report: dict[str, Any],
    *,
    current_airflow_m_s: float = 0.15,
) -> tuple[dict[str, Any], list[dict[str, Any]], float, list[str]]:
    """Inspect real Hardware CI, 3D PCB Co-Sim, CalculiX FEA, and 3D FVM Thermal failures and compute exact engineering repairs."""
    params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
    params = params_doc.get("parameters", {})
    asm = build_assembly(project_root)

    param_fixes: dict[str, Any] = {}
    extra_brep_fixes: list[dict[str, Any]] = []
    next_airflow = float(current_airflow_m_s)
    reasons: list[str] = []

    def _p_val(key: str, default: float) -> float:
        spec = params.get(key)
        return float(spec["value"]) if isinstance(spec, dict) and "value" in spec else default

    def _p_max(key: str, default: float) -> float:
        spec = params.get(key)
        return float(spec.get("max", default)) if isinstance(spec, dict) else default

    def _p_min(key: str, default: float) -> float:
        spec = params.get(key)
        return float(spec.get("min", default)) if isinstance(spec, dict) else default

    wall = _p_val("wall_thickness_mm", 2.2)
    bat = asm.get_part("battery_cell")
    pcb = asm.get_part("pcb_board")

    # 1. Hardware CI collisions, clearances, wall strength, mass budget, USB-C alignment
    for chk in ci_report.get("checks", []):
        if chk.get("status") != "FAIL":
            continue
        cname = chk.get("name")
        details = chk.get("details") or {}
        if cname == "inner_clearance" and "case_height_mm" in params:
            issues = details.get("issues", [])
            worst_gap = min((float(i.get("lid_clearance_mm", 0.0)) for i in issues), default=0.0)
            req = float(issues[0].get("required_mm", 1.0)) if issues else 1.0
            cur_h = _p_val("case_height_mm", 24.0)
            new_h = min(_p_max("case_height_mm", 45.0), round(cur_h + max(1.5, req - worst_gap + 0.8), 1))
            if new_h > cur_h:
                param_fixes["case_height_mm"] = max(param_fixes.get("case_height_mm", cur_h), new_h)
                reasons.append(f"Raised case_height_mm to {param_fixes['case_height_mm']} mm to fix lid clearance")
        elif cname == "zero_collisions":
            for col in details.get("collisions", []):
                pair = {col.get("part_a"), col.get("part_b")}
                if "battery_cell" in pair and ("wall_front" in pair or "wall_back" in pair) and bat and "case_depth_mm" in params:
                    req_d = bat.size[1] + 2.0 * wall + 3.5
                    cur_d = _p_val("case_depth_mm", 52.0)
                    new_d = min(_p_max("case_depth_mm", 85.0), round(max(cur_d + 2.5, req_d), 1))
                    param_fixes["case_depth_mm"] = max(param_fixes.get("case_depth_mm", cur_d), new_d)
                    reasons.append(f"Expanded case_depth_mm to {param_fixes['case_depth_mm']} mm to clear battery cell")
                if "battery_cell" in pair and "enclosure_lid" in pair and bat and "case_height_mm" in params:
                    req_h = bat.bounds[1][2] + wall + 2.0
                    cur_h = _p_val("case_height_mm", 24.0)
                    new_h = min(_p_max("case_height_mm", 45.0), round(max(cur_h + 2.5, req_h), 1))
                    param_fixes["case_height_mm"] = max(param_fixes.get("case_height_mm", cur_h), new_h)
                    reasons.append(f"Raised case_height_mm to {param_fixes['case_height_mm']} mm to clear battery height")
                if "battery_cell" in pair and ("pcb_board" in pair or "pcb_mcu" in pair or "pcb_capacitor" in pair) and bat and pcb and "case_length_mm" in params:
                    req_l = pcb.size[0] + bat.size[0] + 2.0 * wall + 8.0
                    cur_l = _p_val("case_length_mm", 78.0)
                    new_l = min(_p_max("case_length_mm", 110.0), round(max(cur_l + 4.0, req_l), 1))
                    param_fixes["case_length_mm"] = max(param_fixes.get("case_length_mm", cur_l), new_l)
                    reasons.append(f"Expanded case_length_mm to {param_fixes['case_length_mm']} mm to separate PCB and battery")
        elif cname == "wall_strength" and "wall_thickness_mm" in params:
            req_w = float(details.get("min_wall_thickness_mm", 1.6))
            param_fixes["wall_thickness_mm"] = max(param_fixes.get("wall_thickness_mm", wall), round(max(req_w + 0.5, 2.0), 1))
            reasons.append(f"Thickened wall_thickness_mm to {param_fixes['wall_thickness_mm']} mm for printability")
        elif cname == "mass_budget":
            mat_spec = params.get("shell_material", {})
            cur_mat = str(mat_spec.get("value", "PETG")).upper() if isinstance(mat_spec, dict) else "PETG"
            allowed_mats = list(mat_spec.get("options", [])) if isinstance(mat_spec, dict) else []
            min_w = _p_min("wall_thickness_mm", 1.4)
            if cur_mat == "ALU6061" and "wall_thickness_mm" in params and wall > min_w + 0.05:
                new_w = max(min_w, round(wall - 0.6, 1))
                param_fixes["wall_thickness_mm"] = new_w
                reasons.append(f"Mass exceeded budget -> lightened ALU6061 wall_thickness_mm to {new_w} mm")
            elif cur_mat == "ALU6061" and "CARBON" in allowed_mats:
                param_fixes["shell_material"] = "CARBON"
                reasons.append("Mass exceeded budget with ALU6061 -> switched to lightweight CARBON composite shell")
            elif cur_mat == "ALU6061" and "ABS" in allowed_mats:
                param_fixes["shell_material"] = "ABS"
                reasons.append("Mass exceeded budget with ALU6061 -> switched to lightweight ABS shell")
        elif cname == "usbc_alignment" and "usbc_cutout_z_offset_mm" in params:
            param_fixes["usbc_cutout_z_offset_mm"] = 0.0
            reasons.append("Re-centered USB-C cutout alignment to 0.0 mm")

    # 2. 3D PCB-to-Enclosure Co-Sim lid clearance clash
    if cosim_report and not cosim_report.get("passed", True) and "case_height_mm" in params:
        min_gap = cosim_report.get("min_lid_clearance_mm")
        if min_gap is not None and float(min_gap) < 1.0:
            cur_h = _p_val("case_height_mm", 24.0)
            new_h = min(_p_max("case_height_mm", 45.0), round(cur_h + (1.4 - float(min_gap)), 1))
            if new_h > cur_h:
                param_fixes["case_height_mm"] = max(param_fixes.get("case_height_mm", cur_h), new_h)
                reasons.append(f"Raised case_height_mm to {param_fixes['case_height_mm']} mm for 3D PCB sensor clearance")

    # 3. REAL CalculiX Volumetric FEA structural failure (Safety Factor < 1.5x)
    fea = sim_report.get("calculix_fea", {})
    if not fea.get("passed", True):
        cur_w = _p_val("wall_thickness_mm", 2.2)
        max_w = _p_max("wall_thickness_mm", 4.0)
        mat_spec = params.get("shell_material", {})
        cur_mat = str(mat_spec.get("value", "PETG")).upper() if isinstance(mat_spec, dict) else "PETG"
        allowed_mats = list(mat_spec.get("options", [])) if isinstance(mat_spec, dict) else []
        if "wall_thickness_mm" in params and cur_w + 0.4 <= max_w:
            new_w = min(max_w, round(cur_w + 0.8, 1))
            param_fixes["wall_thickness_mm"] = max(param_fixes.get("wall_thickness_mm", cur_w), new_w)
            reasons.append(f"CalculiX FEA SF={fea.get('min_safety_factor')}x < 1.5x -> thickened wall_thickness_mm to {param_fixes['wall_thickness_mm']} mm")
        elif "shell_material" in params and cur_mat not in ("ALU6061", "CARBON") and "ALU6061" in allowed_mats:
            param_fixes["shell_material"] = "ALU6061"
            if "wall_thickness_mm" in params and not params["wall_thickness_mm"].get("locked_by_human"):
                min_w = _p_min("wall_thickness_mm", 1.4)
                param_fixes["wall_thickness_mm"] = round(min(cur_w, max(min_w, 1.4)), 1)
            reasons.append(f"CalculiX FEA SF={fea.get('min_safety_factor')}x < 1.5x -> upgraded shell_material to ALU6061 (slim CNC wall)")

    # 4. REAL SciPy 3D FVM Thermal overheating failure (shell > 55C or junction > 85C)
    cfd = sim_report.get("elmer_cfd", {})
    if not cfd.get("passed", True):
        existing_brep = list_brep_features(project_root)
        has_vent = any(f.get("kind") == "vent_grille" for f in existing_brep)
        mat_spec = params.get("shell_material", {})
        cur_mat = str(mat_spec.get("value", "PETG")).upper() if isinstance(mat_spec, dict) else "PETG"
        allowed_mats = list(mat_spec.get("options", [])) if isinstance(mat_spec, dict) else []
        if not has_vent and asm.get_part("enclosure_lid") is not None:
            extra_brep_fixes.append(
                {
                    "kind": "vent_grille",
                    "part_id": "enclosure_lid",
                    "label": "Auto-Added Thermal Vent Grille",
                    "params": {"count": 6, "slot_width_mm": 2.2, "slot_length_mm": 18.0, "pitch_mm": 4.2},
                }
            )
            reasons.append(f"3D FVM Thermal exceeded limit (shell={cfd.get('shell_temp_c')}C, junc={cfd.get('junction_temp_c')}C) -> cut cooling vent grille in lid")
        elif next_airflow < 3.5:
            next_airflow = round(min(4.0, max(1.8, next_airflow * 2.2)), 2)
            reasons.append(f"3D FVM Thermal hot after venting -> activated micro-blower forced airflow ({next_airflow} m/s)")
        elif "shell_material" in params and cur_mat not in ("ALU6061", "CARBON") and "ALU6061" in allowed_mats:
            param_fixes["shell_material"] = "ALU6061"
            if "wall_thickness_mm" in params and not params["wall_thickness_mm"].get("locked_by_human"):
                min_w = _p_min("wall_thickness_mm", 1.4)
                param_fixes["wall_thickness_mm"] = round(min(wall, max(min_w, 1.4)), 1)
            reasons.append("3D FVM Thermal still hot -> switched shell_material to thin-wall ALU6061 heat-spreading housing")
        elif "case_length_mm" in params:
            cur_l = _p_val("case_length_mm", 78.0)
            new_l = min(_p_max("case_length_mm", 95.0), round(cur_l + 6.0, 1))
            if new_l > cur_l:
                param_fixes["case_length_mm"] = max(param_fixes.get("case_length_mm", cur_l), new_l)
                reasons.append(f"Expanded enclosure surface area (case_length_mm={new_l} mm) to lower thermal resistance")

    return param_fixes, extra_brep_fixes, next_airflow, reasons


def run_autonomous_design_loop(
    project_root: Path,
    brief: str = "",
    *,
    provider: str = "auto",
    load_n: float | None = None,
    power_w: float | None = None,
    airflow_m_s: float = 0.15,
    payload_g: float | None = None,
    max_iterations: int = 4,
    apply_brief: bool = True,
) -> dict[str, Any]:
    """Run a full closed-loop autonomous engineering cycle: Brief -> CAD/ECAD -> Real Solvers -> Diagnose -> Repair -> Re-Verify."""
    from ..workspace import init_project, update_params

    ensure_baseline_history(project_root, label="Before autonomous design loop")

    plan = plan_with_frontier_provider(project_root, brief or "Smart connected physical product", provider=provider) if brief else {
        "brief": "",
        "template": "smart-enclosure",
        "params": {},
        "load_n": 25.0,
        "power_w": 1.8,
        "payload_g": 150.0,
        "brep_features": [],
        "tree_features": [],
        "emboss_items": [],
        "fab_preset": "DEFAULT_FDM",
        "planner_engine": "current-workspace-repair",
    }

    eff_load = float(load_n) if load_n is not None else float(plan.get("load_n", 25.0))
    eff_power = float(power_w) if power_w is not None else float(plan.get("power_w", 1.8))
    eff_payload = float(payload_g) if payload_g is not None else float(plan.get("payload_g", 150.0))

    # Activate / initialize workspace template if empty
    manifest_path = project_root / "tvashter.yaml"
    if manifest_path.exists() and brief and apply_brief:
        manifest = load_yaml_file(manifest_path)
        proj_meta = manifest.get("project", {})
        if isinstance(proj_meta, dict) and proj_meta.get("built") is False:
            init_project(project_root, name=str(proj_meta.get("name", project_root.name)), template=plan["template"], empty_workspace=False)

    # Apply initial planned parameters, B-Rep features, CSG feature-tree parts, and embosses
    lock_blocked = False
    tradeoff_card: dict[str, Any] | None = None
    applied_initial_notes: list[str] = []

    if brief and apply_brief:
        params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
        valid_params = params_doc.get("parameters", {})
        clamped: dict[str, Any] = {}
        for k, v in (plan.get("params") or {}).items():
            if k in valid_params:
                spec = valid_params[k]
                if isinstance(spec, dict) and isinstance(v, (int, float)):
                    lo = float(spec.get("min", v))
                    hi = float(spec.get("max", v))
                    v = round(max(lo, min(hi, float(v))), 2)
                clamped[k] = v
        if clamped:
            try:
                update_params(project_root, clamped, actor="agent")
                applied_initial_notes.append(f"Applied planned params: {clamped}")
            except PermissionError as exc:
                lock_blocked = True
                locked_keys = [k for k in clamped if isinstance(valid_params.get(k), dict) and valid_params[k].get("locked_by_human")]
                tradeoff_card = build_lock_tradeoff_card(locked_keys or list(clamped.keys()), clamped)
                applied_initial_notes.append(f"Paused on Human Lock: {exc}")

        if not lock_blocked:
            asm_now = build_assembly(project_root)
            for bf in plan.get("brep_features") or []:
                if asm_now.get_part(bf["part_id"]) is not None:
                    add_brep_feature(project_root, kind=bf["kind"], part_id=bf["part_id"], params=bf.get("params"), label=bf.get("label", ""))
                    applied_initial_notes.append(f"Added B-Rep {bf['kind']} on {bf['part_id']}")
            for tf in plan.get("tree_features") or []:
                add_tree_feature(project_root, kind=tf["kind"], name=tf["name"], params=tf.get("params"))
                applied_initial_notes.append(f"Added CSG tree feature {tf['name']}")
            for em in plan.get("emboss_items") or []:
                if asm_now.get_part(em["part_id"]) is not None:
                    add_emboss_feature(project_root, part_id=em["part_id"], face=em["face"], text=em["text"], depth_mm=float(em["depth_mm"]))
                    applied_initial_notes.append(f"Embossed '{em['text']}' on {em['part_id']}")

    iterations: list[dict[str, Any]] = []
    all_passed = False
    final_ci: dict[str, Any] = {}
    final_sim: dict[str, Any] = {}
    final_ecad: dict[str, Any] = {}
    final_cosim: dict[str, Any] | None = None
    final_dfm: dict[str, Any] = {}

    eff_airflow = float(airflow_m_s)
    for it in range(1, max(1, int(max_iterations)) + 1):
        asm = build_assembly(project_root)
        export_assembly(asm, project_root)
        ci = verify_assembly(asm, project_root).to_dict()
        sim = run_industrial_sim_suite(asm, project_root, load_n=eff_load, power_w=eff_power, airflow_m_s=eff_airflow, payload_g=eff_payload)
        dfm = run_dfm_analysis(asm, project_root, preset=str(plan.get("fab_preset", "DEFAULT_FDM")))

        has_pcb = asm.get_part("pcb_board") is not None
        ecad = build_kicad_and_fab_pack(project_root) if has_pcb else {"autoroute": {"drc_passed": True}, "verification": {"passed": True}}
        cosim = run_pcb_mechanical_cosim(project_root, use_kicad_cli=False) if has_pcb else None

        ci_ok = bool(ci["passed"])
        sim_ok = bool(sim["passed"])
        ecad_ok = bool(ecad["verification"]["passed"] and ecad["autoroute"]["drc_passed"])
        cosim_ok = True if cosim is None else bool(cosim["passed"])
        dfm_ok = bool(dfm.get("passed", True))
        iter_ok = ci_ok and sim_ok and ecad_ok and cosim_ok

        final_ci, final_sim, final_ecad, final_cosim, final_dfm = ci, sim, ecad, cosim, dfm

        rec: dict[str, Any] = {
            "iteration": it,
            "all_gates_passed": iter_ok,
            "gates": {
                "hardware_ci": ci_ok,
                "calculix_fea": bool(sim["calculix_fea"]["passed"]),
                "thermal_3d_fvm": bool(sim["elmer_cfd"]["passed"]),
                "mujoco_dynamics": bool(sim["mujoco_dynamics"]["passed"]),
                "ecad_erc_drc": ecad_ok,
                "pcb_3d_cosim": cosim_ok,
                "dfm": dfm_ok,
            },
            "metrics": {
                "mass_g": float(asm.total_mass_g),
                "envelope_mm": [float(v) for v in asm.outer_envelope_mm],
                "fea_engine": sim["calculix_fea"]["engine"],
                "fea_safety_factor": float(sim["calculix_fea"]["min_safety_factor"]),
                "fea_max_vm_mpa": float(sim["calculix_fea"]["max_von_mises_mpa"]),
                "thermal_engine": sim["elmer_cfd"]["engine"],
                "shell_temp_c": float(sim["elmer_cfd"]["shell_temp_c"]),
                "junction_temp_c": float(sim["elmer_cfd"]["junction_temp_c"]),
                "airflow_m_s": eff_airflow,
                "mujoco_engine": sim["mujoco_dynamics"]["engine"],
            },
            "repairs_applied": [],
        }

        if iter_ok or lock_blocked or it == max_iterations:
            iterations.append(rec)
            all_passed = iter_ok
            break

        # Diagnose physics/geometry failures and apply targeted engineering repairs
        param_fixes, brep_fixes, next_airflow, reasons = _diagnose_and_compute_repairs(
            project_root, ci, cosim, sim, current_airflow_m_s=eff_airflow
        )
        if not param_fixes and not brep_fixes and next_airflow == eff_airflow:
            rec["repairs_applied"] = ["No automated repair available for remaining failure"]
            iterations.append(rec)
            break

        if param_fixes:
            params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
            pmap = params_doc.get("parameters", {})
            try:
                update_params(project_root, param_fixes, actor="agent")
            except PermissionError as exc:
                lock_blocked = True
                locked_keys = [k for k in param_fixes if isinstance(pmap.get(k), dict) and pmap[k].get("locked_by_human")]
                tradeoff_card = build_lock_tradeoff_card(locked_keys or list(param_fixes.keys()), param_fixes)
                rec["repairs_applied"] = [f"Paused on Human Lock: {exc}"]
                iterations.append(rec)
                break

        for bf in brep_fixes:
            add_brep_feature(project_root, kind=bf["kind"], part_id=bf["part_id"], params=bf.get("params"), label=bf.get("label", ""))

        eff_airflow = next_airflow
        rec["repairs_applied"] = reasons
        iterations.append(rec)

    final_asm = build_assembly(project_root)
    render_views(final_asm, project_root)
    record_history_point(project_root, label=f"Autonomous loop ({len(iterations)} iter)")

    return {
        "all_gates_passed": all_passed,
        "lock_blocked": lock_blocked,
        "tradeoff_card": tradeoff_card,
        "iterations_run": len(iterations),
        "plan": plan,
        "initial_actions": applied_initial_notes,
        "iterations": iterations,
        "final_summary": {
            "project_name": final_asm.project_name,
            "part_count": len(final_asm.parts),
            "total_mass_g": final_asm.total_mass_g,
            "outer_envelope_mm": list(final_asm.outer_envelope_mm),
            "hardware_ci_passed": final_ci.get("passed", False),
            "fea_safety_factor": final_sim.get("calculix_fea", {}).get("min_safety_factor"),
            "shell_temp_c": final_sim.get("elmer_cfd", {}).get("shell_temp_c"),
            "junction_temp_c": final_sim.get("elmer_cfd", {}).get("junction_temp_c"),
            "ecad_drc_passed": final_ecad.get("autoroute", {}).get("drc_passed", True),
            "cosim_passed": True if final_cosim is None else final_cosim.get("passed", True),
            "dfm_passed": final_dfm.get("passed", True),
        },
    }
