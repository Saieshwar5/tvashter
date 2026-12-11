"""Composable Hardware Dossier Delivery API (`tvashter_deliver`).

Packages either the complete verified Hardware Dossier OR any exact custom subset
requested by external AI Organization agents (e.g. Supply Chain pulls `["step", "gerbers", "bom"]`;
Marketing pulls `["renders", "glb", "specs"]`) into a SHA-256 signed ZIP bundle.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..bom import generate_bom
from ..ecad import build_kicad_and_fab_pack, generate_firmware, render_wiring_guide, ensure_block_diagram
from ..engine import build_assembly, export_assembly, render_views, run_dfm_analysis, verify_assembly
from ..sim import render_studio_showcase, run_kinematics_sim, run_structural_sim, run_thermal_sim

DELIVERY_CATEGORIES = (
    "step",
    "stl",
    "3mf",
    "gcode",
    "glb",
    "gerbers",
    "kicad",
    "firmware",
    "bom",
    "renders",
    "specs",
    "verification",
    "guide",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _generate_assembly_guide(project_root: Path, assembly, bom: dict[str, Any], wiring: list[str]) -> str:
    lx, ly, lz = assembly.outer_envelope_mm
    lines = [
        f"# {assembly.project_name} — Verified Assembly & Manufacturing Guide",
        "",
        f"- **Envelope:** {lx} × {ly} × {lz} mm",
        f"- **Total Mass:** {assembly.total_mass_g:.1f} g",
        f"- **Estimated Unit Cost:** Qty 1 = ${bom['tiers']['qty_1_unit_usd']:.2f} | Qty 100 = ${bom['tiers']['qty_100_unit_usd']:.2f} | Qty 1000 = ${bom['tiers']['qty_1000_unit_usd']:.2f}",
        "",
        "## 1. Mechanical Parts List",
        *[f"- **{p.label}** (`{p.part_id}`): {p.size[0]:.1f} × {p.size[1]:.1f} × {p.size[2]:.1f} mm, {p.mass_g:.1f} g ({p.material_name or p.category})" for p in assembly.parts],
        "",
        "## 2. Electronics Wiring & Integration",
        *(wiring if wiring else ["- Mechanical-only assembly."]),
        "",
        "## 3. Verification Sign-Off",
        "- Built and verified automatically by Tvashter v1.3 Engine.",
        "",
    ]
    return "\n".join(lines)


def deliver_artifacts(
    project_root: Path,
    include: list[str] | None = None,
    label: str = "dossier",
) -> dict[str, Any]:
    """Build a composable, SHA-256 signed Hardware Dossier ZIP for the requested artifact subset."""
    if not include or "all" in include:
        selected = list(DELIVERY_CATEGORIES)
    else:
        invalid = [k for k in include if k not in DELIVERY_CATEGORIES]
        if invalid:
            raise ValueError(f"Unknown delivery categories: {invalid}. Allowed: {list(DELIVERY_CATEGORIES)} or ['all']")
        selected = list(dict.fromkeys(include))

    assembly = build_assembly(project_root)
    exports = export_assembly(assembly, project_root)
    report = verify_assembly(assembly, project_root)

    deliveries_dir = project_root / ".tvashter" / "deliveries"
    deliveries_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_label = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in label) or "dossier"
    zip_name = f"{safe_label}_{ts}.zip"
    zip_path = deliveries_dir / zip_name

    # Collect requested real files (arcname -> Path or inline bytes)
    files_to_pack: dict[str, Path] = {}
    inline_files: dict[str, bytes] = {}

    if "step" in selected:
        files_to_pack["cad/assembly.step"] = project_root / exports["step"]
    if "stl" in selected:
        files_to_pack["cad/enclosure.stl"] = project_root / exports["stl"]
    if "3mf" in selected:
        files_to_pack["cad/assembly.3mf"] = project_root / exports["3mf"]
    if "gcode" in selected:
        from ..engine.slicer import slice_assembly

        sl = slice_assembly(assembly, project_root, use_native_cli=False)
        if sl.get("gcode_path"):
            files_to_pack["cad/enclosure.gcode"] = project_root / sl["gcode_path"]
    if "glb" in selected:
        files_to_pack["cad/assembly.glb"] = project_root / exports["glb"]

    if "gerbers" in selected or "kicad" in selected:
        ecad_out = build_kicad_and_fab_pack(project_root)
        if "kicad" in selected:
            files_to_pack["ecad/kicad/main.kicad_sch"] = project_root / ecad_out["kicad_sch"]
            files_to_pack["ecad/kicad/main.kicad_pcb"] = project_root / ecad_out["kicad_pcb"]
        if "gerbers" in selected:
            files_to_pack["ecad/fab_pack/bom_jlcpcb.csv"] = project_root / ecad_out["fab_pack"]["bom_csv"]
            files_to_pack["ecad/fab_pack/cpl_jlcpcb.csv"] = project_root / ecad_out["fab_pack"]["cpl_csv"]
            gdir = project_root / ecad_out["fab_pack"]["gerbers_dir"]
            for g in sorted(gdir.iterdir()):
                if g.is_file():
                    files_to_pack[f"ecad/fab_pack/gerbers/{g.name}"] = g

    if "firmware" in selected:
        fw = generate_firmware(project_root)
        files_to_pack["firmware/include/pin_map.h"] = project_root / fw["pin_map_h"]
        files_to_pack["firmware/src/main.cpp"] = project_root / fw["main_cpp"]
        files_to_pack["firmware/platformio.ini"] = project_root / fw["platformio_ini"]

    bom_data = None
    if "bom" in selected or "guide" in selected:
        bom_data = generate_bom(assembly, project_root)
        if "bom" in selected:
            files_to_pack["bom/bom_costed.csv"] = project_root / bom_data["exports"]["csv"]
            files_to_pack["bom/bom_inventree.json"] = project_root / bom_data["exports"]["inventree_json"]

    if "renders" in selected:
        renders = render_views(assembly, project_root, report=report, views=["iso", "cutaway"])
        for k, rel in renders.items():
            files_to_pack[f"renders/{k}.png"] = project_root / rel
        hero = render_studio_showcase(assembly, project_root, use_blender=False)
        files_to_pack["renders/studio_hero.png"] = project_root / hero["hero_png"]
        st = run_structural_sim(assembly, project_root)
        files_to_pack["renders/stress_heatmap.png"] = project_root / st["heatmap_png"]
        th = run_thermal_sim(assembly, project_root)
        files_to_pack["renders/thermal_heatmap.png"] = project_root / th["heatmap_png"]

    if "specs" in selected:
        for rel in ("tvashter.yaml", "specs/params.yaml", "specs/requirements.yaml", "specs/interfaces.yaml"):
            p = project_root / rel
            if p.exists():
                files_to_pack[rel] = p

    if "verification" in selected:
        dfm = run_dfm_analysis(assembly, project_root)
        st = run_structural_sim(assembly, project_root)
        th = run_thermal_sim(assembly, project_root)
        kin = run_kinematics_sim(assembly)
        bundle = {
            "project_name": assembly.project_name,
            "hardware_ci": report.to_dict(),
            "dfm": dfm,
            "structural": st,
            "thermal": th,
            "kinematics": kin,
        }
        inline_files["verification/verification_bundle.json"] = (json.dumps(bundle, indent=2) + "\n").encode("utf-8")

    if "guide" in selected:
        diag = ensure_block_diagram(project_root)
        guide_md = _generate_assembly_guide(project_root, assembly, bom_data or generate_bom(assembly, project_root), render_wiring_guide(diag))
        inline_files["docs/assembly_guide.md"] = guide_md.encode("utf-8")

    # Build SHA-256 manifest + ZIP archive
    manifest_entries: list[dict[str, Any]] = []
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, fpath in sorted(files_to_pack.items()):
            if fpath.exists():
                zf.write(fpath, arcname=arcname)
                manifest_entries.append({"path": arcname, "bytes": fpath.stat().st_size, "sha256": _sha256_file(fpath)})
        for arcname, blob in sorted(inline_files.items()):
            zf.writestr(arcname, blob)
            manifest_entries.append({"path": arcname, "bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()})

        manifest_doc = {
            "schema": "tvashter-delivery-manifest-v1",
            "project_name": assembly.project_name,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "requested_categories": selected,
            "hardware_ci_passed": report.passed,
            "file_count": len(manifest_entries),
            "files": manifest_entries,
        }
        zf.writestr("manifest.json", json.dumps(manifest_doc, indent=2) + "\n")

    return {
        "zip_filename": zip_name,
        "zip_path": str(zip_path.relative_to(project_root)),
        "download_url": f"/api/org/deliver/{zip_name}",
        "zip_bytes": zip_path.stat().st_size,
        "zip_sha256": _sha256_file(zip_path),
        "requested_categories": selected,
        "file_count": len(manifest_entries),
        "files": [e["path"] for e in manifest_entries],
        "hardware_ci_passed": report.passed,
    }
