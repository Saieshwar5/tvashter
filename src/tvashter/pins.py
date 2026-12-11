"""Human visual guidance pins (multi-angle numbered pins, pencil sketches, areas, ghost moves)."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .schema import SpatialPin


def _pins_dir(project_root: Path) -> Path:
    d = project_root / ".tvashter" / "pins"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_pins(project_root: Path, include_resolved: bool = False) -> list[dict[str, Any]]:
    """Return spatial guidance items sorted chronologically."""
    d = _pins_dir(project_root)
    pins: list[dict[str, Any]] = []
    for path in sorted(d.glob("pin_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not include_resolved and data.get("status") == "resolved":
            continue
        pins.append(data)
    return pins


def _save_sketch_data_url(d: Path, pin_id: str, data_url: str) -> str:
    """Decode a base64 PNG data URL into ``.tvashter/pins/<pin_id>_sketch.png``."""
    raw = data_url.strip()
    if "," in raw:
        raw = raw.split(",", 1)[1]
    blob = base64.b64decode(raw)
    out_path = d / f"{pin_id}_sketch.png"
    out_path.write_bytes(blob)
    return f".tvashter/pins/{pin_id}_sketch.png"


def create_pin(
    project_root: Path,
    part_id: str,
    note: str,
    point_mm: list[float] | None = None,
    semantic_tag: str = "",
    source_file: str = "mech/assembly.py",
    kind: str = "pin",
    camera_angle: dict[str, Any] | None = None,
    sketch_data_url: str = "",
    area_bounds_mm: list[list[float]] | None = None,
    move_target_mm: list[float] | None = None,
) -> dict[str, Any]:
    """Create and persist a numbered spatial pin, pencil sketch, area zone, or move ghost."""
    d = _pins_dir(project_root)
    existing = sorted(d.glob("pin_*.json"))
    next_num = 1
    if existing:
        try:
            next_num = int(existing[-1].stem.split("_")[1]) + 1
        except (IndexError, ValueError):
            next_num = len(existing) + 1

    pin_id = f"pin_{next_num:03d}"
    sketch_rel = ""
    if sketch_data_url:
        sketch_rel = _save_sketch_data_url(d, pin_id, sketch_data_url)

    pin = SpatialPin(
        id=pin_id,
        part_id=part_id,
        semantic_tag=semantic_tag or part_id,
        source_file=source_file,
        point_mm=point_mm if point_mm is not None else [0.0, 0.0, 0.0],
        note=note.strip(),
        status="open",
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        kind=kind,
        badge_number=next_num,
        camera_angle=camera_angle or {},
        sketch_image=sketch_rel,
        area_bounds_mm=area_bounds_mm,
        move_target_mm=move_target_mm,
    )
    payload = pin.to_dict()
    (d / f"{pin_id}.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def get_pin_sketch_path(project_root: Path, pin_id: str) -> Path:
    """Return path to a pin's attached PNG sketch image."""
    safe_id = Path(pin_id).name
    path = _pins_dir(project_root) / f"{safe_id}_sketch.png"
    if not path.exists():
        raise FileNotFoundError(f"Sketch image for {pin_id!r} not found.")
    return path


def resolve_pin(project_root: Path, pin_id: str, resolution_note: str = "") -> dict[str, Any]:
    """Mark an existing spatial pin as resolved."""
    path = _pins_dir(project_root) / f"{pin_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Spatial pin {pin_id!r} not found.")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["status"] = "resolved"
    data["resolved_note"] = resolution_note.strip()
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data
