"""Costed Multi-Tier BOM (Qty 1 / 10 / 100 / 1000), InvenTree Export & Physical Caliper Calibration."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from .ecad.blockmap import ensure_block_diagram
from .engine.dfm import run_dfm_analysis
from .library.parts import VERIFIED_PARTS
from .schema import Assembly
from .yaml_io import dump_yaml_file, load_yaml_file


def _lookup_catalog_cost(part_id: str, semantic_tag: str, category: str) -> tuple[str, float]:
    for key, spec in VERIFIED_PARTS.items():
        if key == semantic_tag or key in part_id:
            return str(spec["sku"]), float(spec["unit_cost_usd"])
    defaults = {
        "electronics": ("CUSTOM-PCB-PCBA", 8.50),
        "power": ("BAT-PACK-STD", 4.50),
        "port": ("GCT-USB4105", 0.45),
        "fastener": ("DIN912-METRIC", 0.12),
        "actuator": ("ACT-STD", 9.00),
        "bearing": ("SKF-608-2Z", 1.10),
    }
    return defaults.get(category, ("FAB-CUSTOM", 1.50))


def generate_bom(assembly: Assembly, project_root: Path, fab_preset: str = "JLCPCB_MJF") -> dict[str, Any]:
    """Build itemized multi-tier costed BOM (Qty 1 / 10 / 100 / 1000) and export CSV + InvenTree JSON."""
    dfm = run_dfm_analysis(assembly, project_root, preset=fab_preset)
    ecad = ensure_block_diagram(project_root).get("ecad", {})

    items: list[dict[str, Any]] = []

    # 1. Structural shell / machined housing line item
    struct_parts = [p for p in assembly.parts if p.category == "enclosure"]
    if struct_parts:
        shell_mass = round(sum(p.mass_g for p in struct_parts), 1)
        items.append(
            {
                "part_id": "structural_housing_set",
                "name": f"Enclosure / Structural Parts ({len(struct_parts)} pcs, {dfm['preset_name']})",
                "category": "mechanical",
                "sku": f"TVA-{fab_preset}",
                "qty": 1,
                "mass_g": shell_mass,
                "unit_cost_q1_usd": round(dfm["estimated_cost_usd"], 2),
                "unit_cost_q10_usd": round(dfm["estimated_cost_usd"] * 0.72, 2),
                "unit_cost_q100_usd": round(dfm["estimated_cost_usd"] * 0.44, 2),
                "unit_cost_q1000_usd": round(dfm["estimated_cost_usd"] * 0.24, 2),
            }
        )

    # 2. Non-enclosure physical parts (fasteners, actuators, bearings, batteries, sensors)
    for part in assembly.parts:
        if part.category == "enclosure":
            continue
        sku, cost = _lookup_catalog_cost(part.part_id, part.semantic_tag, part.category)
        items.append(
            {
                "part_id": part.part_id,
                "name": part.label,
                "category": part.category,
                "sku": sku,
                "qty": 1,
                "mass_g": part.mass_g,
                "unit_cost_q1_usd": round(cost, 2),
                "unit_cost_q10_usd": round(cost * 0.88, 2),
                "unit_cost_q100_usd": round(cost * 0.74, 2),
                "unit_cost_q1000_usd": round(cost * 0.58, 2),
            }
        )

    # 3. PCB + PCBA assembly cost estimate when electronics exist
    has_elec = any(p.category in ("electronics", "port") for p in assembly.parts)
    if has_elec:
        blocks = ecad.get("blocks", [])
        pcba_q1 = round(12.0 + len(blocks) * 1.4, 2)
        items.append(
            {
                "part_id": "custom_pcba_assembly",
                "name": f"2-Layer FR4 PCB + SMT Assembly ({len(blocks)} blocks)",
                "category": "pcba",
                "sku": "JLCPCB-2L-SMT",
                "qty": 1,
                "mass_g": 0.0,
                "unit_cost_q1_usd": pcba_q1,
                "unit_cost_q10_usd": round(pcba_q1 * 0.45, 2),
                "unit_cost_q100_usd": round(pcba_q1 * 0.22, 2),
                "unit_cost_q1000_usd": round(pcba_q1 * 0.12, 2),
            }
        )

    tiers = {
        "qty_1_unit_usd": round(sum(i["unit_cost_q1_usd"] * i["qty"] for i in items), 2),
        "qty_10_unit_usd": round(sum(i["unit_cost_q10_usd"] * i["qty"] for i in items), 2),
        "qty_100_unit_usd": round(sum(i["unit_cost_q100_usd"] * i["qty"] for i in items), 2),
        "qty_1000_unit_usd": round(sum(i["unit_cost_q1000_usd"] * i["qty"] for i in items), 2),
    }

    # Export CSV & InvenTree-compatible JSON into .tvashter/build/
    build_dir = project_root / ".tvashter" / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(["Part ID", "Name", "Category", "SKU", "Qty", "Mass (g)", "Unit Q1 ($)", "Unit Q10 ($)", "Unit Q100 ($)", "Unit Q1000 ($)"])
    for it in items:
        writer.writerow([
            it["part_id"], it["name"], it["category"], it["sku"], it["qty"], it["mass_g"],
            it["unit_cost_q1_usd"], it["unit_cost_q10_usd"], it["unit_cost_q100_usd"], it["unit_cost_q1000_usd"],
        ])
    csv_path = build_dir / "bom_costed.csv"
    csv_path.write_text(csv_buf.getvalue(), encoding="utf-8")

    inventree_payload = {
        "schema": "inventree-bom-v1",
        "project_name": assembly.project_name,
        "fab_preset": fab_preset,
        "total_mass_g": assembly.total_mass_g,
        "tiers": tiers,
        "bom_items": items,
    }
    json_path = build_dir / "bom_inventree.json"
    json_path.write_text(json.dumps(inventree_payload, indent=2) + "\n", encoding="utf-8")

    return {
        "project_name": assembly.project_name,
        "fab_preset": fab_preset,
        "item_count": len(items),
        "total_mass_g": assembly.total_mass_g,
        "tiers": tiers,
        "items": items,
        "exports": {
            "csv": str(csv_path.relative_to(project_root)),
            "inventree_json": str(json_path.relative_to(project_root)),
        },
    }


def calibrate_workshop(
    project_root: Path,
    target_hole_mm: float,
    measured_hole_mm: float,
    target_outer_mm: float = 20.0,
    measured_outer_mm: float = 20.0,
    printer_name: str | None = None,
) -> dict[str, Any]:
    """Compute exact real-world hole shrinkage & XY scale calibration from physical digital caliper readings."""
    if target_hole_mm <= 0 or target_outer_mm <= 0 or measured_outer_mm <= 0:
        raise ValueError("Caliper measurements must be positive millimeter values.")

    hole_shrink_mm = round(max(0.0, target_hole_mm - measured_hole_mm), 3)
    xy_scale = round(target_outer_mm / measured_outer_mm, 5)
    sliding_fit_mm = round(max(0.15, hole_shrink_mm + 0.12), 3)

    prof_path = project_root / "lab" / "workshop_profiles.yaml"
    prof_path.parent.mkdir(parents=True, exist_ok=True)
    doc = load_yaml_file(prof_path) if prof_path.exists() else {"printer": {}}
    printer = doc.get("printer", {}) if isinstance(doc.get("printer"), dict) else {}
    if printer_name:
        printer["name"] = printer_name
    printer["hole_shrink_compensation_mm"] = hole_shrink_mm
    printer["xy_scale_factor"] = xy_scale
    printer["sliding_fit_clearance_mm"] = sliding_fit_mm
    printer["last_caliper_test"] = {
        "target_hole_mm": target_hole_mm,
        "measured_hole_mm": measured_hole_mm,
        "target_outer_mm": target_outer_mm,
        "measured_outer_mm": measured_outer_mm,
    }
    doc["printer"] = printer
    dump_yaml_file(prof_path, doc)
    return {"profile_path": str(prof_path.relative_to(project_root)), "printer": printer}
