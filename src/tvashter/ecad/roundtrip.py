"""Bidirectional KiCad `.kicad_pcb` Round-Trip Parser & Sync Engine.

Allows engineers to open ``elec/kicad/main.kicad_pcb`` in KiCad, move footprints,
rotate components, or resize the ``Edge.Cuts`` board outline — and pull those exact
changes cleanly back into ``elec/block_diagram.yaml`` and ``specs/interfaces.yaml``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..yaml_io import dump_yaml_file, load_yaml_file
from .blockmap import ensure_block_diagram


def parse_kicad_pcb(pcb_text: str) -> dict[str, Any]:
    """Extract board dimensions, footprints (designator, footprint, pos_mm, rotation_deg), nets, segments & vias from a ``.kicad_pcb`` file."""
    # Parse Edge.Cuts gr_rect
    board_mm: list[float] | None = None
    m_rect = re.search(
        r"\(gr_rect\s+\(start\s+([-\d.]+)\s+([-\d.]+)\)\s+\(end\s+([-\d.]+)\s+([-\d.]+)\).*?\(layer\s+\"Edge\.Cuts\"\)",
        pcb_text,
        flags=re.DOTALL,
    )
    if m_rect:
        x0, y0, x1, y1 = (float(m_rect.group(i)) for i in range(1, 5))
        board_mm = [round(abs(x1 - x0), 3), round(abs(y1 - y0), 3)]

    # Parse nets
    nets: dict[int, str] = {}
    for m_net in re.finditer(r"\(net\s+(\d+)\s+\"([^\"]*)\"\)", pcb_text):
        nets[int(m_net.group(1))] = m_net.group(2)

    # Parse footprints block-by-block using balanced parenthesis scan
    footprints: list[dict[str, Any]] = []
    pos = 0
    while True:
        idx = pcb_text.find("(footprint ", pos)
        if idx == -1:
            break
        depth = 0
        end = idx
        for k in range(idx, len(pcb_text)):
            ch = pcb_text[k]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    end = k + 1
                    break
        block = pcb_text[idx:end]
        pos = end

        m_hdr = re.search(r'\(footprint\s+"([^"]+)"', block)
        m_at = re.search(r'\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)', block)
        m_ref = re.search(r'\(fp_text\s+reference\s+"([^"]+)"', block) or re.search(r'\(property\s+"Reference"\s+"([^"]+)"', block)
        m_val = re.search(r'\(fp_text\s+value\s+"([^"]+)"', block) or re.search(r'\(property\s+"Value"\s+"([^"]+)"', block)
        pad_count = len(re.findall(r"\(pad\s+", block))
        if m_hdr and m_at:
            footprints.append(
                {
                    "footprint": m_hdr.group(1),
                    "designator": m_ref.group(1) if m_ref else "",
                    "value": m_val.group(1) if m_val else "",
                    "pos_mm": [round(float(m_at.group(1)), 3), round(float(m_at.group(2)), 3)],
                    "rotation_deg": round(float(m_at.group(3) or 0.0), 2),
                    "pad_count": pad_count,
                }
            )

    seg_count = len(re.findall(r"\(segment\s+\(start\s+", pcb_text))
    via_count = len(re.findall(r"\(via\s+\(at\s+", pcb_text))
    zone_count = len(re.findall(r"\(zone\s+\(net\s+", pcb_text))

    return {
        "board_size_mm": board_mm,
        "net_count": len(nets),
        "nets": nets,
        "footprints": footprints,
        "segment_count": seg_count,
        "via_count": via_count,
        "zone_count": zone_count,
    }


def sync_from_kicad_pcb(project_root: Path) -> dict[str, Any]:
    """Pull manual KiCad PCB layout edits back into ``elec/block_diagram.yaml`` and ``specs/interfaces.yaml``."""
    pcb_path = project_root / "elec" / "kicad" / "main.kicad_pcb"
    if not pcb_path.exists():
        raise FileNotFoundError(f"No KiCad PCB file found at {pcb_path}")

    parsed = parse_kicad_pcb(pcb_path.read_text(encoding="utf-8"))
    doc = ensure_block_diagram(project_root)
    ecad = doc.get("ecad", {})
    blocks = ecad.get("blocks", [])

    fp_by_ref = {f["designator"]: f for f in parsed["footprints"] if f.get("designator")}
    moved_components: list[dict[str, Any]] = []

    for blk in blocks:
        ref = str(blk.get("designator", ""))
        fp = fp_by_ref.get(ref)
        if not fp:
            continue
        old_pos = [round(float(v), 3) for v in blk.get("pos_mm", [0.0, 0.0])]
        new_pos = fp["pos_mm"]
        old_rot = round(float(blk.get("rotation_deg", 0.0)), 2)
        new_rot = fp["rotation_deg"]
        if old_pos != new_pos or old_rot != new_rot:
            blk["pos_mm"] = new_pos
            blk["rotation_deg"] = new_rot
            moved_components.append(
                {
                    "designator": ref,
                    "from_mm": old_pos,
                    "to_mm": new_pos,
                    "rotation_deg": new_rot,
                }
            )

    if moved_components:
        dump_yaml_file(project_root / "elec" / "block_diagram.yaml", doc)

    board_changed = False
    if_path = project_root / "specs" / "interfaces.yaml"
    if parsed["board_size_mm"] and if_path.exists():
        if_doc = load_yaml_file(if_path)
        pcb_if = if_doc.setdefault("pcb", {})
        old_lx = float(pcb_if.get("length_x_mm", 44.0))
        old_ly = float(pcb_if.get("depth_y_mm", 38.0))
        new_lx, new_ly = parsed["board_size_mm"]
        if abs(old_lx - new_lx) > 0.05 or abs(old_ly - new_ly) > 0.05:
            pcb_if["length_x_mm"] = new_lx
            pcb_if["depth_y_mm"] = new_ly
            dump_yaml_file(if_path, if_doc)
            board_changed = True

    return {
        "synced": True,
        "pcb_path": str(pcb_path.relative_to(project_root)),
        "moved_components": moved_components,
        "board_size_changed": board_changed,
        "board_size_mm": parsed["board_size_mm"],
        "footprint_count": len(parsed["footprints"]),
        "segment_count": parsed["segment_count"],
        "via_count": parsed["via_count"],
    }
