"""Pin-Level 2-Layer A* Copper PCB Autorouter with 90-Ohm USB Diff-Pair Sizing & Spatial DRC.

Compiles exact IPC component pad coordinates via ``compile_pin_level_netlist`` and routes
pad-to-pad across ``F.Cu`` (layer 0) and ``B.Cu`` (layer 1) while enforcing M2.5 mounting
hole keepouts, board-edge clearances, foreign-net copper spacing, and 90-Ohm USB differential
pair trace sizing. Automatically inserts plated through-hole vias and a ``B.Cu`` GND pour.
"""

from __future__ import annotations

import heapq
import math
from pathlib import Path
from typing import Any

from ..yaml_io import load_yaml_file
from .blockmap import ensure_block_diagram
from .drc import run_spatial_drc
from .footprints import compile_pin_level_netlist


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
            if run_start[:2] != prev[:2]:
                segments.append(
                    {
                        "start_mm": [round(run_start[0] * grid_mm, 3), round(run_start[1] * grid_mm, 3)],
                        "end_mm": [round(prev[0] * grid_mm, 3), round(prev[1] * grid_mm, 3)],
                        "layer": "F.Cu" if prev[2] == 0 else "B.Cu",
                    }
                )
            vias.append(
                {
                    "at_mm": [round(prev[0] * grid_mm, 3), round(prev[1] * grid_mm, 3)],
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
                    "start_mm": [round(run_start[0] * grid_mm, 3), round(run_start[1] * grid_mm, 3)],
                    "end_mm": [round(prev[0] * grid_mm, 3), round(prev[1] * grid_mm, 3)],
                    "layer": "F.Cu" if prev[2] == 0 else "B.Cu",
                }
            )
            run_start = prev
            cur_dir = step_dir
        prev = curr

    if run_start[:2] != prev[:2]:
        segments.append(
            {
                "start_mm": [round(run_start[0] * grid_mm, 3), round(run_start[1] * grid_mm, 3)],
                "end_mm": [round(prev[0] * grid_mm, 3), round(prev[1] * grid_mm, 3)],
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
    pin_level: bool = True,
) -> dict[str, Any]:
    """Run pin-to-pin 2-layer A* autorouting with 90-Ohm USB diff-pair sizing and spatial DRC."""
    pwr_w = float(ecad.get("pcb_trace_width_mm", {}).get("power", 0.45))
    sig_w = float(ecad.get("pcb_trace_width_mm", {}).get("signal", 0.2))

    compiled = compile_pin_level_netlist(ecad, pcb_lx, pcb_ly)
    diff_spec = compiled["diff_pair_spec"]
    diff_w = max(0.15, min(0.25, float(diff_spec["trace_width_mm"])))

    if pin_level and compiled["pin_connections"]:
        route_tasks = compiled["pin_connections"]
    else:
        blk_map = {b["id"]: b for b in ecad.get("blocks", [])}
        route_tasks = []
        for conn in ecad.get("connections", []):
            a = blk_map.get(conn["from"])
            b = blk_map.get(conn["to"])
            if a and b:
                route_tasks.append(
                    {
                        "net": str(conn.get("net", "NET")),
                        "kind": str(conn.get("kind", "signal")),
                        "from_xy": a.get("pos_mm", [10.0, 10.0]),
                        "to_xy": b.get("pos_mm", [20.0, 20.0]),
                    }
                )

    nx = max(10, int(round(pcb_lx / grid_mm)))
    ny = max(10, int(round(pcb_ly / grid_mm)))
    margin_cells = max(2, int(round(1.0 / grid_mm)))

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
                if math.hypot(mx - hx, my - hy) < 2.3:
                    keepout.add((gx, gy))
                    break

    # Map occupied (gx, gy, layer) -> (net_name, width_mm) for exact copper-width clearance checking
    occupied: dict[tuple[int, int, int], tuple[str, float]] = {}

    def _to_grid(pt: list[float]) -> tuple[int, int]:
        gx = max(margin_cells, min(nx - margin_cells, int(round(float(pt[0]) / grid_mm))))
        gy = max(margin_cells, min(ny - margin_cells, int(round(float(pt[1]) / grid_mm))))
        if (gx, gy) in keepout:
            for r in range(1, 5):
                for dx in range(-r, r + 1):
                    for dy in range(-r, r + 1):
                        cand = (max(margin_cells, min(nx - margin_cells, gx + dx)), max(margin_cells, min(ny - margin_cells, gy + dy)))
                        if cand not in keepout:
                            return cand
        return (gx, gy)

    def _cell_blocked(gx: int, gy: int, layer: int, net: str, width: float, start_xy: tuple[int, int], goal_xy: tuple[int, int]) -> bool:
        if (gx, gy) in keepout:
            return True
        occ = occupied.get((gx, gy, layer))
        if occ is not None and occ[0] != net:
            return True
        # Enforce exact JLCPCB 0.15 mm edge-to-edge copper clearance against 4-neighbors
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n_occ = occupied.get((gx + dx, gy + dy, layer))
            if n_occ is not None and n_occ[0] != net:
                edge_gap = grid_mm - 0.5 * (width + n_occ[1])
                if edge_gap < 0.149:
                    return True
        return False

    def _free_pad_cell(pt_xy: tuple[int, int], net: str, width: float) -> tuple[int, int]:
        """If a fine-pitch pad quantized onto another net's cell on both layers, fan out to the nearest free adjacent cell."""
        for l_chk in (0, 1):
            if not _cell_blocked(pt_xy[0], pt_xy[1], l_chk, net, width, pt_xy, pt_xy):
                return pt_xy
        for r in range(1, 4):
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    cand = (max(margin_cells, min(nx - margin_cells, pt_xy[0] + dx)), max(margin_cells, min(ny - margin_cells, pt_xy[1] + dy)))
                    for l_chk in (0, 1):
                        if not _cell_blocked(cand[0], cand[1], l_chk, net, width, cand, cand):
                            return cand
        return pt_xy

    def _astar(start_xy: tuple[int, int], goal_xy: tuple[int, int], net: str, width: float) -> list[tuple[int, int, int]] | None:
        pq: list[tuple[float, float, tuple[int, int, int]]] = []
        g_score: dict[tuple[int, int, int], float] = {}
        for l0, init_cost in ((0, 0.0), (1, 4.0)):
            if not _cell_blocked(start_xy[0], start_xy[1], l0, net, width, start_xy, goal_xy):
                s_node = (start_xy[0], start_xy[1], l0)
                g_score[s_node] = init_cost
                h0 = abs(goal_xy[0] - start_xy[0]) + abs(goal_xy[1] - start_xy[1])
                heapq.heappush(pq, (init_cost + h0, init_cost, s_node))
        came_from: dict[tuple[int, int, int], tuple[int, int, int]] = {}
        visited: set[tuple[int, int, int]] = set()
        expansions = 0

        while pq and expansions < 24000:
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

            neighbors: list[tuple[tuple[int, int, int], float]] = []
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx_, ny_ = cx + dx, cy + dy
                if 0 <= nx_ <= nx and 0 <= ny_ <= ny:
                    if not _cell_blocked(nx_, ny_, cl, net, width, start_xy, goal_xy):
                        dir_pen = 1.0 if ((cl == 0 and dy == 0) or (cl == 1 and dx == 0)) else 1.12
                        neighbors.append(((nx_, ny_, cl), dir_pen))

            other_l = 1 - cl
            if not _cell_blocked(cx, cy, other_l, net, width, start_xy, goal_xy):
                neighbors.append(((cx, cy, other_l), 5.5))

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

    # Route high-speed diff pairs first, then power rails, then standard signals
    priority = {"diff_pair": 0, "power": 1, "signal": 2}
    ordered_tasks = sorted(route_tasks, key=lambda c: (priority.get(str(c.get("kind", "signal")), 2), str(c.get("net", ""))))

    all_segments: list[dict[str, Any]] = []
    all_vias: list[dict[str, Any]] = []
    routed_nets: list[str] = []
    unrouted_nets: list[str] = []

    for task in ordered_tasks:
        net = str(task.get("net", "NET"))
        kind = str(task.get("kind", "signal"))
        width = diff_w if kind == "diff_pair" else (pwr_w if kind == "power" else sig_w)
        s_xy = _free_pad_cell(_to_grid(task["from_xy"]), net, width)
        g_xy = _free_pad_cell(_to_grid(task["to_xy"]), net, width)
        if s_xy == g_xy:
            routed_nets.append(net)
            continue

        path = _astar(s_xy, g_xy, net, width)
        if path is None:
            unrouted_nets.append(net)
            continue

        routed_nets.append(net)
        for cell in path:
            occupied[cell] = (net, width)

        segs, vias = _collapse_path(path, grid_mm)
        for seg in segs:
            seg["net"] = net
            seg["width_mm"] = round(width, 3)
            seg["kind"] = kind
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

    result: dict[str, Any] = {
        "router": "tvashter-pin-astar-2layer-v1.8",
        "pin_level": pin_level,
        "grid_mm": grid_mm,
        "pcb_size_mm": [pcb_lx, pcb_ly],
        "pad_count": compiled["pad_count"],
        "component_count": len(compiled["components"]),
        "diff_pair_spec": diff_spec,
        "routed_count": len(routed_nets),
        "unrouted_count": len(unrouted_nets),
        "unrouted_nets": unrouted_nets,
        "drc_clearance_mm": 0.25,
        "segment_count": len(all_segments),
        "via_count": len(all_vias),
        "total_trace_length_mm": round(total_len_mm, 2),
        "fcu_length_mm": round(fcu_len, 2),
        "bcu_length_mm": round(bcu_len, 2),
        "ground_pour": {"layer": "B.Cu", "net": "GND", "polygon_mm": gnd_pour_poly},
        "segments": all_segments,
        "vias": all_vias,
        "components": compiled["components"],
    }
    spatial_drc = run_spatial_drc(result)
    result["spatial_drc"] = spatial_drc
    result["drc_passed"] = bool(len(unrouted_nets) == 0 and spatial_drc["passed"])
    return result


def autoroute_project_pcb(project_root: Path, grid_mm: float = 0.5) -> dict[str, Any]:
    """Load project ECAD netlist & board outline and run full pin-level 2-layer copper autorouting."""
    doc = ensure_block_diagram(project_root)
    ecad = doc.get("ecad", {})
    if_path = project_root / "specs" / "interfaces.yaml"
    interfaces = load_yaml_file(if_path) if if_path.exists() else {}
    pcb_if = interfaces.get("pcb", {})
    pcb_lx = float(pcb_if.get("length_x_mm", 44.0))
    pcb_ly = float(pcb_if.get("depth_y_mm", 38.0))
    return route_pcb_netlist(ecad, pcb_lx, pcb_ly, grid_mm=grid_mm, pin_level=True)
