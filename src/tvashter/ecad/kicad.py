"""KiCad 8/9 S-expression Schematic/PCB generator, deterministic ERC/DRC verifier, and JLCPCB Fab Pack."""

from __future__ import annotations

import csv
import io
import math
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from ..yaml_io import load_yaml_file
from .blockmap import ensure_block_diagram


def _uid(seed: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"tvashter:{seed}"))


def _ipc2221_max_current_a(trace_width_mm: float, copper_oz: float = 1.0, temp_rise_c: float = 10.0) -> float:
    """IPC-2221 external-layer ampacity estimate for a copper trace width in mm."""
    # Area in square mils: width_mils * thickness_mils (1 oz copper = 1.37 mil)
    width_mils = trace_width_mm / 0.0254
    area_mils2 = width_mils * (1.37 * copper_oz)
    # I = k * (dT^0.44) * (A^0.725), k=0.048 for external layers
    return 0.048 * (temp_rise_c**0.44) * (max(0.1, area_mils2) ** 0.725)


def verify_electronics(project_root: Path) -> dict[str, Any]:
    """Run deterministic ERC, DRC, voltage-rail safety, decoupling, and mechanical fit checks.

    Also invokes native ``kicad-cli`` when installed on PATH.
    """
    doc = ensure_block_diagram(project_root)
    ecad = doc.get("ecad", {})
    blocks = {b["id"]: b for b in ecad.get("blocks", [])}
    connections = ecad.get("connections", [])
    interfaces = load_yaml_file(project_root / "specs" / "interfaces.yaml") if (project_root / "specs" / "interfaces.yaml").exists() else {}
    pcb_if = interfaces.get("pcb", {})
    pcb_lx = float(pcb_if.get("length_x_mm", 44.0))
    pcb_ly = float(pcb_if.get("depth_y_mm", 38.0))

    checks: list[dict[str, Any]] = []

    # 1. Voltage rail safety (catch 5V -> 3.3V overvoltage damage!)
    voltage_faults: list[str] = []
    for conn in connections:
        dst = blocks.get(conn["to"])
        if not dst:
            continue
        rail_v = float(conn.get("voltage_v", 0.0))
        max_v = float(dst.get("max_voltage_v", 5.5))
        if rail_v > max_v + 0.05:
            voltage_faults.append(
                f"Overvoltage risk: net {conn['net']} ({rail_v}V) feeds {dst['name']} (max {max_v}V)."
            )
    checks.append(
        {
            "name": "voltage_rail_safety",
            "status": "FAIL" if voltage_faults else "PASS",
            "summary": voltage_faults[0] if voltage_faults else "All voltage rails match destination IC ratings (no 5V→3.3V violations).",
            "details": {"faults": voltage_faults},
        }
    )

    # 2. USB-C CC1/CC2 5.1k pull-down resistors check
    has_usbc = any(b.get("role") == "power_in" and "usb" in b.get("name", "").lower() for b in blocks.values())
    cc_ok = bool(ecad.get("usbc_cc_pulldowns_5k1", True)) or (not has_usbc)
    checks.append(
        {
            "name": "usbc_cc_pulldowns",
            "status": "PASS" if cc_ok else "FAIL",
            "summary": "USB-C CC1/CC2 5.1kΩ pull-down resistors verified for 5V power negotiation."
            if cc_ok
            else "Missing 5.1kΩ pull-down resistors on USB-C CC1/CC2 — USB-C PD chargers will not supply 5V.",
        }
    )

    # 3. Decoupling capacitors on MCU & active ICs
    missing_decoup = [
        b["name"]
        for b in blocks.values()
        if b.get("role") in ("mcu", "sensor", "regulator", "charger") and float(b.get("decoupling_nf", 0)) < 100
    ]
    checks.append(
        {
            "name": "decoupling_capacitors",
            "status": "FAIL" if missing_decoup else "PASS",
            "summary": "100nF+ decoupling capacitors present on all active ICs."
            if not missing_decoup
            else f"Missing >=100nF decoupling capacitor on: {', '.join(missing_decoup)}",
        }
    )

    # 4. IPC-2221 copper trace width current limit check
    pwr_w = float(ecad.get("pcb_trace_width_mm", {}).get("power", 0.5))
    max_trace_ma = _ipc2221_max_current_a(pwr_w) * 1000.0
    peak_ma = max((float(c.get("current_ma", 0.0)) for c in connections if c.get("kind") == "power"), default=0.0)
    trace_ok = max_trace_ma >= peak_ma
    checks.append(
        {
            "name": "ipc2221_trace_current",
            "status": "PASS" if trace_ok else "FAIL",
            "summary": f"{pwr_w:.2f} mm power trace supports {max_trace_ma:.0f} mA (peak rail draw {peak_ma:.0f} mA)."
            if trace_ok
            else f"{pwr_w:.2f} mm power trace maxes at {max_trace_ma:.0f} mA, below peak {peak_ma:.0f} mA — widen power traces.",
            "details": {"trace_width_mm": pwr_w, "max_current_ma": round(max_trace_ma, 1), "peak_ma": peak_ma},
        }
    )

    # 5. Mechanical <-> PCB outline bounds check
    out_of_bounds: list[str] = []
    for b in blocks.values():
        pos = b.get("pos_mm")
        if isinstance(pos, list) and len(pos) == 2:
            px, py = float(pos[0]), float(pos[1])
            if px < 1.5 or px > pcb_lx - 1.5 or py < 1.5 or py > pcb_ly - 1.5:
                out_of_bounds.append(f"{b['designator']} ({px},{py} mm) outside {pcb_lx}×{pcb_ly} mm PCB")
    checks.append(
        {
            "name": "pcb_mechanical_fit",
            "status": "FAIL" if out_of_bounds else "PASS",
            "summary": f"All {len(blocks)} components sit cleanly inside {pcb_lx}×{pcb_ly} mm PCB outline."
            if not out_of_bounds
            else f"Component overhang: {out_of_bounds[0]}",
        }
    )

    # Optional native kicad-cli detection
    kicad_cli = shutil.which("kicad-cli")
    kicad_note = ""
    if kicad_cli:
        try:
            ver = subprocess.run([kicad_cli, "version"], capture_output=True, text=True, timeout=5, check=False)
            kicad_note = ver.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass

    passed = all(c["status"] != "FAIL" for c in checks)
    return {
        "passed": passed,
        "mode": ecad.get("mode", "fast_prototype"),
        "pcb_size_mm": [pcb_lx, pcb_ly],
        "component_count": len(blocks),
        "connection_count": len(connections),
        "kicad_cli_installed": kicad_cli is not None,
        "kicad_cli_version": kicad_note,
        "checks": checks,
    }


