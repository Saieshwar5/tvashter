"""Creative Co-Founder chat orchestrator bridging Studio Chat, 3D visual pins, and frontier CLIs."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

from ..chat_store import append_chat_message, create_snapshot
from ..engine import build_assembly, export_assembly, render_views, verify_assembly
from ..pins import list_pins, resolve_pin
from ..workspace import update_params
from ..yaml_io import dump_yaml_file, load_yaml_file
from .providers import build_cli_invocation, inspect_provider


def _activate_workspace_if_empty(project_root: Path) -> bool:
    """Flip ``project.built`` from False to True on first product build."""
    manifest_path = project_root / "tvashter.yaml"
    if not manifest_path.exists():
        return False
    doc = load_yaml_file(manifest_path)
    proj = doc.get("project", {})
    if isinstance(proj, dict) and proj.get("built") is False:
        proj["built"] = True
        if proj.get("template") == "empty":
            proj["template"] = "smart-enclosure"
        doc["project"] = proj
        dump_yaml_file(manifest_path, doc)
        return True
    return False


def _parse_intent_updates(message: str, params_doc: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Extract natural-language engineering updates and special directives from a prompt."""
    text = message.lower()
    updates: dict[str, Any] = {}
    actions: list[str] = []
    params = params_doc.get("parameters", {})

    # Battery upgrades
    if "18650" in text:
        updates["battery_type"] = "cell_18650"
    elif "18350" in text:
        updates["battery_type"] = "cell_18350"
    elif "lipo" in text or "flat battery" in text or "603450" in text:
        updates["battery_type"] = "lipo_603450"

    # Shell material switches
    if "aluminum" in text or "aluminium" in text or "alu6061" in text or "cnc" in text:
        updates["shell_material"] = "ALU6061"
    elif "abs" in text:
        updates["shell_material"] = "ABS"
    elif "pla" in text:
        updates["shell_material"] = "PLA"
    elif "petg" in text:
        updates["shell_material"] = "PETG"

    # Explicit dimensions (e.g. "85mm long", "height 28mm", "wall 3.0mm", "depth 60 mm")
    dim_patterns = [
        ("case_length_mm", r"(?:length|long|wide|width)\s*(?:to|of|=|:)?\s*(\d+(?:\.\d+)?)\s*mm|(\d+(?:\.\d+)?)\s*mm\s*(?:long|wide|length|width)"),
        ("case_depth_mm", r"(?:depth|deep)\s*(?:to|of|=|:)?\s*(\d+(?:\.\d+)?)\s*mm|(\d+(?:\.\d+)?)\s*mm\s*(?:deep|depth)"),
        ("case_height_mm", r"(?:height|tall)\s*(?:to|of|=|:)?\s*(\d+(?:\.\d+)?)\s*mm|(\d+(?:\.\d+)?)\s*mm\s*(?:tall|high|height)"),
        ("wall_thickness_mm", r"(?:wall(?:s|\s+thickness)?)\s*(?:to|of|=|:)?\s*(\d+(?:\.\d+)?)\s*mm|(\d+(?:\.\d+)?)\s*mm\s*wall"),
        ("pcb_standoff_mm", r"(?:standoff(?:s)?)\s*(?:to|of|=|:)?\s*(\d+(?:\.\d+)?)\s*mm"),
    ]
    for key, pattern in dim_patterns:
        if key not in params:
            continue
        m = re.search(pattern, text)
        if m:
            raw = m.group(1) or (m.group(2) if m.lastindex and m.lastindex >= 2 else None)
            if raw is not None:
                val = float(raw)
                spec = params[key]
                if isinstance(spec, dict):
                    lo = float(spec.get("min", val))
                    hi = float(spec.get("max", val))
                    val = max(lo, min(hi, val))
                updates[key] = round(val, 2)

    # Relative modifiers
    if "thicker wall" in text or "stronger wall" in text or "stronger" in text:
        cur = float(params.get("wall_thickness_mm", {}).get("value", 2.2))
        updates.setdefault("wall_thickness_mm", min(4.0, round(cur + 0.6, 1)))
    if "taller" in text or "more headroom" in text:
        cur = float(params.get("case_height_mm", {}).get("value", 24.0))
        updates.setdefault("case_height_mm", min(36.0, round(cur + 4.0, 1)))
    if "slimmer" in text or "thinner" in text:
        cur = float(params.get("case_height_mm", {}).get("value", 24.0))
        updates.setdefault("case_height_mm", max(14.0, round(cur - 2.0, 1)))

    # Directives
    if any(k in text for k in ("fix", "resolve", "auto-fix", "clearance", "collision", "fit")):
        actions.append("autofix")
    if any(k in text for k in ("pin", "sketch", "marker", "highlight", "ghost")):
        actions.append("resolve_pins")

    return updates, actions


