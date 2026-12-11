"""Unified local MCP (Model Context Protocol) JSON-RPC 2.0 stdio server for Tvashter.

Shared across Claude Code CLI (`claude`), OpenAI Codex CLI (`codex`), and
Antigravity CLI (`agy`) so every agent uses the exact same physical build,
verification, measurement, rendering, and human-pin tools.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .engine import build_assembly, export_assembly, measure_parts, render_views, verify_assembly
from .pins import list_pins, resolve_pin
from .workspace import find_project_root, update_params
from .yaml_io import load_yaml_file

MCP_PROTOCOL_VERSION = "2024-11-05"

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "tvashter_status",
        "description": "Inspect Tvashter product workspace status: active parameters (with human lock flags), outer envelope, mass, Hardware CI summary, and open 3D human pins.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_build",
        "description": "Compile the parametric 3D assembly and export .glb, printable .stl, and semantic assembly.meta.json.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_verify",
        "description": "Run deterministic Hardware CI physical checks (collisions, lid clearance, wall strength, envelope budget, mass budget, USB-C alignment).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_render",
        "description": "Render multi-angle and cutaway PNG previews into .tvashter/renders/ so agents can visually inspect geometry.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "views": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["iso", "cutaway", "front", "top"]},
                    "description": "Optional list of views to render (defaults to all 4).",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_measure",
        "description": "Measure exact millimeter clearance or collision overlap volume between two named parts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "part_a": {"type": "string", "description": "First part_id (e.g. battery_cell)"},
                "part_b": {"type": "string", "description": "Second part_id (e.g. enclosure_lid)"},
            },
            "required": ["part_a", "part_b"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_get_pins",
        "description": "Read human spatial 3D review pins dropped in the Studio UI.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_resolved": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_update_params",
        "description": "Update unlocked parameters in specs/params.yaml, then automatically rebuild and re-verify Hardware CI. Fails if any requested parameter is locked by the human.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "updates": {
                    "type": "object",
                    "description": "Map of parameter names to new values (e.g. {\"case_height_mm\": 28.0}).",
                }
            },
            "required": ["updates"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_resolve_pin",
        "description": "Mark a human 3D spatial pin as resolved after fixing and verifying the design.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pin_id": {"type": "string", "description": "Pin identifier (e.g. pin_001)"},
                "resolution_note": {"type": "string", "description": "Summary of what changed and verified measurements."},
            },
            "required": ["pin_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_library_search",
        "description": "Search Tvashter's Verified Real-World Parts Library (screws, brass inserts, batteries, USB-C, OLED, ESP32-S3, sensors, servos, bearings, NEMA17, drone motors) for exact millimeter specs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": "", "description": "Keyword search (e.g. '18650', 'servo', 'm3 insert')"},
                "category": {"type": "string", "description": "Optional filter (fastener, power, port, electronics, actuator, bearing)"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_dfm_check",
        "description": "Run Manufacturing & Slicer DFM verification (overhangs, bed fit, wall limits, screwdriver access, CNC fillets, fab cost) for DEFAULT_FDM, JLCPCB_SLA, JLCPCB_MJF, PCBWAY_FDM, or XOMETRY_CNC_3AXIS.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {"type": "string", "default": "DEFAULT_FDM"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_export_step",
        "description": "Export the full compiled 3D assembly in ISO 10303-21 AP214 .step format for FreeCAD, Fusion, SolidWorks, or CNC manufacturing.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_ecad_verify",
        "description": "Run deterministic electrical ERC/DRC safety verification (5V->3.3V overvoltage checks, USB-C 5.1k CC resistors, decoupling capacitors, IPC-2221 trace ampacity, mechanical PCB fit).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_ecad_build",
        "description": "Generate synchronized KiCad 8/9 .kicad_sch and .kicad_pcb files plus JLCPCB/PCBWay BOM CSV, CPL CSV, and RS-274X Gerber/Excellon factory pack.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_datasheet_search",
        "description": "Full-text SQLite FTS5 search over verified component datasheets and local files in elec/datasheets/ for exact pinouts, voltage limits, and I2C addresses.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": "", "description": "Search keywords (e.g. 'ESP32-S3 GPIO', 'SCD41 I2C', 'TP4056 PROG')"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_power_budget",
        "description": "Calculate battery runtime (hours/days), USB-C charge duration, and thermal power dissipation (Watts) for the current battery and circuit blocks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "active_duty_cycle": {"type": "number", "default": 0.25},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_generate_firmware",
        "description": "Generate synchronized MCU starter firmware (fw/include/pin_map.h, fw/src/main.cpp, fw/platformio.ini) matching exact PCB GPIO pins.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_simulate",
        "description": "Run full physics simulations: Structural stress/deflection/drop FEA (+ blue-to-red stress_heatmap.png), Thermal enclosure resistance network (+ thermal_heatmap.png), and 3D Center-of-Mass / tipping stability / swept kinematics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "load_n": {"type": "number", "default": 25.0},
                "drop_height_m": {"type": "number", "default": 1.2},
                "ambient_c": {"type": "number", "default": 25.0},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_bom",
        "description": "Generate itemized multi-tier costed BOM (Qty 1 / 10 / 100 / 1000) and export bom_costed.csv + InvenTree-compatible bom_inventree.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fab_preset": {"type": "string", "default": "JLCPCB_MJF"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_calibrate",
        "description": "Update lab/workshop_profiles.yaml hole shrinkage and XY scale compensation from physical digital caliper readings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_hole_mm": {"type": "number"},
                "measured_hole_mm": {"type": "number"},
                "target_outer_mm": {"type": "number", "default": 20.0},
                "measured_outer_mm": {"type": "number", "default": 20.0},
            },
            "required": ["target_hole_mm", "measured_hole_mm"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_render_studio",
        "description": "Generate Blender 4.x studio showcase script and high-resolution 1280x720 studio_hero.png product render.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_emboss",
        "description": "Add a 3D raised emboss (+depth_mm) or engraved deboss (-depth_mm) text label or SVG logo onto any face (top, bottom, front, back, left, right) of a named part and rebuild .glb/.stl/.step.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "part_id": {"type": "string", "description": "Target part_id (e.g. enclosure_lid, lamp_base)"},
                "face": {"type": "string", "enum": ["top", "bottom", "front", "back", "left", "right"], "default": "top"},
                "text": {"type": "string", "default": "", "description": "Text string to emboss/deboss"},
                "svg_content": {"type": "string", "default": "", "description": "Optional raw SVG XML string to emboss/deboss"},
                "depth_mm": {"type": "number", "default": 0.8, "description": "Positive for raised emboss, negative for engraved deboss"},
                "height_mm": {"type": "number", "default": 6.0},
            },
            "required": ["part_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_export_3mf",
        "description": "Export the full multi-part, multi-color assembly in OPC-compliant .3mf format for OrcaSlicer, Bambu Studio, and PrusaSlicer.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_slice",
        "description": "Slice printable parts via native OrcaSlicer/PrusaSlicer CLI or deterministic layer-by-layer slicer to produce G-code, exact layer count, filament grams, and print duration.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "layer_height_mm": {"type": "number", "default": 0.2},
                "infill_pct": {"type": "integer", "default": 20},
                "material": {"type": "string", "default": "PETG"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_brep_feature",
        "description": "Add a parametric B-Rep mechanical feature (screw_boss with heat-set insert pocket, vent_grille, snap_clip, cutout, or fillet) to a part and rebuild STEP/3MF/GLB.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["screw_boss", "vent_grille", "snap_clip", "cutout", "fillet"]},
                "part_id": {"type": "string", "default": "enclosure_base"},
                "params": {"type": "object", "default": {}},
                "label": {"type": "string", "default": ""},
            },
            "required": ["kind"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_ecad_autoroute",
        "description": "Run 2-layer Manhattan/A* copper PCB autorouting on F.Cu and B.Cu with automatic vias, mounting-hole keepouts, and B.Cu GND copper pour.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "grid_mm": {"type": "number", "default": 0.5},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_ecad_cosim",
        "description": "Run 3D populated PCB <-> mechanical enclosure clearance and interference co-simulation and export elec/kicad/pcb_populated.step.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_supplier_quote",
        "description": "Query live InvenTree warehouse (when configured) or distributor pricing catalog for stock quantities, lead times, and Qty 1/10/100/1000 reel breaks across the full BOM.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fab_preset": {"type": "string", "default": "JLCPCB_MJF"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_simulate_industrial",
        "description": "Run industrial solver deck generators & numerical models: Gmsh+CalculiX 3D volumetric FEA (.geo/.inp), Elmer CFD coupled thermal/airflow (.sif), MuJoCo MJCF robotics/drone dynamics (.xml), and Blender HDRI 360-degree turntable script.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "load_n": {"type": "number", "default": 25.0},
                "power_w": {"type": "number", "default": 1.8},
                "ambient_c": {"type": "number", "default": 25.0},
                "airflow_m_s": {"type": "number", "default": 0.15},
                "payload_g": {"type": "number", "default": 150.0},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_run_benchmarks",
        "description": "Execute classical analytical physics benchmarks (CalculiX C3D20R cantilever beam FEA, SciPy 3D FVM thermal energy conservation, MuJoCo static pendulum torque) to prove solver numerical accuracy.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_sketch_solve",
        "description": "Save and solve a 2D parametric sketch with geometric constraints (fixed, horizontal, vertical, distance, parallel, perpendicular, equal_length, point_on_circle, B-spline).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "name": {"type": "string"},
                "points": {"type": "array", "items": {"type": "object"}},
                "constraints": {"type": "array", "items": {"type": "object"}},
                "spline": {"type": "boolean", "default": False},
                "save": {"type": "boolean", "default": True},
            },
            "required": ["points"],
            "additionalProperties": True,
        },
    },
    {
        "name": "tvashter_feature_tree",
        "description": "Manage the editable parametric CSG feature tree (list, add, update, delete, rollback) supporting sketch_extrude, revolve, loft, chamfer_box, boolean_cut, boolean_union, boolean_intersect, and fillet.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "add", "update", "delete", "rollback"], "default": "list"},
                "feature_id": {"type": "string"},
                "kind": {"type": "string"},
                "name": {"type": "string"},
                "params": {"type": "object"},
                "enabled": {"type": "boolean"},
                "rollback_index": {"type": ["integer", "null"]},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_undo",
        "description": "Undo the last workspace edit and rebuild the previous design revision.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_redo",
        "description": "Redo a previously undone workspace edit and rebuild.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_ecad_drc",
        "description": "Run pin-level 2-layer PCB autorouting + spatial geometry DRC (trace-to-trace clearance, edge clearance, mounting hole keepout, via annular ring, 90-Ohm USB diff-pair skew).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_ecad_roundtrip",
        "description": "Import manual component placement and board outline edits made in KiCad (elec/kicad/main.kicad_pcb) back into elec/block_diagram.yaml and specs/interfaces.yaml.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tvashter_autonomous_design",
        "description": "Run a full closed-loop autonomous engineering cycle from a free-form natural language brief: CAD/CSG/B-Rep -> Pin-Level ECAD -> Real CalculiX FEA + 3D FVM Thermal + MuJoCo -> Diagnose failures -> Auto-repair -> Re-verify (respecting Human Locks).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "brief": {"type": "string", "default": ""},
                "provider": {"type": "string", "default": "auto"},
                "load_n": {"type": "number"},
                "power_w": {"type": "number"},
                "max_iterations": {"type": "integer", "default": 4},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_comments_list",
        "description": "List threaded 3D design-review comments and overall release sign-off status.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "part_id": {"type": "string"},
                "status": {"type": "string", "enum": ["open", "resolved", "approved"]},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_comment_add",
        "description": "Create a 3D pinned review comment thread attached to a part and optional [x,y,z] coordinate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "body": {"type": "string"},
                "author": {"type": "string", "default": "AI Reviewer"},
                "part_id": {"type": "string", "default": ""},
                "point_mm": {"type": "array", "items": {"type": "number"}},
                "category": {"type": "string", "default": "review"},
            },
            "required": ["body"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_printer_send",
        "description": "Slice current 3D assembly to G-code and upload (optionally starting print) to a registered OctoPrint, Klipper Moonraker, or Bambu LAN printer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "printer_id": {"type": "string"},
                "start_print": {"type": "boolean", "default": False},
                "layer_height_mm": {"type": "number", "default": 0.2},
            },
            "required": ["printer_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_fab_quote",
        "description": "Package real Gerber/BOM/STEP artifacts and request an instant quote from JLCPCB, PCBWay, or Xometry.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "vendor": {"type": "string", "enum": ["jlcpcb", "xometry", "pcbway"], "default": "jlcpcb"},
                "process": {"type": "string", "enum": ["pcba", "cnc", "fdm", "sla"], "default": "pcba"},
                "qty": {"type": "integer", "default": 10},
            },
            "additionalProperties": False,
        },
    },
]


class TvashterMCPHandler:
    """Handles MCP JSON-RPC 2.0 requests for a Tvashter workspace."""

    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root.resolve()

    def execute_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments or {}

        if name == "tvashter_status":
            assembly = build_assembly(self.project_root)
            report = verify_assembly(assembly, self.project_root)
            params_doc = load_yaml_file(self.project_root / "specs" / "params.yaml")
            return {
                "project_root": str(self.project_root),
                "project_name": assembly.project_name,
                "backend": assembly.backend,
                "outer_envelope_mm": assembly.outer_envelope_mm,
                "total_mass_g": assembly.total_mass_g,
                "part_ids": [p.part_id for p in assembly.parts],
                "parameters": params_doc.get("parameters", {}),
                "verification": report.to_dict(),
                "open_pins": list_pins(self.project_root, include_resolved=False),
            }

        if name == "tvashter_build":
            assembly = build_assembly(self.project_root)
            exports = export_assembly(assembly, self.project_root)
            return {
                "project_name": assembly.project_name,
                "backend": assembly.backend,
                "exports": exports,
                "meta": assembly.to_meta_dict(),
            }

        if name == "tvashter_verify":
            assembly = build_assembly(self.project_root)
            report = verify_assembly(assembly, self.project_root)
            return report.to_dict()

        if name == "tvashter_render":
            assembly = build_assembly(self.project_root)
            report = verify_assembly(assembly, self.project_root)
            views = args.get("views")
            rendered = render_views(assembly, self.project_root, report=report, views=views)
            return {
                "renders": rendered,
                "absolute_paths": {k: str((self.project_root / v).resolve()) for k, v in rendered.items()},
                "passed": report.passed,
            }

        if name == "tvashter_measure":
            assembly = build_assembly(self.project_root)
            return measure_parts(assembly, str(args["part_a"]), str(args["part_b"]))

        if name == "tvashter_get_pins":
            include_resolved = bool(args.get("include_resolved", False))
            return {"pins": list_pins(self.project_root, include_resolved=include_resolved)}

        if name == "tvashter_update_params":
            updates = args.get("updates")
            if not isinstance(updates, dict) or not updates:
                raise ValueError("'updates' must be a non-empty object of parameter names and values.")
            result = update_params(self.project_root, updates, actor="agent")
            assembly = build_assembly(self.project_root)
            exports = export_assembly(assembly, self.project_root)
            report = verify_assembly(assembly, self.project_root)
            renders = render_views(assembly, self.project_root, report=report)
            return {
                "applied": result["applied"],
                "exports": exports,
                "renders": renders,
                "verification": report.to_dict(),
            }

        if name == "tvashter_resolve_pin":
            return resolve_pin(
                self.project_root,
                pin_id=str(args["pin_id"]),
                resolution_note=str(args.get("resolution_note", "")),
            )

        if name == "tvashter_library_search":
            from .library import search_parts

            matches = search_parts(query=str(args.get("query", "")), category=args.get("category"))
            return {"count": len(matches), "parts": matches}

        if name == "tvashter_dfm_check":
            from .engine import run_dfm_analysis

            assembly = build_assembly(self.project_root)
            return run_dfm_analysis(assembly, self.project_root, preset=str(args.get("preset", "DEFAULT_FDM")))

        if name == "tvashter_export_step":
            from .engine import write_step

            assembly = build_assembly(self.project_root)
            out = write_step(assembly, self.project_root / ".tvashter" / "build" / "assembly.step")
            return {
                "step_path": str(out.relative_to(self.project_root)),
                "absolute_path": str(out.resolve()),
                "bytes": out.stat().st_size,
            }

        if name == "tvashter_ecad_verify":
            from .ecad import verify_electronics

            return verify_electronics(self.project_root)

        if name == "tvashter_ecad_build":
            from .ecad import build_kicad_and_fab_pack

            return build_kicad_and_fab_pack(self.project_root)

        if name == "tvashter_datasheet_search":
            from .ecad import search_datasheets

            hits = search_datasheets(self.project_root, query=str(args.get("query", "")))
            return {"count": len(hits), "results": hits}

        if name == "tvashter_power_budget":
            from .ecad import analyze_power_budget

            return analyze_power_budget(
                self.project_root,
                active_duty_cycle=float(args.get("active_duty_cycle", 0.25)),
            )

        if name == "tvashter_generate_firmware":
            from .ecad import generate_firmware

            return generate_firmware(self.project_root)

        if name == "tvashter_simulate":
            from .sim import run_kinematics_sim, run_structural_sim, run_thermal_sim

            assembly = build_assembly(self.project_root)
            structural = run_structural_sim(
                assembly,
                self.project_root,
                load_n=float(args.get("load_n", 25.0)),
                drop_height_m=float(args.get("drop_height_m", 1.2)),
            )
            thermal = run_thermal_sim(
                assembly,
                self.project_root,
                ambient_c=float(args.get("ambient_c", 25.0)),
            )
            kinematics = run_kinematics_sim(assembly)
            return {
                "passed": structural["passed"] and thermal["passed"] and kinematics["passed"],
                "structural": structural,
                "thermal": thermal,
                "kinematics": kinematics,
            }

        if name == "tvashter_bom":
            from .bom import generate_bom

            assembly = build_assembly(self.project_root)
            return generate_bom(assembly, self.project_root, fab_preset=str(args.get("fab_preset", "JLCPCB_MJF")))

        if name == "tvashter_calibrate":
            from .bom import calibrate_workshop

            return calibrate_workshop(
                self.project_root,
                target_hole_mm=float(args["target_hole_mm"]),
                measured_hole_mm=float(args["measured_hole_mm"]),
                target_outer_mm=float(args.get("target_outer_mm", 20.0)),
                measured_outer_mm=float(args.get("measured_outer_mm", 20.0)),
            )

        if name == "tvashter_render_studio":
            from .sim import render_studio_showcase

            assembly = build_assembly(self.project_root)
            export_assembly(assembly, self.project_root)
            return render_studio_showcase(assembly, self.project_root)

        if name == "tvashter_emboss":
            from .engine.emboss import add_emboss_feature

            feat = add_emboss_feature(
                self.project_root,
                part_id=str(args["part_id"]),
                face=str(args.get("face", "top")),
                text=str(args.get("text", "")),
                svg_content=str(args.get("svg_content", "")),
                depth_mm=float(args.get("depth_mm", 0.8)),
                height_mm=float(args.get("height_mm", 6.0)),
            )
            assembly = build_assembly(self.project_root)
            exports = export_assembly(assembly, self.project_root)
            report = verify_assembly(assembly, self.project_root)
            return {
                "feature": feat,
                "exports": exports,
                "passed": report.passed,
                "part_count": len(assembly.parts),
            }

        if name == "tvashter_export_3mf":
            from .engine.brep import write_3mf

            assembly = build_assembly(self.project_root)
            out = write_3mf(assembly, self.project_root / ".tvashter" / "build" / "assembly.3mf")
            return {
                "threemf_path": str(out.relative_to(self.project_root)),
                "absolute_path": str(out.resolve()),
                "bytes": out.stat().st_size,
            }

        if name == "tvashter_slice":
            from .engine.slicer import slice_assembly

            assembly = build_assembly(self.project_root)
            return slice_assembly(
                assembly,
                self.project_root,
                layer_height_mm=float(args.get("layer_height_mm", 0.2)),
                infill_pct=int(args.get("infill_pct", 20)),
                material=str(args.get("material", "PETG")),
            )

        if name == "tvashter_brep_feature":
            from .engine.brep import add_brep_feature

            feat = add_brep_feature(
                self.project_root,
                kind=str(args["kind"]),
                part_id=str(args.get("part_id", "enclosure_base")),
                params=dict(args.get("params") or {}),
                label=str(args.get("label", "")),
            )
            assembly = build_assembly(self.project_root)
            exports = export_assembly(assembly, self.project_root)
            report = verify_assembly(assembly, self.project_root)
            return {
                "feature": feat,
                "exports": exports,
                "passed": report.passed,
                "part_count": len(assembly.parts),
            }

        if name == "tvashter_ecad_autoroute":
            from .ecad import autoroute_project_pcb

            return autoroute_project_pcb(self.project_root, grid_mm=float(args.get("grid_mm", 0.5)))

        if name == "tvashter_ecad_cosim":
            from .ecad import run_pcb_mechanical_cosim

            return run_pcb_mechanical_cosim(self.project_root)

        if name == "tvashter_supplier_quote":
            from .bom import generate_bom
            from .suppliers import quote_bom_suppliers

            assembly = build_assembly(self.project_root)
            bom = generate_bom(assembly, self.project_root, fab_preset=str(args.get("fab_preset", "JLCPCB_MJF")))
            return quote_bom_suppliers(bom, use_live_api=True)

        if name == "tvashter_simulate_industrial":
            from .sim import run_industrial_sim_suite

            assembly = build_assembly(self.project_root)
            return run_industrial_sim_suite(
                assembly,
                self.project_root,
                load_n=float(args.get("load_n", 25.0)),
                power_w=float(args.get("power_w", 1.8)),
                ambient_c=float(args.get("ambient_c", 25.0)),
                airflow_m_s=float(args.get("airflow_m_s", 0.15)),
                payload_g=float(args.get("payload_g", 150.0)),
            )

        if name == "tvashter_run_benchmarks":
            from .sim import run_all_benchmarks

            return run_all_benchmarks()

        if name == "tvashter_sketch_solve":
            from .engine.sketch import save_sketch, solve_sketch

            sketch_doc = {k: v for k, v in args.items() if k != "save"}
            if args.get("save", True):
                sketch_doc = save_sketch(self.project_root, sketch_doc)
            return solve_sketch(sketch_doc)

        if name == "tvashter_feature_tree":
            from .engine.feature_tree import (
                add_tree_feature,
                delete_tree_feature,
                load_feature_tree,
                set_feature_rollback,
                update_tree_feature,
            )
            from .history import ensure_baseline_history, record_history_point

            act = str(args.get("action", "list")).lower()
            if act == "list":
                return load_feature_tree(self.project_root)
            ensure_baseline_history(self.project_root, label="Before MCP feature tree edit")
            if act == "add":
                feat = add_tree_feature(
                    self.project_root,
                    kind=str(args["kind"]),
                    name=str(args.get("name", "")),
                    params=dict(args.get("params") or {}),
                    enabled=bool(args.get("enabled", True)),
                )
                record_history_point(self.project_root, label=f"MCP Add {feat['kind']}")
            elif act == "update":
                feat = update_tree_feature(
                    self.project_root,
                    str(args["feature_id"]),
                    params=args.get("params"),
                    enabled=args.get("enabled"),
                    name=args.get("name"),
                )
                record_history_point(self.project_root, label=f"MCP Update {feat['id']}")
            elif act == "delete":
                delete_tree_feature(self.project_root, str(args["feature_id"]))
                record_history_point(self.project_root, label=f"MCP Delete {args['feature_id']}")
                feat = {"deleted": args["feature_id"]}
            elif act == "rollback":
                feat = set_feature_rollback(self.project_root, args.get("rollback_index"))
            else:
                raise ValueError(f"Unsupported feature_tree action: {act}")
            asm = build_assembly(self.project_root)
            export_assembly(asm, self.project_root)
            return {"result": feat, "tree": load_feature_tree(self.project_root), "part_count": len(asm.parts), "total_mass_g": asm.total_mass_g}

        if name == "tvashter_undo":
            from .history import undo_workspace

            res = undo_workspace(self.project_root)
            asm = build_assembly(self.project_root)
            export_assembly(asm, self.project_root)
            return {**res, "total_mass_g": asm.total_mass_g}

        if name == "tvashter_redo":
            from .history import redo_workspace

            res = redo_workspace(self.project_root)
            asm = build_assembly(self.project_root)
            export_assembly(asm, self.project_root)
            return {**res, "total_mass_g": asm.total_mass_g}

        if name == "tvashter_ecad_drc":
            from .ecad import autoroute_project_pcb

            routed = autoroute_project_pcb(self.project_root)
            return {"drc_passed": routed["drc_passed"], "spatial_drc": routed["spatial_drc"], "diff_pair_spec": routed["diff_pair_spec"], "pad_count": routed["pad_count"]}

        if name == "tvashter_ecad_roundtrip":
            from .ecad import sync_from_kicad_pcb

            return sync_from_kicad_pcb(self.project_root)

        if name == "tvashter_autonomous_design":
            from .agents.designer import run_autonomous_design_loop

            return run_autonomous_design_loop(
                self.project_root,
                brief=str(args.get("brief", "")),
                provider=str(args.get("provider", "auto")),
                load_n=float(args["load_n"]) if args.get("load_n") is not None else None,
                power_w=float(args["power_w"]) if args.get("power_w") is not None else None,
                max_iterations=int(args.get("max_iterations", 4)),
            )

        if name == "tvashter_comments_list":
            from .comments import get_review_signoff_summary, list_comments

            return {
                "comments": list_comments(
                    self.project_root,
                    part_id=args.get("part_id"),
                    status=args.get("status"),
                ),
                "summary": get_review_signoff_summary(self.project_root),
            }

        if name == "tvashter_comment_add":
            from .comments import create_comment

            return create_comment(
                self.project_root,
                body=str(args["body"]),
                author=str(args.get("author", "AI Reviewer")),
                part_id=str(args.get("part_id", "")),
                point_mm=args.get("point_mm"),
                category=str(args.get("category", "review")),
            )

        if name == "tvashter_printer_send":
            from .printers import send_project_to_printer

            return send_project_to_printer(
                self.project_root,
                str(args["printer_id"]),
                start_print=bool(args.get("start_print", False)),
                layer_height_mm=float(args.get("layer_height_mm", 0.2)),
            )

        if name == "tvashter_fab_quote":
            from .suppliers import submit_fab_quote

            return submit_fab_quote(
                self.project_root,
                vendor=str(args.get("vendor", "jlcpcb")),
                process=str(args.get("process", "pcba")),
                qty=int(args.get("qty", 10)),
            )

        raise KeyError(f"Unknown tool: {name}")

    def handle_request(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Process a single JSON-RPC 2.0 request and return a response (or None for notifications)."""
        req_id = message.get("id")
        method = message.get("method", "")
        params = message.get("params") or {}

        # Notifications carry no id and expect no reply
        if req_id is None and method.startswith("notifications/"):
            return None

        try:
            if method == "initialize":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": MCP_PROTOCOL_VERSION,
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "tvashter", "version": __version__},
                    },
                }

            if method == "ping":
                return {"jsonrpc": "2.0", "id": req_id, "result": {}}

            if method == "tools/list":
                return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_DEFINITIONS}}

            if method == "tools/call":
                tool_name = params.get("name", "")
                tool_args = params.get("arguments") or {}
                try:
                    data = self.execute_tool(tool_name, tool_args)
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(data, indent=2)}],
                            "isError": False,
                        },
                    }
                except Exception as exc:  # noqa: BLE001 - report clean tool error to agent
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": f"Error: {exc}"}],
                            "isError": True,
                        },
                    }

            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": str(exc)},
            }


def serve_stdio(project_root: Path | None = None, stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    """Run the MCP server loop over newline-delimited JSON-RPC stdio."""
    root = find_project_root(project_root)
    handler = TvashterMCPHandler(root)
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout

    for line in in_stream:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            out_stream.write(json.dumps(err) + "\n")
            out_stream.flush()
            continue

        reply = handler.handle_request(msg)
        if reply is not None:
            out_stream.write(json.dumps(reply) + "\n")
            out_stream.flush()
