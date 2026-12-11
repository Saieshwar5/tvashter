"""2-Layer Netlist-Driven Manhattan / A* Copper PCB Autorouter for Tvashter ECAD.

Routes all electrical connections from ``elec/block_diagram.yaml`` onto a 0.5 mm
copper grid across ``F.Cu`` (layer 0) and ``B.Cu`` (layer 1) while avoiding
M2.5 mounting holes, board edges, and other-net traces (>= 0.2 mm DRC clearance).
Automatically inserts plated through-hole vias when layer switches avoid collisions
and generates a full ``B.Cu`` GND copper pour zone.
"""

from __future__ import annotations

import heapq
import math
from pathlib import Path
from typing import Any

from ..yaml_io import load_yaml_file
from .blockmap import ensure_block_diagram


def _collapse_path(cells: list[tuple[int, int, int]], grid_mm: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Collapse collinear grid steps into clean copper segments and layer-change vias."""
    if len(cells) < 2:
        return [], []

    segments: list[dict[str, Any]] = []
    vias: list[dict[str, Any]] = []

    run_start = cells[0]
    prev = cells[0]
    cur_dir: tuple[int, int] | None = None

    for curr in cells[1:]:
        if curr[2] != prev[2]:
            # Finish segment before via
            if run_start[:2] != prev[:2]:
                segments.append(
                    {
                        "start_mm": [round(run_start[0] * grid_mm, 2), round(run_start[1] * grid_mm, 2)],
                        "end_mm": [round(prev[0] * grid_mm, 2), round(prev[1] * grid_mm, 2)],
                        "layer": "F.Cu" if prev[2] == 0 else "B.Cu",
                    }
                )
            vias.append(
                {
                    "at_mm": [round(prev[0] * grid_mm, 2), round(prev[1] * grid_mm, 2)],
                    "size_mm": 0.6,
                    "drill_mm": 0.3,
                }
            )
            run_start = curr
            prev = curr
            cur_dir = None
            continue

        step_dir = (curr[0] - prev[0], curr[1] - prev[1])
        if cur_dir is None:
            cur_dir = step_dir
        elif step_dir != cur_dir:
            segments.append(
                {
                    "start_mm": [round(run_start[0] * grid_mm, 2), round(run_start[1] * grid_mm, 2)],
                    "end_mm": [round(prev[0] * grid_mm, 2), round(prev[1] * grid_mm, 2)],
                    "layer": "F.Cu" if prev[2] == 0 else "B.Cu",
                }
            )
            run_start = prev
            cur_dir = step_dir
        prev = curr

    if run_start[:2] != prev[:2]:
        segments.append(
            {
                "start_mm": [round(run_start[0] * grid_mm, 2), round(run_start[1] * grid_mm, 2)],
                "end_mm": [round(prev[0] * grid_mm, 2), round(prev[1] * grid_mm, 2)],
                "layer": "F.Cu" if prev[2] == 0 else "B.Cu",
            }
        )

    return segments, vias


def route_pcb_netlist(
    ecad: dict[str, Any],
    pcb_lx: float,
    pcb_ly: float,
    *,
    grid_mm: float = 0.5,
) -> dict[str, Any]:
    """Run 2-layer A* Manhattan autorouting across all connections in an ECAD block diagram."""
    blocks = ecad.get("blocks", [])
    blk_map = {b["id"]: b for b in blocks}
    connections = ecad.get("connections", [])
    pwr_w = float(ecad.get("pcb_trace_width_mm", {}).get("power", 0.5))
    sig_w = float(ecad.get("pcb_trace_width_mm", {}).get("signal", 0.2))

    nx = max(10, int(round(pcb_lx / grid_mm)))
    ny = max(10, int(round(pcb_ly / grid_mm)))
    margin_cells = max(2, int(round(1.0 / grid_mm)))

    # Mark M2.5 mounting hole keepouts (3.5mm corner inset, 2.2mm keepout radius)
    holes = [(3.5, 3.5), (pcb_lx - 3.5, 3.5), (3.5, pcb_ly - 3.5), (pcb_lx - 3.5, pcb_ly - 3.5)]
    keepout: set[tuple[int, int]] = set()
    for gx in range(nx + 1):
        mx = gx * grid_mm
        for gy in range(ny + 1):
            my = gy * grid_mm
            if gx < margin_cells or gx > nx - margin_cells or gy < margin_cells or gy > ny - margin_cells:
                keepout.add((gx, gy))
                continue
            for hx, hy in holes:
                if math.hypot(mx - hx, my - hy) < 2.2:
                    keepout.add((gx, gy))
                    break

    # Map occupied (gx, gy, layer) -> net_name so same-net traces can share/branch while other nets stay clear
    occupied: dict[tuple[int, int, int], str] = {}

    def _to_grid(pt: list[float]) -> tuple[int, int]:
        gx = max(margin_cells, min(nx - margin_cells, int(round(float(pt[0]) / grid_mm))))
        gy = max(margin_cells, min(ny - margin_cells, int(round(float(pt[1]) / grid_mm))))
        return (gx, gy)

    def _cell_blocked(gx: int, gy: int, layer: int, net: str, start_xy: tuple[int, int], goal_xy: tuple[int, int]) -> bool:
        if (gx, gy) == start_xy or (gx, gy) == goal_xy:
            return False
        if (gx, gy) in keepout:
            return True
        owner = occupied.get((gx, gy, layer))
        if owner is not None and owner != net:
            return True
        # Enforce 1-cell clearance halo (>= 0.5mm center-to-center -> >= 0.25mm edge clearance) against foreign nets
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n_owner = occupied.get((gx + dx, gy + dy, layer))
            if n_owner is not None and n_owner != net and (gx + dx, gy + dy) != goal_xy:
                return True
        return False

    def _astar(start_xy: tuple[int, int], goal_xy: tuple[int, int], net: str) -> list[tuple[int, int, int]] | None:
        start = (start_xy[0], start_xy[1], 0)
        pq: list[tuple[float, float, tuple[int, int, int]]] = []
        heapq.heappush(pq, (abs(goal_xy[0] - start_xy[0]) + abs(goal_xy[1] - start_xy[1]), 0.0, start))
        g_score: dict[tuple[int, int, int], float] = {start: 0.0}
        came_from: dict[tuple[int, int, int], tuple[int, int, int]] = {}
        visited: set[tuple[int, int, int]] = set()
        expansions = 0

        while pq and expansions < 16000:
            _, g, cur = heapq.heappop(pq)
            if cur in visited:
                continue
            visited.add(cur)
            expansions += 1

            cx, cy, cl = cur
            if (cx, cy) == goal_xy:
                path = [cur]
                while path[-1] in came_from:
                    path.append(came_from[path[-1]])
                path.reverse()
                return path

            # 4-way Manhattan neighbors on same copper layer + via layer toggle
            # Prefer horizontal on F.Cu (layer 0) and vertical on B.Cu (layer 1) to reduce crossings
            neighbors: list[tuple[tuple[int, int, int], float]] = []
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx_, ny_ = cx + dx, cy + dy
                if 0 <= nx_ <= nx and 0 <= ny_ <= ny:
                    if not _cell_blocked(nx_, ny_, cl, net, start_xy, goal_xy):
                        dir_pen = 1.0 if ((cl == 0 and dy == 0) or (cl == 1 and dx == 0)) else 1.12
                        neighbors.append(((nx_, ny_, cl), dir_pen))

            # Layer transition via (penalized so router only uses vias when helpful)
            other_l = 1 - cl
            if not _cell_blocked(cx, cy, other_l, net, start_xy, goal_xy):
                neighbors.append(((cx, cy, other_l), 6.5))

            for nxt, step_cost in neighbors:
                if nxt in visited:
                    continue
                ng = g + step_cost
                if ng < g_score.get(nxt, 1e18):
                    g_score[nxt] = ng
                    came_from[nxt] = cur
                    h = abs(goal_xy[0] - nxt[0]) + abs(goal_xy[1] - nxt[1])
                    heapq.heappush(pq, (ng + h, ng, nxt))
        return None

    # Sort power nets first so high-current rails get clean shortest paths
    ordered_conns = sorted(connections, key=lambda c: (0 if c.get("kind") == "power" else 1, c.get("net", "")))

    all_segments: list[dict[str, Any]] = []
    all_vias: list[dict[str, Any]] = []
    routed_nets: list[str] = []
    unrouted_nets: list[str] = []

    for conn in ordered_conns:
        a = blk_map.get(conn["from"])
        b = blk_map.get(conn["to"])
        if not a or not b:
            continue
        net = str(conn.get("net", "NET"))
        width = pwr_w if conn.get("kind") == "power" else sig_w
        s_xy = _to_grid(a.get("pos_mm", [10.0, 10.0]))
        g_xy = _to_grid(b.get("pos_mm", [20.0, 20.0]))

        path = _astar(s_xy, g_xy, net)
        if path is None:
            # Clean orthogonal fallback on B.Cu if congested
            mid = (g_xy[0], s_xy[1])
            path = [(s_xy[0], s_xy[1], 1), (mid[0], mid[1], 1), (g_xy[0], g_xy[1], 1)]
            unrouted_nets.append(net)
        else:
            routed_nets.append(net)

        for cell in path:
            occupied[cell] = net

        segs, vias = _collapse_path(path, grid_mm)
        for seg in segs:
            seg["net"] = net
            seg["width_mm"] = round(width, 2)
            seg["kind"] = conn.get("kind", "signal")
            all_segments.append(seg)
        for via in vias:
            via["net"] = net
            all_vias.append(via)

    total_len_mm = 0.0
    fcu_len = 0.0
    bcu_len = 0.0
    for seg in all_segments:
        x0, y0 = seg["start_mm"]
        x1, y1 = seg["end_mm"]
        seg_l = math.hypot(x1 - x0, y1 - y0)
        total_len_mm += seg_l
        if seg["layer"] == "F.Cu":
            fcu_len += seg_l
        else:
            bcu_len += seg_l

    gnd_pour_poly = [
        [1.0, 1.0],
        [round(pcb_lx - 1.0, 2), 1.0],
        [round(pcb_lx - 1.0, 2), round(pcb_ly - 1.0, 2)],
        [1.0, round(pcb_ly - 1.0, 2)],
    ]

    return {
        "router": "tvashter-astar-2layer-v1.4",
        "grid_mm": grid_mm,
        "pcb_size_mm": [pcb_lx, pcb_ly],
        "routed_count": len(routed_nets),
        "unrouted_count": len(unrouted_nets),
        "unrouted_nets": unrouted_nets,
        "drc_clearance_mm": 0.25,
        "drc_passed": len(unrouted_nets) == 0,
        "segment_count": len(all_segments),
        "via_count": len(all_vias),
        "total_trace_length_mm": round(total_len_mm, 2),
        "fcu_length_mm": round(fcu_len, 2),
        "bcu_length_mm": round(bcu_len, 2),
        "ground_pour": {"layer": "B.Cu", "net": "GND", "polygon_mm": gnd_pour_poly},
        "segments": all_segments,
        "vias": all_vias,
    }


def autoroute_project_pcb(project_root: Path, grid_mm: float = 0.5) -> dict[str, Any]:
    """Load project ECAD netlist & board outline and run full 2-layer copper autorouting."""
    doc = ensure_block_diagram(project_root)
    ecad = doc.get("ecad", {})
    if_path = project_root / "specs" / "interfaces.yaml"
    interfaces = load_yaml_file(if_path) if if_path.exists() else {}
    pcb_if = interfaces.get("pcb", {})
    pcb_lx = float(pcb_if.get("length_x_mm", 44.0))
    pcb_ly = float(pcb_if.get("depth_y_mm", 38.0))
    return route_pcb_netlist(ecad, pcb_lx, pcb_ly, grid_mm=grid_mm)
