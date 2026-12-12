"""Atomic Workspace Undo / Redo Command Stack (`.tvashter/history/`).

Captures lightweight snapshots of all editable engineering source files (``specs/``,
``mech/``, and ``elec/block_diagram.yaml``) before mutations so users and agents can
safely step backwards (Ctrl+Z) and forwards (Ctrl+Y) across up to 50 design revisions.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_HISTORY_DEPTH = 50


def _history_dir(project_root: Path) -> Path:
    d = project_root / ".tvashter" / "history"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _state_file(project_root: Path) -> Path:
    return _history_dir(project_root) / "stack.json"


def _load_stack(project_root: Path) -> dict[str, Any]:
    path = _state_file(project_root)
    if not path.exists():
        return {"cursor": -1, "entries": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            return data
    except json.JSONDecodeError:
        pass
    return {"cursor": -1, "entries": []}


def _save_stack(project_root: Path, stack: dict[str, Any]) -> None:
    _state_file(project_root).write_text(json.dumps(stack, indent=2) + "\n", encoding="utf-8")


def _capture_files(project_root: Path, dest_dir: Path) -> None:
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for rel_dir in ("specs", "mech"):
        src = project_root / rel_dir
        if src.exists():
            shutil.copytree(src, dest_dir / rel_dir, dirs_exist_ok=True)
    bm = project_root / "elec" / "block_diagram.yaml"
    if bm.exists():
        (dest_dir / "elec").mkdir(parents=True, exist_ok=True)
        shutil.copy2(bm, dest_dir / "elec" / "block_diagram.yaml")


def _restore_files(project_root: Path, src_dir: Path) -> None:
    for rel_dir in ("specs", "mech"):
        target = project_root / rel_dir
        snap_sub = src_dir / rel_dir
        if snap_sub.exists():
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(snap_sub, target)
    bm_snap = src_dir / "elec" / "block_diagram.yaml"
    if bm_snap.exists():
        (project_root / "elec").mkdir(parents=True, exist_ok=True)
        shutil.copy2(bm_snap, project_root / "elec" / "block_diagram.yaml")


def record_history_point(project_root: Path, label: str = "Edit") -> dict[str, Any]:
    """Push the current workspace state onto the Undo stack (truncating any discarded redo tail)."""
    stack = _load_stack(project_root)
    entries: list[dict[str, Any]] = stack["entries"]
    cursor: int = int(stack["cursor"])

    # If user undid steps and then made a new edit, drop future redo branch
    if cursor < len(entries) - 1:
        for dropped in entries[cursor + 1 :]:
            dpath = _history_dir(project_root) / dropped["dir"]
            if dpath.exists():
                shutil.rmtree(dpath, ignore_errors=True)
        entries = entries[: cursor + 1]

    next_seq = (max((int(e.get("seq", 0)) for e in entries), default=0)) + 1
    rev_id = f"rev_{next_seq:04d}"
    rev_dir = _history_dir(project_root) / rev_id
    _capture_files(project_root, rev_dir)

    entry = {
        "id": rev_id,
        "seq": next_seq,
        "dir": rev_id,
        "label": label.strip() or "Design edit",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    entries.append(entry)

    # Prune oldest states past MAX_HISTORY_DEPTH
    while len(entries) > MAX_HISTORY_DEPTH:
        oldest = entries.pop(0)
        opath = _history_dir(project_root) / oldest["dir"]
        if opath.exists():
            shutil.rmtree(opath, ignore_errors=True)

    stack["entries"] = entries
    stack["cursor"] = len(entries) - 1
    _save_stack(project_root, stack)
    return entry


def ensure_baseline_history(project_root: Path, label: str = "Initial state") -> None:
    """Ensure at least one baseline revision exists before recording the first mutation."""
    stack = _load_stack(project_root)
    if not stack["entries"]:
        record_history_point(project_root, label=label)


def get_history_status(project_root: Path) -> dict[str, Any]:
    """Return Undo/Redo availability and compact revision timeline."""
    stack = _load_stack(project_root)
    entries = stack["entries"]
    cursor = int(stack["cursor"])
    return {
        "can_undo": cursor > 0,
        "can_redo": 0 <= cursor < len(entries) - 1,
        "cursor": cursor,
        "count": len(entries),
        "current": entries[cursor] if 0 <= cursor < len(entries) else None,
        "entries": [{"id": e["id"], "label": e["label"], "timestamp": e["timestamp"]} for e in entries[-20:]],
    }


def undo_workspace(project_root: Path) -> dict[str, Any]:
    """Step one revision backwards on the Undo stack and restore workspace files."""
    stack = _load_stack(project_root)
    entries = stack["entries"]
    cursor = int(stack["cursor"])
    if cursor <= 0 or not entries:
        raise ValueError("Nothing to undo.")
    new_cursor = cursor - 1
    target = entries[new_cursor]
    _restore_files(project_root, _history_dir(project_root) / target["dir"])
    stack["cursor"] = new_cursor
    _save_stack(project_root, stack)
    return {"restored": target, "history": get_history_status(project_root)}


def redo_workspace(project_root: Path) -> dict[str, Any]:
    """Step one revision forwards on the Redo stack and restore workspace files."""
    stack = _load_stack(project_root)
    entries = stack["entries"]
    cursor = int(stack["cursor"])
    if cursor < 0 or cursor >= len(entries) - 1:
        raise ValueError("Nothing to redo.")
    new_cursor = cursor + 1
    target = entries[new_cursor]
    _restore_files(project_root, _history_dir(project_root) / target["dir"])
    stack["cursor"] = new_cursor
    _save_stack(project_root, stack)
    return {"restored": target, "history": get_history_status(project_root)}