def _attempt_autofix(project_root: Path) -> tuple[dict[str, Any], list[str]]:
    """Compute minimal parametric adjustments needed to resolve collisions & clearances."""
    assembly = build_assembly(project_root)
    report = verify_assembly(assembly, project_root)
    if report.passed:
        return {}, []

    params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
    params = params_doc.get("parameters", {})
    fixes: dict[str, Any] = {}
    notes: list[str] = []

    wall = float(params.get("wall_thickness_mm", {}).get("value", 2.2))
    bat = assembly.get_part("battery_cell")
    pcb = assembly.get_part("pcb_board")

    for check in report.checks:
        if check.status != "FAIL":
            continue
        if check.name == "inner_clearance":
            issues = check.details.get("issues", [])
            worst_gap = min((float(i.get("lid_clearance_mm", 0.0)) for i in issues), default=0.0)
            req = float(issues[0].get("required_mm", 1.0)) if issues else 1.0
            delta = max(1.0, (req - worst_gap) + 0.6)
            cur_h = float(params.get("case_height_mm", {}).get("value", 24.0))
            max_h = float(params.get("case_height_mm", {}).get("max", 36.0))
            new_h = min(max_h, round(cur_h + delta, 1))
            if new_h > cur_h:
                fixes["case_height_mm"] = max(fixes.get("case_height_mm", cur_h), new_h)
                notes.append(f"Raised case height to {fixes['case_height_mm']:.1f} mm for lid clearance.")
        elif check.name == "zero_collisions":
            for col in check.details.get("collisions", []):
                pair = {col.get("part_a"), col.get("part_b")}
                if "battery_cell" in pair and ("wall_front" in pair or "wall_back" in pair) and bat is not None:
                    cur_d = float(params.get("case_depth_mm", {}).get("value", 52.0))
                    max_d = float(params.get("case_depth_mm", {}).get("max", 75.0))
                    req_d = bat.size[1] + 2.0 * wall + 3.0
                    new_d = min(max_d, round(max(cur_d + 2.0, req_d), 1))
                    fixes["case_depth_mm"] = max(fixes.get("case_depth_mm", cur_d), new_d)
                    notes.append(f"Expanded case depth to {fixes['case_depth_mm']:.1f} mm so the battery fits cleanly.")
                if "battery_cell" in pair and "enclosure_lid" in pair and bat is not None:
                    cur_h = float(params.get("case_height_mm", {}).get("value", 24.0))
                    max_h = float(params.get("case_height_mm", {}).get("max", 36.0))
                    req_h = bat.bounds[1][2] + wall + 1.5
                    new_h = min(max_h, round(max(cur_h + 2.0, req_h), 1))
                    fixes["case_height_mm"] = max(fixes.get("case_height_mm", cur_h), new_h)
                    notes.append(f"Raised case height to {fixes['case_height_mm']:.1f} mm to clear the battery cell.")
                if "battery_cell" in pair and ("pcb_board" in pair or "pcb_mcu" in pair or "pcb_capacitor" in pair) and bat is not None and pcb is not None:
                    cur_l = float(params.get("case_length_mm", {}).get("value", 78.0))
                    max_l = float(params.get("case_length_mm", {}).get("max", 95.0))
                    req_l = pcb.size[0] + bat.size[0] + 2.0 * wall + 7.0
                    new_l = min(max_l, round(max(cur_l + 4.0, req_l), 1))
                    fixes["case_length_mm"] = max(fixes.get("case_length_mm", cur_l), new_l)
                    notes.append(f"Expanded case length to {fixes['case_length_mm']:.1f} mm for PCB-to-battery separation.")
        elif check.name == "wall_strength":
            req_w = float(check.details.get("min_wall_thickness_mm", 1.4))
            fixes["wall_thickness_mm"] = round(max(req_w + 0.4, 1.8), 1)
            notes.append(f"Thickened walls to {fixes['wall_thickness_mm']:.1f} mm for printable strength.")
        elif check.name == "usbc_alignment":
            fixes["usbc_cutout_z_offset_mm"] = 0.0
            notes.append("Re-centered USB-C cutout offset to 0.0 mm.")

    return fixes, notes


