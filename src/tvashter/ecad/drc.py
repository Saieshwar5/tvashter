"""Spatial Geometry PCB DRC (Design Rule Check) Engine for Tvashter ECAD.

Verifies real routed copper segments, vias, board outline, mounting holes, and differential pairs
against JLCPCB / IPC-2221 manufacturing rules:
  1. Minimum trace width (>= 0.127 mm / 5 mil)
  2. Foreign-net trace-to-trace copper clearance (>= 0.15 mm) on same layer
  3. Board-edge copper keepout (>= 0.30 mm)
  4. Mounting-hole drill clearance (>= 0.50 mm from 2.7 mm M2.5 hole edge)
  5. Via annular ring (>= 0.125 mm)
  6. USB 2.0 Differential pair length-matching skew (|L_DP - L_DN| <= 3.0 mm)
  7. Unrouted / ratsnest connectivity check
"""

from __future__ import annotations

import math
from typing import Any


def _point_to_seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _segments_intersect(a0: tuple[float, float], a1: tuple[float, float], b0: tuple[float, float], b1: tuple[float, float]) -> bool:
    def ccw(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    d1, d2 = ccw(a0, a1, b0), ccw(a0, a1, b1)
    d3, d4 = ccw(b0, b1, a0), ccw(b0, b1, a1)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return True
    return False


def segment_distance_mm(seg_a: dict[str, Any], seg_b: dict[str, Any]) -> float:
    """Exact center-to-center minimum Euclidean distance between two 2D copper trace segments."""
    a0 = (float(seg_a["start_mm"][0]), float(seg_a["start_mm"][1]))
    a1 = (float(seg_a["end_mm"][0]), float(seg_a["end_mm"][1]))
    b0 = (float(seg_b["start_mm"][0]), float(seg_b["start_mm"][1]))
    b1 = (float(seg_b["end_mm"][0]), float(seg_b["end_mm"][1]))
    if _segments_intersect(a0, a1, b0, b1):
        return 0.0
    return min(
        _point_to_seg_dist(a0[0], a0[1], b0[0], b0[1], b1[0], b1[1]),
        _point_to_seg_dist(a1[0], a1[1], b0[0], b0[1], b1[0], b1[1]),
        _point_to_seg_dist(b0[0], b0[1], a0[0], a0[1], a1[0], a1[1]),
        _point_to_seg_dist(b1[0], b1[1], a0[0], a0[1], a1[0], a1[1]),
    )


def run_spatial_drc(
    routed: dict[str, Any],
    *,
    min_trace_width_mm: float = 0.127,
    min_clearance_mm: float = 0.15,
    min_edge_clearance_mm: float = 0.30,
    min_hole_clearance_mm: float = 0.40,
    max_diff_skew_mm: float = 3.0,
) -> dict[str, Any]:
    """Run full spatial geometry DRC on an autorouted PCB layout."""
    pcb_lx, pcb_ly = (float(v) for v in routed.get("pcb_size_mm", [44.0, 38.0]))
    segments = list(routed.get("segments", []))
    vias = list(routed.get("vias", []))
    holes = [(3.5, 3.5), (pcb_lx - 3.5, 3.5), (3.5, pcb_ly - 3.5), (pcb_lx - 3.5, pcb_ly - 3.5)]
    hole_r = 1.35  # M2.5 mounting hole radius (2.7 mm drill)

    violations: list[dict[str, Any]] = []

    # 1. Min trace width, board edge clearance, and mounting hole clearance
    for idx, seg in enumerate(segments):
        w = float(seg.get("width_mm", 0.2))
        if w < min_trace_width_mm:
            violations.append({"rule": "min_trace_width", "severity": "error", "net": seg.get("net"), "detail": f"Trace width {w} mm < {min_trace_width_mm} mm"})
        for pt in (seg["start_mm"], seg["end_mm"]):
            x, y = float(pt[0]), float(pt[1])
            edge_gap = min(x, pcb_lx - x, y, pcb_ly - y) - w / 2.0
            if edge_gap < min_edge_clearance_mm:
                violations.append({"rule": "board_edge_clearance", "severity": "error", "net": seg.get("net"), "detail": f"Copper at ({x:.2f},{y:.2f}) is {edge_gap:.2f} mm from edge (< {min_edge_clearance_mm} mm)"})
        for hx, hy in holes:
            d_center = _point_to_seg_dist(hx, hy, seg["start_mm"][0], seg["start_mm"][1], seg["end_mm"][0], seg["end_mm"][1])
            gap = d_center - hole_r - w / 2.0
            if gap < min_hole_clearance_mm:
                violations.append({"rule": "mounting_hole_clearance", "severity": "error", "net": seg.get("net"), "detail": f"Net {seg.get('net')} seg #{idx} clearance {gap:.2f} mm to M2.5 hole"})

    # 2. Foreign-net same-layer trace-to-trace spatial clearance
    by_layer: dict[str, list[dict[str, Any]]] = {"F.Cu": [], "B.Cu": []}
    for seg in segments:
        by_layer.setdefault(str(seg.get("layer", "F.Cu")), []).append(seg)

    for layer, lsegs in by_layer.items():
        n = len(lsegs)
        for i in range(n):
            sa = lsegs[i]
            na = sa.get("net", "")
            wa = float(sa.get("width_mm", 0.2))
            for j in range(i + 1, n):
                sb = lsegs[j]
                nb = sb.get("net", "")
                if na == nb:
                    continue
                wb = float(sb.get("width_mm", 0.2))
                c_dist = segment_distance_mm(sa, sb)
                edge_gap = c_dist - 0.5 * (wa + wb)
                if edge_gap < min_clearance_mm - 1e-4:
                    violations.append(
                        {
                            "rule": "trace_to_trace_clearance",
                            "severity": "error",
                            "layer": layer,
                            "nets": [na, nb],
                            "gap_mm": round(edge_gap, 3),
                            "detail": f"{layer} clearance {edge_gap:.3f} mm between {na} and {nb} (< {min_clearance_mm} mm)",
                        }
                    )

    # 3. Via annular ring check
    for v in vias:
        annular = (float(v.get("size_mm", 0.6)) - float(v.get("drill_mm", 0.3))) / 2.0
        if annular < 0.125:
            violations.append({"rule": "via_annular_ring", "severity": "error", "net": v.get("net"), "detail": f"Via annular ring {annular:.3f} mm < 0.125 mm"})

    # 4. Differential pair length matching (USB_DP vs USB_DN)
    net_lengths: dict[str, float] = {}
    for seg in segments:
        nm = str(seg.get("net", ""))
        net_lengths[nm] = net_lengths.get(nm, 0.0) + math.hypot(seg["end_mm"][0] - seg["start_mm"][0], seg["end_mm"][1] - seg["start_mm"][1])
    diff_skew_mm: float | None = None
    if "USB_DP" in net_lengths and "USB_DN" in net_lengths:
        diff_skew_mm = round(abs(net_lengths["USB_DP"] - net_lengths["USB_DN"]), 3)
        if diff_skew_mm > max_diff_skew_mm:
            violations.append(
                {
                    "rule": "diff_pair_skew",
                    "severity": "warning",
                    "nets": ["USB_DP", "USB_DN"],
                    "skew_mm": diff_skew_mm,
                    "detail": f"USB D+/D- skew {diff_skew_mm:.2f} mm exceeds {max_diff_skew_mm} mm budget",
                }
            )

    # 5. Unrouted ratsnest check
    unrouted = list(routed.get("unrouted_nets", []))
    for un in unrouted:
        violations.append({"rule": "unrouted_ratsnest", "severity": "error", "net": un, "detail": f"Unrouted net: {un}"})

    error_count = sum(1 for v in violations if v["severity"] == "error")
    warn_count = sum(1 for v in violations if v["severity"] == "warning")
    return {
        "passed": error_count == 0,
        "error_count": error_count,
        "warning_count": warn_count,
        "segment_count": len(segments),
        "via_count": len(vias),
        "usb_diff_skew_mm": diff_skew_mm,
        "net_lengths_mm": {k: round(v, 2) for k, v in sorted(net_lengths.items())},
        "violations": violations[:50],
    }
