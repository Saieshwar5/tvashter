"""Typed data structures for Tvashter product workspaces, geometry, and Hardware CI."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Box3D:
    """Axis-aligned 3D solid component positioned in millimeters.

    Coordinate convention:
      - X: length (left -X to right +X)
      - Y: depth (back -Y to front +Y)
      - Z: height (bottom 0 to top +Z)
    """

    part_id: str
    label: str
    category: str  # "enclosure" | "electronics" | "power" | "fastener" | "port"
    source_file: str
    semantic_tag: str
    center: tuple[float, float, float]
    size: tuple[float, float, float]
    color_hex: str
    density_g_cm3: float = 1.27  # PETG default
    mass_override_g: float | None = None
    cutaway_lift: bool = False
    locked_by_human: bool = False
    material_name: str = ""
    shape: str = "box"  # "box" | "rounded_box" | "cylinder" | "tube" | "cone" | "imported_mesh" | "csg_mesh"
    fillet_mm: float = 0.0
    wall_mm: float = 0.0
    top_radius_ratio: float = 1.0
    emboss_text: str = ""
    mesh_triangles: list[list[list[float]]] | None = None
    volume_override_mm3: float | None = None

    @property
    def bounds(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        cx, cy, cz = self.center
        sx, sy, sz = self.size
        return (
            (cx - sx / 2.0, cy - sy / 2.0, cz - sz / 2.0),
            (cx + sx / 2.0, cy + sy / 2.0, cz + sz / 2.0),
        )

    @property
    def volume_mm3(self) -> float:
        import math

        if self.volume_override_mm3 is not None:
            return max(0.0, float(self.volume_override_mm3))
        sx, sy, sz = max(0.0, self.size[0]), max(0.0, self.size[1]), max(0.0, self.size[2])
        if self.shape == "cylinder":
            rx, ry = sx / 2.0, sy / 2.0
            return math.pi * rx * ry * sz
        if self.shape == "tube":
            r_out = min(sx, sy) / 2.0
            r_in = max(0.0, r_out - max(self.wall_mm, 0.5))
            return math.pi * (r_out * r_out - r_in * r_in) * sz
        if self.shape == "cone":
            r1 = min(sx, sy) / 2.0
            r2 = max(0.0, r1 * self.top_radius_ratio)
            return (math.pi * sz / 3.0) * (r1 * r1 + r1 * r2 + r2 * r2)
        if self.shape == "rounded_box" and self.fillet_mm > 0.0:
            r = min(self.fillet_mm, sx / 2.0, sy / 2.0)
            corner_cut = (4.0 - math.pi) * r * r
            return max(0.0, (sx * sy - corner_cut) * sz)
        return sx * sy * sz

    @property
    def mass_g(self) -> float:
        if self.mass_override_g is not None:
            return round(self.mass_override_g, 2)
        # 1 cm^3 = 1000 mm^3
        return round((self.volume_mm3 / 1000.0) * self.density_g_cm3, 2)

    def to_meta_dict(self) -> dict[str, Any]:
        bmin, bmax = self.bounds
        return {
            "part_id": self.part_id,
            "label": self.label,
            "category": self.category,
            "source_file": self.source_file,
            "semantic_tag": self.semantic_tag,
            "shape": self.shape,
            "fillet_mm": round(self.fillet_mm, 3),
            "wall_mm": round(self.wall_mm, 3),
            "top_radius_ratio": round(self.top_radius_ratio, 3),
            "emboss_text": self.emboss_text,
            "center_mm": [round(v, 3) for v in self.center],
            "size_mm": [round(v, 3) for v in self.size],
            "bounds_min_mm": [round(v, 3) for v in bmin],
            "bounds_max_mm": [round(v, 3) for v in bmax],
            "volume_mm3": round(self.volume_mm3, 2),
            "mass_g": self.mass_g,
            "color_hex": self.color_hex,
            "material_name": self.material_name,
            "cutaway_lift": self.cutaway_lift,
            "locked_by_human": self.locked_by_human,
            "faces": [
                {"name": "top", "normal": [0, 0, 1], "center_mm": [round(self.center[0], 2), round(self.center[1], 2), round(bmax[2], 2)]},
                {"name": "bottom", "normal": [0, 0, -1], "center_mm": [round(self.center[0], 2), round(self.center[1], 2), round(bmin[2], 2)]},
                {"name": "left", "normal": [-1, 0, 0], "center_mm": [round(bmin[0], 2), round(self.center[1], 2), round(self.center[2], 2)]},
                {"name": "right", "normal": [1, 0, 0], "center_mm": [round(bmax[0], 2), round(self.center[1], 2), round(self.center[2], 2)]},
                {"name": "front", "normal": [0, 1, 0], "center_mm": [round(self.center[0], 2), round(bmax[1], 2), round(self.center[2], 2)]},
                {"name": "back", "normal": [0, -1, 0], "center_mm": [round(self.center[0], 2), round(bmin[1], 2), round(self.center[2], 2)]},
            ],
        }


@dataclass
class Assembly:
    """Compiled parametric 3D assembly of physical parts."""

    project_name: str
    backend: str
    parts: list[Box3D]
    params_snapshot: dict[str, Any]
    interfaces_snapshot: dict[str, Any]
    warnings: list[str] = field(default_factory=list)

    @property
    def total_mass_g(self) -> float:
        return round(sum(p.mass_g for p in self.parts), 2)

    @property
    def outer_envelope_mm(self) -> tuple[float, float, float]:
        if not self.parts:
            return (0.0, 0.0, 0.0)
        mins = [p.bounds[0] for p in self.parts]
        maxs = [p.bounds[1] for p in self.parts]
        lx = max(m[0] for m in maxs) - min(m[0] for m in mins)
        ly = max(m[1] for m in maxs) - min(m[1] for m in mins)
        lz = max(m[2] for m in maxs) - min(m[2] for m in mins)
        return (round(lx, 2), round(ly, 2), round(lz, 2))

    def get_part(self, part_id: str) -> Box3D | None:
        for p in self.parts:
            if p.part_id == part_id:
                return p
        return None

    def to_meta_dict(self) -> dict[str, Any]:
        lx, ly, lz = self.outer_envelope_mm
        return {
            "project_name": self.project_name,
            "backend": self.backend,
            "part_count": len(self.parts),
            "total_mass_g": self.total_mass_g,
            "outer_envelope_mm": {"length_x": lx, "depth_y": ly, "height_z": lz},
            "parts": [p.to_meta_dict() for p in self.parts],
            "warnings": list(self.warnings),
        }


@dataclass
class CheckResult:
    """Single deterministic Hardware CI check outcome."""

    name: str
    status: str  # "PASS" | "FAIL" | "WARN"
    summary: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VerificationReport:
    """Aggregated Hardware CI verification report."""

    passed: bool
    checks: list[CheckResult]
    colliding_part_ids: list[str] = field(default_factory=list)
    estimated_print_minutes: int = 0
    total_mass_g: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "pass_count": sum(1 for c in self.checks if c.status == "PASS"),
            "fail_count": sum(1 for c in self.checks if c.status == "FAIL"),
            "warn_count": sum(1 for c in self.checks if c.status == "WARN"),
            "colliding_part_ids": self.colliding_part_ids,
            "estimated_print_minutes": self.estimated_print_minutes,
            "total_mass_g": self.total_mass_g,
            "checks": [c.to_dict() for c in self.checks],
        }


@dataclass
class SpatialPin:
    """Human review guidance anchored to a 3D part, sketch, area, or ghost move."""

    id: str
    part_id: str
    semantic_tag: str
    source_file: str
    point_mm: list[float]
    note: str
    status: str = "open"  # "open" | "resolved"
    created_at: str = ""
    resolved_note: str = ""
    kind: str = "pin"  # "pin" | "sketch" | "area" | "move_ghost"
    badge_number: int = 1
    camera_angle: dict[str, Any] = field(default_factory=dict)
    sketch_image: str = ""
    area_bounds_mm: list[list[float]] | None = None
    move_target_mm: list[float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