def handle_chat_turn(
    project_root: Path,
    message: str,
    provider_id: str = "claude",
    effort: str = "balanced",
    attachments: list[dict[str, Any]] | None = None,
    use_live_cli: bool = False,
) -> dict[str, Any]:
    """Execute one Creative Co-Founder conversation turn and persist chat + visual snapshot."""
    from ..chat_store import load_chat
    from .concepts import build_lock_tradeoff_card
    from .providers import build_handoff_brief
    from .runner import stream_provider_turn

    attachments = attachments or []
    prior_msgs = load_chat(project_root)
    prev_provider = next(
        (m.get("provider") for m in reversed(prior_msgs) if m.get("role") == "assistant" and m.get("provider") in ("claude", "codex", "agy")),
        None,
    )

    user_msg = append_chat_message(
        project_root,
        role="user",
        text=message,
        provider=provider_id,
        effort=effort,
        attachments=attachments,
    )

    steps: list[dict[str, str]] = []
    notes: list[str] = []
    lock_warning = ""
    tradeoff_card: dict[str, Any] | None = None
    handoff_brief: dict[str, Any] | None = None

    # Automatic Mid-Chat Handoff Brief when switching frontier CLIs
    if prev_provider and prev_provider != provider_id:
        handoff_brief = build_handoff_brief(
            project_root,
            from_provider=prev_provider,
            to_provider=provider_id,
            recent_messages=prior_msgs,
        )
        steps.append({"title": f"Injected Automatic Handoff Brief ({prev_provider} → {provider_id})", "status": "done"})

    # Step 1: Activate empty workspace if this is the first product prompt
    was_empty = _activate_workspace_if_empty(project_root)
    if was_empty:
        steps.append({"title": "Initialized 3D workspace from concept brief", "status": "done"})
        notes.append("Generated the initial parametric enclosure, PCB, USB-C port, and battery layout.")

    before_assembly = build_assembly(project_root)
    before_mass = before_assembly.total_mass_g

    # Step 2: Optionally invoke live installed frontier CLI with streaming parser
    live_cli_note = ""
    if use_live_cli:
        tokens: list[str] = []
        for ev in stream_provider_turn(
            project_root,
            provider_id,
            message,
            effort=effort,
            prev_provider=prev_provider,
            recent_messages=prior_msgs,
        ):
            if ev["type"] == "tool":
                steps.append({"title": f"CLI tool: {ev.get('tool')} ({ev.get('detail', '')[:50]})", "status": "done"})
            elif ev["type"] == "token" and ev.get("text"):
                tokens.append(ev["text"])
        if tokens:
            live_cli_note = "\n".join(tokens).strip()[:2000]
            steps.append({"title": f"Streamed live response from {provider_id.upper()} ({effort})", "status": "done"})

    # Step 3: Apply structured parametric updates while respecting Human Locks
    params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
    params_map = params_doc.get("parameters", {})
    updates, actions = _parse_intent_updates(message, params_doc)

    open_pins = list_pins(project_root, include_resolved=False)
    attached_pin_ids = {a.get("pin_id") for a in attachments if isinstance(a, dict) and a.get("pin_id")}
    if attached_pin_ids:
        steps.append({"title": f"Reviewed {len(attached_pin_ids)} attached visual pin(s)/sketch(es)", "status": "done"})

    if updates:
        try:
            res = update_params(project_root, updates, actor="agent")
            applied_str = ", ".join(f"{k}={v}" for k, v in res["applied"].items())
            steps.append({"title": f"Updated parameters ({applied_str})", "status": "done"})
            notes.append(f"Applied parametric changes: {applied_str}.")
        except PermissionError as exc:
            lock_warning = str(exc)
            locked_keys = [k for k in updates if isinstance(params_map.get(k), dict) and params_map[k].get("locked_by_human")]
            tradeoff_card = build_lock_tradeoff_card(locked_keys or list(updates.keys()), updates)
            steps.append({"title": "Respected Human Lock guardrail (Trade-Off Card ready)", "status": "warn"})
            notes.append(f"Stopped before modifying locked dimension: {lock_warning}")
        except (KeyError, ValueError) as exc:
            steps.append({"title": "Validated parameter bounds", "status": "warn"})
            notes.append(f"Could not apply one requested value: {exc}")

    # Step 4: Rebuild & run Hardware CI
    assembly = build_assembly(project_root)
    report = verify_assembly(assembly, project_root)
    steps.append(
        {
            "title": f"Ran Hardware CI ({report.to_dict()['pass_count']}/{len(report.checks)} checks passed)",
            "status": "done" if report.passed else "warn",
        }
    )

    # Step 5: Auto-fix collisions/clearances if requested
    if (not report.passed) and ("autofix" in actions or (was_empty and not lock_warning)):
        fixes, fix_notes = _attempt_autofix(project_root)
        if fixes:
            try:
                update_params(project_root, fixes, actor="agent")
                assembly = build_assembly(project_root)
                report = verify_assembly(assembly, project_root)
                notes.extend(fix_notes)
                steps.append({"title": "Auto-resolved fit & clearance checks", "status": "done" if report.passed else "warn"})
            except PermissionError as exc:
                lock_warning = str(exc)
                locked_keys = [k for k in fixes if isinstance(params_map.get(k), dict) and params_map[k].get("locked_by_human")]
                tradeoff_card = build_lock_tradeoff_card(locked_keys or list(fixes.keys()), fixes)
                notes.append(f"Auto-fix blocked by Human Lock: {lock_warning}")
                steps.append({"title": "Auto-fix paused for Human Lock", "status": "warn"})

    # Resolve explicitly targeted pins if requested
    if "resolve_pins" in actions or attached_pin_ids:
        target_pins = [p for p in open_pins if (not attached_pin_ids or p["id"] in attached_pin_ids)]
        for p in target_pins:
            resolve_pin(project_root, p["id"], resolution_note=f"Addressed in Studio chat ({provider_id}).")
        if target_pins:
            steps.append({"title": f"Resolved {len(target_pins)} visual guidance pin(s)", "status": "done"})

    # Export artifacts + renders + visual snapshot checkpoint
    export_assembly(assembly, project_root)
    render_views(assembly, project_root, report=report)
    snap_label = message.strip()[:60] or "Studio update"
    snapshot = create_snapshot(project_root, label=snap_label, provider=provider_id)
    steps.append({"title": f"Saved restorable snapshot ({snapshot['id']})", "status": "done"})

    lx, ly, lz = assembly.outer_envelope_mm
    after_mass = assembly.total_mass_g
    rep_dict = report.to_dict()

    if live_cli_note:
        reply_body = live_cli_note
    else:
        summary_lines: list[str] = []
        if notes:
            summary_lines.extend(notes)
        else:
            summary_lines.append(
                f"Inspected **{assembly.project_name}** ({lx} × {ly} × {lz} mm, {after_mass:.1f} g)."
            )

        if report.passed:
            summary_lines.append(
                f"All **{rep_dict['pass_count']}/{len(report.checks)} Hardware CI checks pass** "
                f"(mass {before_mass:.1f} g → {after_mass:.1f} g, est. print {report.estimated_print_minutes} min)."
            )
        else:
            fails = [c.summary for c in report.checks if c.status == "FAIL"]
            summary_lines.append(
                f"⚠️ **{rep_dict['fail_count']} check(s) need attention:** " + " | ".join(fails)
            )
        reply_body = "\n\n".join(summary_lines)

    suggestions: list[str] = []
    if not report.passed:
        suggestions.append("Auto-fix collisions and clearances")
    else:
        suggestions.extend(
            [
                "Upgrade battery to 18650 and auto-fit case",
                "Switch enclosure to Aluminum 6061 (CNC)",
                "Run a Second Opinion audit",
            ]
        )

    meta_payload: dict[str, Any] = {
        "suggestions": suggestions,
        "passed": report.passed,
        "mass_g": after_mass,
        "envelope_mm": [lx, ly, lz],
        "lock_warning": lock_warning,
    }
    if tradeoff_card is not None:
        meta_payload["tradeoff_card"] = tradeoff_card
    if handoff_brief is not None:
        meta_payload["handoff_brief"] = {
            "from": handoff_brief["from_provider"],
            "to": handoff_brief["to_provider"],
            "locked_parameters": handoff_brief["locked_parameters"],
        }

    assistant_msg = append_chat_message(
        project_root,
        role="assistant",
        text=reply_body,
        provider=provider_id,
        effort=effort,
        steps=steps,
        snapshot_id=snapshot["id"],
        metadata=meta_payload,
    )

    return {
        "user_message": user_msg,
        "assistant_message": assistant_msg,
        "snapshot": snapshot,
        "steps": steps,
        "suggestions": suggestions,
        "handoff_brief": handoff_brief,
        "tradeoff_card": tradeoff_card,
    }


def stream_chat_turn(
    project_root: Path,
    message: str,
    provider_id: str = "claude",
    effort: str = "balanced",
    attachments: list[dict[str, Any]] | None = None,
    use_live_cli: bool = False,
):
    """Yield live structured SSE events while executing a Creative Co-Founder chat turn."""
    yield {"type": "status", "message": f"Starting {provider_id.upper()} ({effort})..."}
    turn = handle_chat_turn(
        project_root,
        message=message,
        provider_id=provider_id,
        effort=effort,
        attachments=attachments,
        use_live_cli=use_live_cli,
    )
    if turn.get("handoff_brief"):
        yield {"type": "handoff", "brief": turn["handoff_brief"]}
    for st in turn["steps"]:
        yield {"type": "step", "step": st}
    yield {"type": "done", "turn": turn}
