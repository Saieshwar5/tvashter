"""3D Pinned Design Review Comments, Threaded Replies & Engineering Sign-Off Approvals."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_COMMENT_STATUSES = {"open", "resolved", "approved"}
VALID_COMMENT_CATEGORIES = {"review", "dfm", "thermal", "ecad", "mechanical", "approval"}


def _comments_file(project_root: Path) -> Path:
    path = project_root / ".tvashter" / "comments.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_raw(project_root: Path) -> list[dict[str, Any]]:
    path = _comments_file(project_root)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _save_raw(project_root: Path, rows: list[dict[str, Any]]) -> None:
    _comments_file(project_root).write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")


def list_comments(
    project_root: Path,
    *,
    part_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """List threaded 3D review comments, optionally filtered by part_id or status."""
    rows = _load_raw(project_root)
    out = rows
    if part_id:
        out = [r for r in out if r.get("part_id") == part_id]
    if status:
        out = [r for r in out if r.get("status") == status]
    return out


def create_comment(
    project_root: Path,
    *,
    body: str,
    author: str = "Engineer",
    part_id: str = "",
    point_mm: list[float] | None = None,
    category: str = "review",
) -> dict[str, Any]:
    """Create a new 3D pinned review comment thread."""
    clean_body = body.strip()
    if not clean_body:
        raise ValueError("Comment body cannot be empty")
    cat = category.strip().lower()
    if cat not in VALID_COMMENT_CATEGORIES:
        cat = "review"
    pt = [round(float(v), 2) for v in point_mm[:3]] if isinstance(point_mm, list) and len(point_mm) >= 3 else None

    rows = _load_raw(project_root)
    now = _now_iso()
    item = {
        "id": f"cmt_{secrets.token_hex(4)}",
        "part_id": part_id.strip(),
        "point_mm": pt,
        "author": (author or "Engineer").strip()[:48],
        "body": clean_body,
        "category": cat,
        "status": "open",
        "created_at": now,
        "updated_at": now,
        "signoff_by": None,
        "signoff_at": None,
        "replies": [],
    }
    rows.append(item)
    _save_raw(project_root, rows)
    return item


def add_comment_reply(
    project_root: Path,
    comment_id: str,
    *,
    body: str,
    author: str = "Engineer",
) -> dict[str, Any]:
    """Append a reply to an existing 3D review comment thread."""
    clean_body = body.strip()
    if not clean_body:
        raise ValueError("Reply body cannot be empty")
    rows = _load_raw(project_root)
    for item in rows:
        if item.get("id") == comment_id:
            now = _now_iso()
            reply = {
                "id": f"rep_{secrets.token_hex(3)}",
                "author": (author or "Engineer").strip()[:48],
                "body": clean_body,
                "created_at": now,
            }
            item.setdefault("replies", []).append(reply)
            item["updated_at"] = now
            _save_raw(project_root, rows)
            return item
    raise FileNotFoundError(f"Comment {comment_id!r} not found")


def update_comment_status(
    project_root: Path,
    comment_id: str,
    *,
    status: str,
    actor: str = "Lead Engineer",
    note: str = "",
) -> dict[str, Any]:
    """Transition a 3D comment thread to open, resolved, or approved (sign-off)."""
    st = status.strip().lower()
    if st not in VALID_COMMENT_STATUSES:
        raise ValueError(f"Invalid status {status!r}; expected one of {sorted(VALID_COMMENT_STATUSES)}")
    rows = _load_raw(project_root)
    for item in rows:
        if item.get("id") == comment_id:
            now = _now_iso()
            item["status"] = st
            item["updated_at"] = now
            if st in ("resolved", "approved"):
                item["signoff_by"] = (actor or "Lead Engineer").strip()[:48]
                item["signoff_at"] = now
            if note.strip():
                item.setdefault("replies", []).append(
                    {
                        "id": f"rep_{secrets.token_hex(3)}",
                        "author": (actor or "Lead Engineer").strip()[:48],
                        "body": f"[{st.upper()}] {note.strip()}",
                        "created_at": now,
                    }
                )
            _save_raw(project_root, rows)
            return item
    raise FileNotFoundError(f"Comment {comment_id!r} not found")


def get_review_signoff_summary(project_root: Path) -> dict[str, Any]:
    """Compute overall design-review sign-off status for release gating."""
    rows = _load_raw(project_root)
    open_count = sum(1 for r in rows if r.get("status") == "open")
    resolved_count = sum(1 for r in rows if r.get("status") == "resolved")
    approved_count = sum(1 for r in rows if r.get("status") == "approved")
    return {
        "total_threads": len(rows),
        "open_count": open_count,
        "resolved_count": resolved_count,
        "approved_count": approved_count,
        "ready_for_release": open_count == 0,
        "approvers": sorted({str(r["signoff_by"]) for r in rows if r.get("status") == "approved" and r.get("signoff_by")}),
    }
