"""Real-Time Multi-User Collaboration Hub (WebSocket Presence, 3D Cursors & Optimistic Revision Locking)."""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import WebSocket

_PEER_COLORS = [
    "#f97316",
    "#38bdf8",
    "#a855f7",
    "#22c55e",
    "#ec4899",
    "#eab308",
    "#14b8a6",
    "#6366f1",
]


@dataclass
class PeerSession:
    client_id: str
    user_name: str
    color: str
    websocket: WebSocket
    selected_part_id: str | None = None
    cursor_3d_mm: list[float] | None = None
    mode: str = "select"
    joined_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "client_id": self.client_id,
            "user_name": self.user_name,
            "color": self.color,
            "selected_part_id": self.selected_part_id,
            "cursor_3d_mm": self.cursor_3d_mm,
            "mode": self.mode,
            "joined_at": self.joined_at,
        }


class CollabHub:
    """Manages per-project live collaboration rooms, peer presence, and optimistic revision numbers."""

    def __init__(self) -> None:
        self._rooms: dict[str, dict[str, PeerSession]] = {}
        self._revisions: dict[str, int] = {}
        self._color_idx: int = 0
        self._lock = asyncio.Lock()

    @staticmethod
    def project_key(project_root: Path) -> str:
        return str(project_root.resolve())

    def get_revision(self, project_root: Path) -> int:
        return self._revisions.get(self.project_key(project_root), 1)

    def bump_revision(self, project_root: Path) -> int:
        key = self.project_key(project_root)
        new_rev = self._revisions.get(key, 1) + 1
        self._revisions[key] = new_rev
        return new_rev

    def check_optimistic_lock(self, project_root: Path, expected_rev: int | None) -> dict[str, Any]:
        current = self.get_revision(project_root)
        if expected_rev is not None and int(expected_rev) != current:
            return {
                "ok": False,
                "conflict": True,
                "expected_rev": int(expected_rev),
                "current_rev": current,
                "message": f"Stale revision {expected_rev}; workspace is already at rev {current}. Refresh before applying.",
            }
        return {"ok": True, "conflict": False, "current_rev": current}

    def list_peers(self, project_root: Path) -> list[dict[str, Any]]:
        room = self._rooms.get(self.project_key(project_root), {})
        return [p.to_public_dict() for p in room.values()]

    def active_connection_count(self) -> int:
        return sum(len(room) for room in self._rooms.values())

    async def join(self, project_root: Path, websocket: WebSocket, user_name: str = "Engineer") -> PeerSession:
        await websocket.accept()
        key = self.project_key(project_root)
        async with self._lock:
            room = self._rooms.setdefault(key, {})
            self._revisions.setdefault(key, 1)
            color = _PEER_COLORS[self._color_idx % len(_PEER_COLORS)]
            self._color_idx += 1
            cid = f"peer_{secrets.token_hex(4)}"
            clean_name = (user_name or "Engineer").strip()[:32] or "Engineer"
            peer = PeerSession(client_id=cid, user_name=clean_name, color=color, websocket=websocket)
            room[cid] = peer

        await self._send_safe(
            peer,
            {
                "type": "welcome",
                "client_id": peer.client_id,
                "color": peer.color,
                "revision": self.get_revision(project_root),
                "peers": self.list_peers(project_root),
            },
        )
        await self.broadcast(
            project_root,
            {
                "type": "presence_update",
                "event": "joined",
                "actor": peer.to_public_dict(),
                "revision": self.get_revision(project_root),
                "peers": self.list_peers(project_root),
            },
            exclude_client_id=peer.client_id,
        )
        return peer

    async def leave(self, project_root: Path, client_id: str) -> None:
        key = self.project_key(project_root)
        removed: PeerSession | None = None
        async with self._lock:
            room = self._rooms.get(key)
            if room and client_id in room:
                removed = room.pop(client_id)
                if not room:
                    self._rooms.pop(key, None)
        if removed is not None:
            await self.broadcast(
                project_root,
                {
                    "type": "presence_update",
                    "event": "left",
                    "actor": removed.to_public_dict(),
                    "revision": self.get_revision(project_root),
                    "peers": self.list_peers(project_root),
                },
            )

    async def handle_message(self, project_root: Path, peer: PeerSession, payload: dict[str, Any]) -> None:
        msg_type = str(payload.get("type", "")).strip()
        if msg_type == "select_part":
            peer.selected_part_id = payload.get("part_id")
            await self.broadcast(
                project_root,
                {
                    "type": "selection_changed",
                    "client_id": peer.client_id,
                    "user_name": peer.user_name,
                    "color": peer.color,
                    "part_id": peer.selected_part_id,
                    "peers": self.list_peers(project_root),
                },
            )
        elif msg_type == "cursor":
            pt = payload.get("point_mm")
            if isinstance(pt, list) and len(pt) == 3:
                peer.cursor_3d_mm = [round(float(v), 2) for v in pt]
            await self.broadcast(
                project_root,
                {
                    "type": "cursor_move",
                    "client_id": peer.client_id,
                    "user_name": peer.user_name,
                    "color": peer.color,
                    "point_mm": peer.cursor_3d_mm,
                },
                exclude_client_id=peer.client_id,
            )
        elif msg_type == "propose_edit":
            expected = payload.get("expected_rev")
            check = self.check_optimistic_lock(project_root, expected)
            if not check["ok"]:
                await self._send_safe(
                    peer,
                    {
                        "type": "edit_rejected",
                        "reason": check["message"],
                        "expected_rev": expected,
                        "current_rev": check["current_rev"],
                    },
                )
                return
            new_rev = self.bump_revision(project_root)
            await self.broadcast(
                project_root,
                {
                    "type": "edit_committed",
                    "client_id": peer.client_id,
                    "user_name": peer.user_name,
                    "revision": new_rev,
                    "change": payload.get("change", {}),
                },
            )
        elif msg_type == "ping":
            await self._send_safe(peer, {"type": "pong", "revision": self.get_revision(project_root)})

    async def broadcast(
        self,
        project_root: Path,
        event: dict[str, Any],
        *,
        exclude_client_id: str | None = None,
    ) -> None:
        key = self.project_key(project_root)
        peers = list(self._rooms.get(key, {}).values())
        dead: list[str] = []
        for p in peers:
            if exclude_client_id and p.client_id == exclude_client_id:
                continue
            ok = await self._send_safe(p, event)
            if not ok:
                dead.append(p.client_id)
        if dead:
            async with self._lock:
                room = self._rooms.get(key, {})
                for cid in dead:
                    room.pop(cid, None)

    @staticmethod
    async def _send_safe(peer: PeerSession, data: dict[str, Any]) -> bool:
        try:
            await peer.websocket.send_json(data)
            return True
        except Exception:
            return False
