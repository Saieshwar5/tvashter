"""Single-thread project chat history & visual Git-backed snapshot checkpoints."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .engine import build_assembly, export_assembly, render_views, verify_assembly


def _chat_path(project_root: Path) -> Path:
    d = project_root / ".tvashter"
    d.mkdir(parents=True, exist_ok=True)
    return d / "chat.json"


def _snapshots_dir(project_root: Path) -> Path:
    d = project_root / ".tvashter" / "snapshots"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_chat(project_root: Path) -> list[dict[str, Any]]:
    """Return the single continuous project chat history."""
    path = _chat_path(project_root)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def append_chat_message(
    project_root: Path,
    role: str,
    text: str,
    provider: str = "human",
    attachments: list[dict[str, Any]] | None = None,
    steps: list[dict[str, str]] | None = None,
    snapshot_id: str | None = None,
    effort: str = "",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append a structured message to the project's single continuous chat."""
    msgs = load_chat(project_root)
    msg = {
        "id": f"msg_{len(msgs) + 1:04d}",
        "role": role,  # "user" | "assistant" | "system"
        "provider": provider,
        "effort": effort,
        "text": text,
        "attachments": attachments or [],
        "steps": steps or [],
        "snapshot_id": snapshot_id,
        "metadata": metadata or {},
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    msgs.append(msg)
    _chat_path(project_root).write_text(json.dumps(msgs, indent=2) + "\n", encoding="utf-8")
    return msg


def _try_git_commit(project_root: Path, message: str) -> str:
    """Create a quiet Git checkpoint commit if project_root is already a Git repo."""
    if not (project_root / ".git").exists():
        return ""
    try:
        subprocess.run(["git", "add", "specs/", "mech/", "elec/", "lab/"], cwd=project_root, check=False, capture_output=True)
        res = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=project_root,
            text=True,
            capture_output=True,
            check=False,
        )
        if res.returncode == 0:
            rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=project_root, text=True, capture_output=True, check=False)
            return rev.stdout.strip()
    except OSError:
        pass
    return ""


def create_snapshot(project_root: Path, label: str = "Design checkpoint", provider: str = "human") -> dict[str, Any]:
    """Capture a full restorable visual & parametric snapshot of the current product."""
    snaps_root = _snapshots_dir(project_root)
    existing = sorted(p for p in snaps_root.iterdir() if p.is_dir() and p.name.startswith("snap_"))
    next_num = len(existing) + 1
    if existing:
        try:
            next_num = int(existing[-1].name.split("_")[1]) + 1
        except (IndexError, ValueError):
            pass

    snap_id = f"snap_{next_num:03d}"
    snap_dir = snaps_root / snap_id
    snap_dir.mkdir(parents=True, exist_ok=True)

    # Copy specs/ and mech/ for exact deterministic restore
    for folder in ("specs", "mech"):
        src = project_root / folder
        if src.exists():
            shutil.copytree(src, snap_dir / folder, dirs_exist_ok=True)

    assembly = build_assembly(project_root)
    export_assembly(assembly, project_root)
    report = verify_assembly(assembly, project_root)
    render_views(assembly, project_root, report=report, views=["iso", "cutaway"])

    for view_name in ("iso", "cutaway"):
        png = project_root / ".tvashter" / "renders" / f"{view_name}.png"
        if png.exists():
            shutil.copy2(png, snap_dir / f"{view_name}.png")

    git_sha = _try_git_commit(project_root, f"tvashter({snap_id}): {label}")

    meta = {
        "id": snap_id,
        "label": label,
        "provider": provider,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": git_sha,
        "passed": report.passed,
        "total_mass_g": assembly.total_mass_g,
        "outer_envelope_mm": assembly.outer_envelope_mm,
        "assembly": assembly.to_meta_dict(),
        "verification": report.to_dict(),
    }
    (snap_dir / "snapshot.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def list_snapshots(project_root: Path) -> list[dict[str, Any]]:
    """List saved snapshots in chronological order."""
    snaps_root = _snapshots_dir(project_root)
    items: list[dict[str, Any]] = []
    for snap_dir in sorted(snaps_root.glob("snap_*")):
        meta_path = snap_dir / "snapshot.json"
        if not meta_path.exists():
            continue
        try:
            items.append(json.loads(meta_path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue
    return items


def get_snapshot(project_root: Path, snap_id: str) -> dict[str, Any]:
    """Load one saved snapshot by ID."""
    meta_path = _snapshots_dir(project_root) / snap_id / "snapshot.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Snapshot {snap_id!r} not found.")
    return json.loads(meta_path.read_text(encoding="utf-8"))


def restore_snapshot(project_root: Path, snap_id: str) -> dict[str, Any]:
    """Restore ``specs/`` and ``mech/`` from a saved visual snapshot and rebuild."""
    snap_dir = _snapshots_dir(project_root) / snap_id
    if not snap_dir.exists():
        raise FileNotFoundError(f"Snapshot {snap_id!r} not found.")

    for folder in ("specs", "mech"):
        src = snap_dir / folder
        if src.exists():
            shutil.copytree(src, project_root / folder, dirs_exist_ok=True)

    assembly = build_assembly(project_root)
    exports = export_assembly(assembly, project_root)
    report = verify_assembly(assembly, project_root)
    renders = render_views(assembly, project_root, report=report)
    return {
        "restored_snapshot": snap_id,
        "exports": exports,
        "renders": renders,
        "verification": report.to_dict(),
        "assembly": assembly.to_meta_dict(),
    }


def compare_snapshots(project_root: Path, snap_a_id: str, snap_b_id: str | None = None) -> dict[str, Any]:
    """Compare an older snapshot against another snapshot or the live workspace for Side-by-Side 3D."""
    snap_a = get_snapshot(project_root, snap_a_id)
    if snap_b_id:
        snap_b = get_snapshot(project_root, snap_b_id)
        right_label = snap_b["id"]
        right_asm = snap_b["assembly"]
        right_ver = snap_b["verification"]
    else:
        asm = build_assembly(project_root)
        rep = verify_assembly(asm, project_root)
        right_label = "live"
        right_asm = asm.to_meta_dict()
        right_ver = rep.to_dict()

    mass_delta = round(float(right_asm["total_mass_g"]) - float(snap_a["assembly"]["total_mass_g"]), 2)
    env_a = snap_a["assembly"]["outer_envelope_mm"]
    env_b = right_asm["outer_envelope_mm"]

    return {
        "left": {
            "id": snap_a["id"],
            "label": snap_a["label"],
            "assembly": snap_a["assembly"],
            "verification": snap_a["verification"],
        },
        "right": {
            "id": right_label,
            "label": "Current Live Design" if right_label == "live" else right_label,
            "assembly": right_asm,
            "verification": right_ver,
        },
        "delta": {
            "mass_g": mass_delta,
            "length_x_mm": round(float(env_b["length_x"]) - float(env_a["length_x"]), 2),
            "depth_y_mm": round(float(env_b["depth_y"]) - float(env_a["depth_y"]), 2),
            "height_z_mm": round(float(env_b["height_z"]) - float(env_a["height_z"]), 2),
        },
    }