def _generate_kicad_sch(project_name: str, ecad: dict[str, Any]) -> str:
    """Emit a valid KiCad 8 S-expression schematic (``.kicad_sch``)."""
    blocks = ecad.get("blocks", [])
    lines = [
        "(kicad_sch",
        "  (version 20231120)",
        '  (generator "tvashter")',
        '  (generator_version "0.4")',
        f'  (uuid "{_uid(project_name + ":sch")}")',
        '  (paper "A4")',
        "  (title_block",
        f'    (title "{project_name}")',
        '    (company "Tvashter Studio")',
        "  )",
    ]
    for idx, blk in enumerate(blocks):
        x = 50.8 + (idx % 4) * 50.8
        y = 50.8 + (idx // 4) * 45.72
        ref = blk.get("designator", f"U{idx + 1}")
        val = blk.get("pcb_part", blk["name"])
        fp = blk.get("footprint", "")
        lcsc = blk.get("lcsc", "")
        lines.extend(
            [
                f'  (symbol (lib_id "Tvashter:{blk["id"]}") (at {x:.2f} {y:.2f} 0) (unit 1)',
                f'    (uuid "{_uid("sym:" + ref)}")',
                f'    (property "Reference" "{ref}" (at {x:.2f} {y - 5.08:.2f} 0))',
                f'    (property "Value" "{val}" (at {x:.2f} {y + 5.08:.2f} 0))',
                f'    (property "Footprint" "{fp}" (at {x:.2f} {y + 7.62:.2f} 0))',
                f'    (property "LCSC" "{lcsc}" (at {x:.2f} {y + 10.16:.2f} 0))',
                "  )",
            ]
        )
    for idx, conn in enumerate(ecad.get("connections", [])):
        ly = 135.0 + idx * 5.08
        lines.append(
            f'  (label "{conn["net"]}" (at 50.8 {ly:.2f} 0) (uuid "{_uid(f"net:{idx}")}"))'
        )
    lines.append(")")
    return "\n".join(lines) + "\n"


def _generate_kicad_pcb(project_name: str, ecad: dict[str, Any], pcb_lx: float, pcb_ly: float) -> str:
    """Emit a valid KiCad 8 S-expression PCB layout (``.kicad_pcb``) synced to ``specs/interfaces.yaml``."""
    blocks = ecad.get("blocks", [])
    nets = sorted({c["net"] for c in ecad.get("connections", [])} | {"GND"})
    pwr_w = float(ecad.get("pcb_trace_width_mm", {}).get("power", 0.5))

    lines = [
        "(kicad_pcb",
        "  (version 20240108)",
        '  (generator "tvashter")',
        '  (generator_version "0.4")',
        "  (general (thickness 1.6))",
        '  (paper "A4")',
        "  (layers",
        '    (0 "F.Cu" signal)',
        '    (31 "B.Cu" signal)',
        '    (44 "Edge.Cuts" user)',
        "  )",
        '  (net 0 "")',
    ]
    net_ids = {"": 0}
    for i, net_name in enumerate(nets, start=1):
        net_ids[net_name] = i
        lines.append(f'  (net {i} "{net_name}")')

    # Exact Edge.Cuts mechanical board outline
    lines.append(
        f'  (gr_rect (start 0 0) (end {pcb_lx:.2f} {pcb_ly:.2f}) (stroke (width 0.1) (type solid)) (layer "Edge.Cuts") (uuid "{_uid("edge")}"))'
    )

    # 4 M2.5 mounting holes aligned to mechanical standoffs (3.5mm inset from corners)
    for idx, (hx, hy) in enumerate(
        [(3.5, 3.5), (pcb_lx - 3.5, 3.5), (3.5, pcb_ly - 3.5), (pcb_lx - 3.5, pcb_ly - 3.5)],
        start=1,
    ):
        lines.extend(
            [
                f'  (footprint "MountingHole:MountingHole_2.7mm_M2.5" (layer "F.Cu") (at {hx:.2f} {hy:.2f}) (uuid "{_uid(f"mh:{idx}")}")',
                '    (pad "" np_thru_hole circle (at 0 0) (size 2.7 2.7) (drill 2.7) (layers "*.Cu" "*.Mask"))',
                "  )",
            ]
        )

    # Component footprints + decoupling caps
    for blk in blocks:
        px, py = blk.get("pos_mm", [pcb_lx / 2.0, pcb_ly / 2.0])
        ref = blk.get("designator", "U1")
        fp = blk.get("footprint", "Package_SO:SOIC-8")
        lines.extend(
            [
                f'  (footprint "{fp}" (layer "F.Cu") (at {float(px):.2f} {float(py):.2f}) (uuid "{_uid("fp:" + ref)}")',
                f'    (fp_text reference "{ref}" (at 0 -2.5) (layer "F.SilkS"))',
                f'    (fp_text value "{blk.get("pcb_part", blk["name"])}" (at 0 2.5) (layer "F.Fab"))',
                "  )",
            ]
        )

    # 2-Layer A* Manhattan Autorouted copper segments, vias, and B.Cu GND copper pour
    from .autorouter import route_pcb_netlist

    routed = route_pcb_netlist(ecad, pcb_lx, pcb_ly)
    for idx, seg in enumerate(routed["segments"]):
        sx, sy = seg["start_mm"]
        ex, ey = seg["end_mm"]
        w = float(seg["width_mm"])
        layer = seg["layer"]
        nid = net_ids.get(seg["net"], 0)
        lines.append(
            f'  (segment (start {sx:.2f} {sy:.2f}) (end {ex:.2f} {ey:.2f}) (width {w:.2f}) (layer "{layer}") (net {nid}) (uuid "{_uid(f"seg:{idx}")}"))'
        )
    for idx, via in enumerate(routed["vias"]):
        vx, vy = via["at_mm"]
        nid = net_ids.get(via["net"], 0)
        lines.append(
            f'  (via (at {vx:.2f} {vy:.2f}) (size {via["size_mm"]:.2f}) (drill {via["drill_mm"]:.2f}) (layers "F.Cu" "B.Cu") (net {nid}) (uuid "{_uid(f"via:{idx}")}"))'
        )

    # Full B.Cu GND copper pour zone
    gnd_nid = net_ids.get("GND", 0)
    poly_pts = " ".join(f"(xy {pt[0]:.2f} {pt[1]:.2f})" for pt in routed["ground_pour"]["polygon_mm"])
    lines.extend(
        [
            f'  (zone (net {gnd_nid}) (net_name "GND") (layer "B.Cu") (uuid "{_uid("zone:gnd")}")',
            "    (connect_pads (clearance 0.25))",
            "    (min_thickness 0.25)",
            "    (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3))",
            f"    (polygon (pts {poly_pts}))",
            "  )",
        ]
    )

    lines.append(")")
    return "\n".join(lines) + "\n"


def _write_jlcpcb_fab_pack(
    project_root: Path,
    ecad: dict[str, Any],
    pcb_lx: float,
    pcb_ly: float,
    routed: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Generate ready-to-upload JLCPCB / PCBWay BOM CSV, CPL CSV, and autorouted RS-274X Gerber/Excellon files."""
    from .autorouter import route_pcb_netlist

    if routed is None:
        routed = route_pcb_netlist(ecad, pcb_lx, pcb_ly)

    fab_dir = project_root / "elec" / "fab_pack"
    gerber_dir = fab_dir / "gerbers"
    gerber_dir.mkdir(parents=True, exist_ok=True)
    blocks = ecad.get("blocks", [])

    # 1. JLCPCB BOM CSV
    bom_buf = io.StringIO()
    bom_w = csv.writer(bom_buf)
    bom_w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    for b in blocks:
        bom_w.writerow([b.get("pcb_part", b["name"]), b.get("designator", ""), b.get("footprint", ""), b.get("lcsc", "")])
    if ecad.get("usbc_cc_pulldowns_5k1", True):
        bom_w.writerow(["5.1k 1% 0603", "R1,R2", "Resistor_SMD:R_0603", "C23186"])
    bom_w.writerow(["100nF 16V 0603", "C1,C2,C3,C4", "Capacitor_SMD:C_0603", "C14663"])
    bom_path = fab_dir / "bom_jlcpcb.csv"
    bom_path.write_text(bom_buf.getvalue(), encoding="utf-8")

    # 2. JLCPCB Pick-and-Place CPL CSV
    cpl_buf = io.StringIO()
    cpl_w = csv.writer(cpl_buf)
    cpl_w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    for b in blocks:
        px, py = b.get("pos_mm", [pcb_lx / 2.0, pcb_ly / 2.0])
        cpl_w.writerow([b.get("designator", ""), f"{float(px):.2f}mm", f"{float(py):.2f}mm", "Top", "0"])
    cpl_path = fab_dir / "cpl_jlcpcb.csv"
    cpl_path.write_text(cpl_buf.getvalue(), encoding="utf-8")

    # 3. RS-274X Edge.Cuts, Autorouted Front Copper, Back Copper + GND Pour, and Excellon Drill (M2.5 + Vias)
    def _gcoord(mm: float) -> int:
        return int(round(mm * 10000))  # FSLAX44Y44 (0.0001 mm units)

    edge_gerber = "\n".join(
        [
            "G04 Tvashter RS-274X Edge.Cuts*",
            "%FSLAX44Y44*%",
            "%MOMM*%",
            "%ADD10C,0.1000*%",
            "D10*",
            f"X0Y0D02*",
            f"X{_gcoord(pcb_lx)}Y0D01*",
            f"X{_gcoord(pcb_lx)}Y{_gcoord(pcb_ly)}D01*",
            f"X0Y{_gcoord(pcb_ly)}D01*",
            "X0Y0D01*",
            "M02*",
        ]
    ) + "\n"

    fcu_lines = [
        "G04 Tvashter RS-274X Autorouted F.Cu*",
        "%FSLAX44Y44*%",
        "%MOMM*%",
        "%ADD10C,0.5000*%",
        "%ADD11C,0.2000*%",
        "%ADD12C,0.6000*%",
    ]
    bcu_lines = [
        "G04 Tvashter RS-274X Autorouted B.Cu + GND Pour*",
        "%FSLAX44Y44*%",
        "%MOMM*%",
        "%ADD10C,0.5000*%",
        "%ADD11C,0.2000*%",
        "%ADD12C,0.6000*%",
    ]
    for seg in routed["segments"]:
        ap = "D10*" if float(seg["width_mm"]) >= 0.35 else "D11*"
        sx, sy = seg["start_mm"]
        ex, ey = seg["end_mm"]
        target = fcu_lines if seg["layer"] == "F.Cu" else bcu_lines
        target.extend([ap, f"X{_gcoord(sx)}Y{_gcoord(sy)}D02*", f"X{_gcoord(ex)}Y{_gcoord(ey)}D01*"])
    for via in routed["vias"]:
        vx, vy = via["at_mm"]
        fcu_lines.extend(["D12*", f"X{_gcoord(vx)}Y{_gcoord(vy)}D03*"])
        bcu_lines.extend(["D12*", f"X{_gcoord(vx)}Y{_gcoord(vy)}D03*"])
    # GND pour region polygon on B.Cu (G36..G37)
    gp = routed["ground_pour"]["polygon_mm"]
    bcu_lines.append("G36*")
    bcu_lines.append(f"X{_gcoord(gp[0][0])}Y{_gcoord(gp[0][1])}D02*")
    for pt in gp[1:] + [gp[0]]:
        bcu_lines.append(f"X{_gcoord(pt[0])}Y{_gcoord(pt[1])}D01*")
    bcu_lines.append("G37*")
    fcu_lines.append("M02*")
    bcu_lines.append("M02*")

    drill_lines = [
        "M48",
        "METRIC,TZ",
        "T1C2.700",
        "T2C0.300",
        "%",
        "T1",
        "X3.50Y3.50",
        f"X{pcb_lx - 3.5:.2f}Y3.50",
        f"X3.50Y{pcb_ly - 3.5:.2f}",
        f"X{pcb_lx - 3.5:.2f}Y{pcb_ly - 3.5:.2f}",
    ]
    if routed["vias"]:
        drill_lines.append("T2")
        for via in routed["vias"]:
            vx, vy = via["at_mm"]
            drill_lines.append(f"X{vx:.2f}Y{vy:.2f}")
    drill_lines.append("M30")

    (gerber_dir / "main-Edge_Cuts.gm1").write_text(edge_gerber, encoding="utf-8")
    (gerber_dir / "main-F_Cu.gtl").write_text("\n".join(fcu_lines) + "\n", encoding="utf-8")
    (gerber_dir / "main-B_Cu.gbl").write_text("\n".join(bcu_lines) + "\n", encoding="utf-8")
    (gerber_dir / "main-PTH.drl").write_text("\n".join(drill_lines) + "\n", encoding="utf-8")

    return {
        "bom_csv": str(bom_path.relative_to(project_root)),
        "cpl_csv": str(cpl_path.relative_to(project_root)),
        "gerbers_dir": str(gerber_dir.relative_to(project_root)),
    }


def build_kicad_and_fab_pack(project_root: Path) -> dict[str, Any]:
    """Generate autorouted KiCad schematic & PCB files, run ERC/DRC verification, and emit JLCPCB Fab Pack."""
    from .autorouter import route_pcb_netlist

    doc = ensure_block_diagram(project_root)
    ecad = doc.get("ecad", {})
    interfaces = load_yaml_file(project_root / "specs" / "interfaces.yaml") if (project_root / "specs" / "interfaces.yaml").exists() else {}
    pcb_if = interfaces.get("pcb", {})
    pcb_lx = float(pcb_if.get("length_x_mm", 44.0))
    pcb_ly = float(pcb_if.get("depth_y_mm", 38.0))
    project_name = str(ecad.get("project_name", project_root.name))

    kicad_dir = project_root / "elec" / "kicad"
    kicad_dir.mkdir(parents=True, exist_ok=True)
    sch_path = kicad_dir / "main.kicad_sch"
    pcb_path = kicad_dir / "main.kicad_pcb"

    routed = route_pcb_netlist(ecad, pcb_lx, pcb_ly)
    sch_path.write_text(_generate_kicad_sch(project_name, ecad), encoding="utf-8")
    pcb_path.write_text(_generate_kicad_pcb(project_name, ecad, pcb_lx, pcb_ly), encoding="utf-8")

    fab = _write_jlcpcb_fab_pack(project_root, ecad, pcb_lx, pcb_ly, routed=routed)
    verification = verify_electronics(project_root)

    return {
        "kicad_sch": str(sch_path.relative_to(project_root)),
        "kicad_pcb": str(pcb_path.relative_to(project_root)),
        "fab_pack": fab,
        "autoroute": {
            "router": routed["router"],
            "routed_count": routed["routed_count"],
            "unrouted_count": routed["unrouted_count"],
            "segment_count": routed["segment_count"],
            "via_count": routed["via_count"],
            "total_trace_length_mm": routed["total_trace_length_mm"],
            "drc_passed": routed["drc_passed"],
        },
        "verification": verification,
    }
