"""Command-line interface for Tvashter."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .agents.providers import list_providers, run_second_opinion_audit
from .agents.sync import sync_agent_configs
from .agents.worktree import create_variant_worktree, list_variant_worktrees, remove_variant_worktree
from .chat_store import compare_snapshots, create_snapshot, list_snapshots, restore_snapshot
from .doctor import run_doctor
from .engine import build_assembly, export_assembly, measure_parts, render_views, verify_assembly
from .mcp_server import serve_stdio
from .pins import create_pin, list_pins, resolve_pin
from .registry import get_design_rules, save_design_rules
from .workspace import find_project_root, init_project


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tvashter",
        description="Tvashter — Local-first Linux studio where humans and AI CLIs build real physical products.",
    )
    parser.add_argument("--version", action="version", version=f"tvashter {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="Create a new Tvashter physical product workspace")
    p_init.add_argument("directory", help="Target directory for the new product workspace")
    p_init.add_argument("--name", default=None, help="Human-friendly product name")
    p_init.add_argument("--empty", action="store_true", help="Start with a calm empty 3D workspace")
    p_init.add_argument("--json", action="store_true", dest="as_json")

    # doctor
    p_doc = sub.add_parser("doctor", help="Check Arch/Linux engineering tools and Claude/Codex/Antigravity CLI status")
    p_doc.add_argument("--root", default=None)
    p_doc.add_argument("--json", action="store_true", dest="as_json")

    # providers
    p_prov = sub.add_parser("providers", help="Inspect Claude, Codex & Antigravity CLI install and login status")
    p_prov.add_argument("--root", default=None)
    p_prov.add_argument("--json", action="store_true", dest="as_json")

    # build
    p_build = sub.add_parser("build", help="Build 3D assembly (.glb, .stl, assembly.meta.json)")
    p_build.add_argument("--root", default=None, help="Project root directory")
    p_build.add_argument("--json", action="store_true", dest="as_json")

    # verify
    p_verify = sub.add_parser("verify", help="Run deterministic Hardware CI checks")
    p_verify.add_argument("--root", default=None, help="Project root directory")
    p_verify.add_argument("--json", action="store_true", dest="as_json")

    # audit (Second Opinion)
    p_audit = sub.add_parser("audit", help="Run independent Second Opinion pre-manufacturing audit")
    p_audit.add_argument("--reviewer", default="agy", choices=["claude", "codex", "agy"])
    p_audit.add_argument("--root", default=None)
    p_audit.add_argument("--json", action="store_true", dest="as_json")

    # render
    p_render = sub.add_parser("render", help="Render multi-angle and cutaway PNG inspection previews")
    p_render.add_argument("--root", default=None, help="Project root directory")
    p_render.add_argument("--views", nargs="*", default=None, choices=["iso", "cutaway", "front", "top"])
    p_render.add_argument("--json", action="store_true", dest="as_json")

    # measure
    p_meas = sub.add_parser("measure", help="Measure exact clearance or collision between two parts")
    p_meas.add_argument("part_a")
    p_meas.add_argument("part_b")
    p_meas.add_argument("--root", default=None)
    p_meas.add_argument("--json", action="store_true", dest="as_json")

    # sync-agents
    p_sync = sub.add_parser("sync-agents", help="Sync rules, MCP config & skills for Claude, Codex & Antigravity CLIs")
    p_sync.add_argument("--root", default=None)
    p_sync.add_argument("--json", action="store_true", dest="as_json")

    # rules
    p_rules = sub.add_parser("rules", help="View or add Global / Project plain-English Design Rules")
    rules_sub = p_rules.add_subparsers(dest="rules_cmd", required=True)
    p_r_ls = rules_sub.add_parser("list", help="List Global and Project design rules")
    p_r_ls.add_argument("--root", default=None)
    p_r_add = rules_sub.add_parser("add", help="Add a plain-English design rule")
    p_r_add.add_argument("rule")
    p_r_add.add_argument("--scope", default="project", choices=["global", "project"])
    p_r_add.add_argument("--root", default=None)

    # snapshot
    p_snap = sub.add_parser("snapshot", help="Create, list, compare, or restore visual design checkpoints")
    snap_sub = p_snap.add_subparsers(dest="snap_cmd", required=True)
    p_s_mk = snap_sub.add_parser("create", help="Save a restorable visual checkpoint")
    p_s_mk.add_argument("--label", default="Manual checkpoint")
    p_s_mk.add_argument("--root", default=None)
    p_s_ls = snap_sub.add_parser("list", help="List saved checkpoints")
    p_s_ls.add_argument("--root", default=None)
    p_s_res = snap_sub.add_parser("restore", help="Restore a saved checkpoint")
    p_s_res.add_argument("snap_id")
    p_s_res.add_argument("--root", default=None)
    p_s_cmp = snap_sub.add_parser("compare", help="Compare a snapshot against current live design")
    p_s_cmp.add_argument("snap_id")
    p_s_cmp.add_argument("--other", default=None)
    p_s_cmp.add_argument("--root", default=None)

    # pin
    p_pin = sub.add_parser("pin", help="Manage human spatial 3D review pins")
    pin_sub = p_pin.add_subparsers(dest="pin_cmd", required=True)
    p_pin_add = pin_sub.add_parser("add", help="Add a 3D review pin")
    p_pin_add.add_argument("part_id")
    p_pin_add.add_argument("note")
    p_pin_add.add_argument("--root", default=None)
    p_pin_ls = pin_sub.add_parser("list", help="List open pins")
    p_pin_ls.add_argument("--all", action="store_true", dest="include_resolved")
    p_pin_ls.add_argument("--root", default=None)
    p_pin_res = pin_sub.add_parser("resolve", help="Resolve a pin")
    p_pin_res.add_argument("pin_id")
    p_pin_res.add_argument("--note", default="")
    p_pin_res.add_argument("--root", default=None)

    # variant (git worktrees)
    p_var = sub.add_parser("variant", help="Manage isolated Git worktrees for parallel multi-agent variants")
    var_sub = p_var.add_subparsers(dest="var_cmd", required=True)
    p_var_add = var_sub.add_parser("create", help="Create a new isolated variant worktree")
    p_var_add.add_argument("name")
    p_var_add.add_argument("--agent", default="any", choices=["claude", "codex", "antigravity", "any"])
    p_var_add.add_argument("--root", default=None)
    p_var_ls = var_sub.add_parser("list", help="List active variant worktrees")
    p_var_ls.add_argument("--root", default=None)
    p_var_rm = var_sub.add_parser("remove", help="Remove a variant worktree")
    p_var_rm.add_argument("name")
    p_var_rm.add_argument("--root", default=None)

    # mcp
    p_mcp = sub.add_parser("mcp", help="Run the unified JSON-RPC 2.0 MCP stdio server")
    p_mcp.add_argument("--root", default=None, help="Project root directory")

    # simulate
    p_sim = sub.add_parser("simulate", help="Run structural FEA, thermal, and kinematics/stability simulations")
    p_sim.add_argument("--root", default=None)
    p_sim.add_argument("--load-n", type=float, default=25.0)
    p_sim.add_argument("--ambient-c", type=float, default=25.0)
    p_sim.add_argument("--json", action="store_true", dest="as_json")

    # bom
    p_bom = sub.add_parser("bom", help="Generate multi-tier costed BOM (Qty 1/10/100/1000) & InvenTree JSON")
    p_bom.add_argument("--root", default=None)
    p_bom.add_argument("--preset", default="JLCPCB_MJF")
    p_bom.add_argument("--json", action="store_true", dest="as_json")

    # calibrate
    p_cal = sub.add_parser("calibrate", help="Calibrate physical printer hole shrinkage from digital caliper readings")
    p_cal.add_argument("--target-hole", type=float, required=True)
    p_cal.add_argument("--measured-hole", type=float, required=True)
    p_cal.add_argument("--target-outer", type=float, default=20.0)
    p_cal.add_argument("--measured-outer", type=float, default=20.0)
    p_cal.add_argument("--root", default=None)
    p_cal.add_argument("--json", action="store_true", dest="as_json")

    # dev
    p_dev = sub.add_parser("dev", help="Launch the local Tvashter Studio Workbench UI")
    p_dev.add_argument("--root", default=None, help="Project root directory")
    p_dev.add_argument("--host", default="127.0.0.1")
    p_dev.add_argument("--port", type=int, default=7421)

    args = parser.parse_args(argv)

    if args.command == "init":
        res = init_project(Path(args.directory), name=args.name, empty_workspace=args.empty)
        if args.as_json:
            print(json.dumps(res, indent=2))
        else:
            print(f"Initialized Tvashter workspace: {res['root']}")
            print("Synced CLI configs for: Claude CLI, Codex CLI, Antigravity CLI")
            print(f"Next steps:\n  cd {res['root']}\n  tvashter build && tvashter verify && tvashter dev")
        return 0

    if args.command == "doctor":
        maybe_root = Path(args.root).resolve() if args.root else None
        report = run_doctor(project_root=maybe_root)
        if args.as_json:
            print(json.dumps(report, indent=2))
        else:
            print(f"Tvashter Doctor — Python {report['python']} on {report['os']}")
            print("\nAI CLI Providers:")
            for pr in report["providers"]:
                print(f"  [{pr['status']:13s}] {pr['display_name']:20s} ({pr['auth_detail']})")
            print("\nLinux Engineering Workers:")
            for t in report["linux_tools"]:
                mark = "OK  " if t["installed"] else "MISS"
                hint = "" if t["installed"] else f" -> {t['arch_hint']}"
                print(f"  [{mark}] {t['id']:14s} ({t['category']}){hint}")
        return 0

    if args.command == "providers":
        maybe_root = Path(args.root).resolve() if args.root else None
        provs = list_providers(project_root=maybe_root)
        if args.as_json:
            print(json.dumps(provs, indent=2))
        else:
            for pr in provs:
                print(f"{pr['display_name']:20s} | {pr['status']:13s} | {pr['auth_detail']}")
        return 0

    if args.command == "mcp":
        root_arg = Path(args.root) if args.root else None
        serve_stdio(project_root=root_arg)
        return 0

    root = find_project_root(Path(args.root) if getattr(args, "root", None) else None)

    if args.command == "build":
        assembly = build_assembly(root)
        exports = export_assembly(assembly, root)
        payload = {"project_name": assembly.project_name, "backend": assembly.backend, "exports": exports, "meta": assembly.to_meta_dict()}
        if args.as_json:
            print(json.dumps(payload, indent=2))
        else:
            lx, ly, lz = assembly.outer_envelope_mm
            print(f"Built {assembly.project_name} ({len(assembly.parts)} parts, {assembly.total_mass_g} g, {lx}x{ly}x{lz} mm)")
            for k, v in exports.items():
                print(f"  {k}: {v}")
        return 0

    if args.command == "verify":
        assembly = build_assembly(root)
        report = verify_assembly(assembly, root)
        if args.as_json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            for c in report.checks:
                print(f"[{c.status:4s}] {c.name:18s} - {c.summary}")
            print(f"\nOverall: {'PASS' if report.passed else 'FAIL'} | Est. Print: {report.estimated_print_minutes} min | Mass: {report.total_mass_g} g")
        return 0 if report.passed else 1

    if args.command == "audit":
        audit = run_second_opinion_audit(root, reviewer_provider=args.reviewer)
        if args.as_json:
            print(json.dumps(audit, indent=2))
        else:
            print(f"Second Opinion Audit ({args.reviewer}) — {audit['project_name']}")
            for f in audit["findings"]:
                print(f"  [{f['severity'].upper():8s}] {f['area']}: {f['message']}")
        return 0 if audit["passed_hard_checks"] else 1

    if args.command == "render":
        assembly = build_assembly(root)
        report = verify_assembly(assembly, root)
        outputs = render_views(assembly, root, report=report, views=args.views)
        if args.as_json:
            print(json.dumps({"renders": outputs}, indent=2))
        else:
            print("Rendered preview PNGs:")
            for k, v in outputs.items():
                print(f"  {k}: {v}")
        return 0

    if args.command == "measure":
        assembly = build_assembly(root)
        result = measure_parts(assembly, args.part_a, args.part_b)
        if args.as_json:
            print(json.dumps(result, indent=2))
        else:
            if result["colliding"]:
                print(f"COLLISION: {args.part_a} <-> {args.part_b} | overlap {result['overlap_volume_mm3']} mm^3 at {result['clash_center_mm']}")
            else:
                print(f"CLEAR: {args.part_a} <-> {args.part_b} | minimum distance {result['min_distance_mm']} mm")
        return 0

    if args.command == "sync-agents":
        synced = sync_agent_configs(root)
        if args.as_json:
            print(json.dumps(synced, indent=2))
        else:
            for agent_name, files in synced.items():
                print(f"{agent_name}: {', '.join(files)}")
        return 0

    if args.command == "rules":
        if args.rules_cmd == "list":
            print(json.dumps(get_design_rules(root), indent=2))
        elif args.rules_cmd == "add":
            cur = get_design_rules(root)
            if args.scope == "global":
                updated = save_design_rules(global_rules=[*cur["global"], args.rule], project_root=root)
            else:
                updated = save_design_rules(project_rules=[*cur["project"], args.rule], project_root=root)
            sync_agent_configs(root)
            print(json.dumps(updated, indent=2))
        return 0

    if args.command == "snapshot":
        if args.snap_cmd == "create":
            print(json.dumps(create_snapshot(root, label=args.label), indent=2))
        elif args.snap_cmd == "list":
            print(json.dumps(list_snapshots(root), indent=2))
        elif args.snap_cmd == "restore":
            print(json.dumps(restore_snapshot(root, args.snap_id), indent=2))
        elif args.snap_cmd == "compare":
            print(json.dumps(compare_snapshots(root, args.snap_id, args.other), indent=2))
        return 0

    if args.command == "pin":
        if args.pin_cmd == "add":
            assembly = build_assembly(root)
            part = assembly.get_part(args.part_id)
            pin = create_pin(
                root,
                part_id=args.part_id,
                note=args.note,
                point_mm=list(part.center) if part else [0.0, 0.0, 0.0],
                semantic_tag=part.semantic_tag if part else args.part_id,
                source_file=part.source_file if part else "mech/assembly.py",
            )
            print(json.dumps(pin, indent=2))
        elif args.pin_cmd == "list":
            print(json.dumps(list_pins(root, include_resolved=args.include_resolved), indent=2))
        elif args.pin_cmd == "resolve":
            print(json.dumps(resolve_pin(root, args.pin_id, args.note), indent=2))
        return 0

    if args.command == "variant":
        if args.var_cmd == "create":
            print(json.dumps(create_variant_worktree(root, args.name, agent=args.agent), indent=2))
        elif args.var_cmd == "list":
            print(json.dumps(list_variant_worktrees(root), indent=2))
        elif args.var_cmd == "remove":
            print(json.dumps(remove_variant_worktree(root, args.name), indent=2))
        return 0

    if args.command == "simulate":
        from .sim import run_kinematics_sim, run_structural_sim, run_thermal_sim

        assembly = build_assembly(root)
        structural = run_structural_sim(assembly, root, load_n=args.load_n)
        thermal = run_thermal_sim(assembly, root, ambient_c=args.ambient_c)
        kinematics = run_kinematics_sim(assembly)
        payload = {
            "passed": structural["passed"] and thermal["passed"] and kinematics["passed"],
            "structural": structural,
            "thermal": thermal,
            "kinematics": kinematics,
        }
        if args.as_json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"[{'PASS' if structural['passed'] else 'FAIL'}] Structural: {structural['summary']}")
            print(f"[{'PASS' if thermal['passed'] else 'FAIL'}] Thermal:    {thermal['summary']}")
            print(f"[{'PASS' if kinematics['passed'] else 'FAIL'}] Kinematics: {kinematics['summary']}")
        return 0 if payload["passed"] else 1

    if args.command == "bom":
        from .bom import generate_bom

        assembly = build_assembly(root)
        bom = generate_bom(assembly, root, fab_preset=args.preset)
        if args.as_json:
            print(json.dumps(bom, indent=2))
        else:
            t = bom["tiers"]
            print(f"Costed BOM ({bom['item_count']} items, {bom['total_mass_g']} g):")
            print(f"  Qty 1: ${t['qty_1_unit_usd']} | Qty 10: ${t['qty_10_unit_usd']} | Qty 100: ${t['qty_100_unit_usd']} | Qty 1000: ${t['qty_1000_unit_usd']}")
        return 0

    if args.command == "calibrate":
        from .bom import calibrate_workshop

        res = calibrate_workshop(
            root,
            target_hole_mm=args.target_hole,
            measured_hole_mm=args.measured_hole,
            target_outer_mm=args.target_outer,
            measured_outer_mm=args.measured_outer,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "dev":
        import uvicorn

        from .server import create_app

        app = create_app(root)
        print(f"Tvashter Studio Workbench running at http://{args.host}:{args.port}")
        print("Connected CLI configs: Claude (.mcp.json) | Codex (.codex/config.toml) | Antigravity (.agents/mcp_config.json)")
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
