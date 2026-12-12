"""2D Parametric Sketch & Geometric Constraint Solver (`specs/sketches.yaml`).

Supports engineering sketch constraints solved via nonlinear least squares (SciPy
Levenberg-Marquardt with damped Gauss-Newton pure-Python fallback):
  - ``fixed``         (p, x, y)
  - ``horizontal``    (p1, p2)        -> y1 == y2
  - ``vertical``      (p1, p2)        -> x1 == x2
  - ``distance``      (p1, p2, value) -> hypot(x2-x1, y2-y1) == value
  - ``coincident``    (p1, p2)        -> x1 == x2 and y1 == y2
  - ``parallel``      (p1, p2, p3, p4)-> cross((p2-p1), (p4-p3)) == 0
  - ``perpendicular`` (p1, p2, p3, p4)-> dot((p2-p1), (p4-p3)) == 0
  - ``equal_length``  (p1, p2, p3, p4)-> len(p1,p2) == len(p3,p4)
  - ``point_on_circle`` (p, center, radius)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from ..yaml_io import dump_yaml_file, load_yaml_file
from .csg_kernel import evaluate_bezier_spline


def _sketches_file(project_root: Path) -> Path:
    return project_root / "specs" / "sketches.yaml"


def list_sketches(project_root: Path) -> list[dict[str, Any]]:
    path = _sketches_file(project_root)
    if not path.exists():
        return []
    doc = load_yaml_file(path)
    items = doc.get("sketches", []) if isinstance(doc, dict) else []
    return [dict(s) for s in items if isinstance(s, dict)]


def save_sketch(project_root: Path, sketch: dict[str, Any]) -> dict[str, Any]:
    """Create or update a named 2D parametric sketch in ``specs/sketches.yaml``."""
    sketches = list_sketches(project_root)
    sid = str(sketch.get("id") or f"sketch_{len(sketches) + 1:03d}").strip()
    entry = dict(sketch)
    entry["id"] = sid
    entry.setdefault("name", sid)
    entry.setdefault("plane", "XY")
    entry.setdefault("z_mm", 0.0)
    entry.setdefault("points", [])
    entry.setdefault("constraints", [])
    entry.setdefault("closed", True)

    replaced = False
    for i, existing in enumerate(sketches):
        if existing.get("id") == sid:
            sketches[i] = entry
            replaced = True
            break
    if not replaced:
        sketches.append(entry)

    dump_yaml_file(_sketches_file(project_root), {"sketches": sketches})
    return entry


def get_sketch(project_root: Path, sketch_id: str) -> dict[str, Any] | None:
    for s in list_sketches(project_root):
        if s.get("id") == sketch_id:
            return s
    return None


def _residuals(vec: list[float], pt_idx: dict[str, int], constraints: list[dict[str, Any]]) -> list[float]:
    def xy(pid: str) -> tuple[float, float]:
        i = pt_idx[pid]
        return (vec[2 * i], vec[2 * i + 1])

    res: list[float] = []
    for c in constraints:
        kind = str(c.get("type", "")).lower()
        if kind == "fixed":
            x, y = xy(c["p"])
            res.append(10.0 * (x - float(c["x"])))
            res.append(10.0 * (y - float(c["y"])))
        elif kind == "horizontal":
            _, y1 = xy(c["p1"])
            _, y2 = xy(c["p2"])
            res.append(y2 - y1)
        elif kind == "vertical":
            x1, _ = xy(c["p1"])
            x2, _ = xy(c["p2"])
            res.append(x2 - x1)
        elif kind == "coincident":
            x1, y1 = xy(c["p1"])
            x2, y2 = xy(c["p2"])
            res.append(x2 - x1)
            res.append(y2 - y1)
        elif kind == "distance":
            x1, y1 = xy(c["p1"])
            x2, y2 = xy(c["p2"])
            d = math.hypot(x2 - x1, y2 - y1)
            res.append(d - float(c["value"]))
        elif kind == "parallel":
            x1, y1 = xy(c["p1"])
            x2, y2 = xy(c["p2"])
            x3, y3 = xy(c["p3"])
            x4, y4 = xy(c["p4"])
            u = (x2 - x1, y2 - y1)
            v = (x4 - x3, y4 - y3)
            norm = max(1e-6, math.hypot(*u) * math.hypot(*v))
            res.append(((u[0] * v[1] - u[1] * v[0]) / norm) * 10.0)
        elif kind == "perpendicular":
            x1, y1 = xy(c["p1"])
            x2, y2 = xy(c["p2"])
            x3, y3 = xy(c["p3"])
            x4, y4 = xy(c["p4"])
            u = (x2 - x1, y2 - y1)
            v = (x4 - x3, y4 - y3)
            norm = max(1e-6, math.hypot(*u) * math.hypot(*v))
            res.append(((u[0] * v[0] + u[1] * v[1]) / norm) * 10.0)
        elif kind == "equal_length":
            x1, y1 = xy(c["p1"])
            x2, y2 = xy(c["p2"])
            x3, y3 = xy(c["p3"])
            x4, y4 = xy(c["p4"])
            res.append(math.hypot(x2 - x1, y2 - y1) - math.hypot(x4 - x3, y4 - y3))
        elif kind == "point_on_circle":
            x, y = xy(c["p"])
            cx, cy = xy(c["center"])
            res.append(math.hypot(x - cx, y - cy) - float(c["radius"]))
    return res


def solve_sketch(sketch: dict[str, Any]) -> dict[str, Any]:
    """Solve 2D geometric constraints and return exact solved coordinates, DOF, and closed polygon."""
    points = list(sketch.get("points", []))
    constraints = list(sketch.get("constraints", []))

    # Add implicit fixed constraints for points marked fixed=True
    eff_constraints = list(constraints)
    pt_idx: dict[str, int] = {}
    x0: list[float] = []
    for idx, p in enumerate(points):
        pid = str(p["id"])
        pt_idx[pid] = idx
        px, py = float(p.get("x", 0.0)), float(p.get("y", 0.0))
        x0.extend([px, py])
        if p.get("fixed"):
            eff_constraints.append({"type": "fixed", "p": pid, "x": px, "y": py})

    if not points:
        return {"converged": True, "max_residual_mm": 0.0, "dof_remaining": 0, "points": [], "polygon_mm": []}

    n_vars = len(x0)
    if not eff_constraints:
        solved_vec = x0
        max_res = 0.0
        n_eqs = 0
        solver_name = "direct"
    else:
        n_eqs = len(_residuals(x0, pt_idx, eff_constraints))
        try:
            import numpy as np
            from scipy.optimize import least_squares

            def fn(v: Any) -> Any:
                return np.asarray(_residuals(v.tolist(), pt_idx, eff_constraints), dtype=float)

            opt = least_squares(fn, np.asarray(x0, dtype=float), method="lm" if n_eqs >= n_vars else "trf", ftol=1e-10, xtol=1e-10, gtol=1e-10, max_nfev=400)
            solved_vec = [float(v) for v in opt.x]
            final_r = _residuals(solved_vec, pt_idx, eff_constraints)
            max_res = max((abs(v) for v in final_r), default=0.0)
            solver_name = "scipy-least-squares"
        except ImportError:
            # Pure-Python damped coordinate gradient descent fallback
            solved_vec = list(x0)
            eps = 1e-5
            for _ in range(250):
                r0 = _residuals(solved_vec, pt_idx, eff_constraints)
                err0 = sum(v * v for v in r0)
                if err0 < 1e-10:
                    break
                grad = [0.0] * n_vars
                for j in range(n_vars):
                    solved_vec[j] += eps
                    r1 = _residuals(solved_vec, pt_idx, eff_constraints)
                    solved_vec[j] -= eps
                    grad[j] = (sum(v * v for v in r1) - err0) / eps
                gnorm = math.sqrt(sum(g * g for g in grad))
                if gnorm < 1e-10:
                    break
                step = min(0.5, err0 / (gnorm * gnorm + 1e-9))
                for j in range(n_vars):
                    solved_vec[j] -= step * grad[j]
            final_r = _residuals(solved_vec, pt_idx, eff_constraints)
            max_res = max((abs(v) for v in final_r), default=0.0)
            solver_name = "tvashter-gn-fallback"

    solved_points: list[dict[str, Any]] = []
    poly: list[tuple[float, float]] = []
    for idx, p in enumerate(points):
        sx = round(solved_vec[2 * idx], 4)
        sy = round(solved_vec[2 * idx + 1], 4)
        solved_points.append({**p, "x": sx, "y": sy})
        poly.append((sx, sy))

    if sketch.get("spline") and len(poly) >= 3:
        poly = evaluate_bezier_spline(poly, samples=int(sketch.get("spline_samples", 40)), closed=bool(sketch.get("closed", True)))

    dof_remaining = max(0, n_vars - n_eqs)
    return {
        "sketch_id": sketch.get("id", ""),
        "solver": solver_name,
        "converged": bool(max_res < 1e-2),
        "max_residual_mm": round(float(max_res), 6),
        "dof_remaining": int(dof_remaining),
        "constraint_count": len(eff_constraints),
        "points": solved_points,
        "polygon_mm": [[p[0], p[1]] for p in poly],
    }
