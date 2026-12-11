"""AI Org Scale Infrastructure: Per-Project Concurrency Locks, Token Rate Limiting & Milestone Webhooks."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from ..registry import get_studio_home, list_registered_projects


class ProjectConcurrencyManager:
    """Thread-safe per-project ``RLock`` registry enabling concurrent Org agents on distinct products."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._locks: dict[str, threading.RLock] = {}

    def _get_lock(self, project_root: Path) -> threading.RLock:
        key = str(project_root.resolve())
        with self._guard:
            lk = self._locks.get(key)
            if lk is None:
                lk = threading.RLock()
                self._locks[key] = lk
            return lk

    @contextmanager
    def project_lock(self, project_root: Path) -> Iterator[Path]:
        resolved = project_root.resolve()
        lk = self._get_lock(resolved)
        lk.acquire()
        try:
            yield resolved
        finally:
            lk.release()

    def resolve_project_root(
        self,
        project_id: str | None,
        *,
        default_root: Path,
        projects_base: Path,
    ) -> Path:
        """Resolve an optional per-request ``project_id`` (slug, name, or path) without mutating global state."""
        if not project_id or not str(project_id).strip():
            return default_root.resolve()

        raw = str(project_id).strip()
        # 1. Exact direct path
        cand_path = Path(raw)
        if cand_path.is_absolute() and (cand_path / "tvashter.yaml").exists():
            return cand_path.resolve()

        # 2. Direct subfolder under projects_base
        sub = (projects_base / raw).resolve()
        if (sub / "tvashter.yaml").exists():
            return sub

        # 3. Registered project by slug/folder name or project display name
        low = raw.lower()
        for entry in list_registered_projects():
            p = Path(entry.get("root") or entry.get("path") or "")
            if not (p / "tvashter.yaml").exists():
                continue
            if p.name.lower() == low or str(entry.get("name", "")).strip().lower() == low:
                return p.resolve()

        raise FileNotFoundError(f"Unknown project_id {project_id!r}. Create it first with tvashter_org_create_project.")


class TokenRateLimiter:
    """Thread-safe sliding-window per-token HTTP request rate limiter (returns retry-after seconds when exceeded)."""

    def __init__(self, max_per_minute: int | None = None) -> None:
        env_limit = int(os.environ.get("TVASHTER_MCP_RATE_LIMIT", "240"))
        self.max_per_minute = max_per_minute if max_per_minute is not None else env_limit
        self._guard = threading.Lock()
        self._windows: dict[str, deque[float]] = {}

    def check(self, token_id: str) -> tuple[bool, int]:
        """Return ``(allowed, retry_after_seconds)`` for ``token_id``."""
        if self.max_per_minute <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - 60.0
        with self._guard:
            q = self._windows.setdefault(token_id, deque())
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_per_minute:
                retry_after = max(1, int(math.ceil(60.0 - (now - q[0])))) if q else 1
                return False, retry_after
            q.append(now)
            return True, 0


import math  # noqa: E402


# ===================== MILESTONE GATE & JOB WEBHOOK NOTIFIER =====================

def _webhooks_path() -> Path:
    return get_studio_home() / "webhooks.json"


def list_webhooks() -> list[dict[str, Any]]:
    path = _webhooks_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def register_webhook(
    url: str,
    *,
    events: list[str] | None = None,
    secret: str = "",
    label: str = "",
) -> dict[str, Any]:
    """Subscribe an external AI Org / Slack / PagerDuty endpoint to Tvashter job & milestone events."""
    clean_url = url.strip()
    if not (clean_url.startswith("http://") or clean_url.startswith("https://")):
        raise ValueError("Webhook URL must start with http:// or https://")
    hooks = list_webhooks()
    wid = f"wh_{len(hooks) + 1:03d}"
    entry = {
        "id": wid,
        "url": clean_url,
        "label": label.strip() or wid,
        "events": list(events) if events else ["job.awaiting_approval", "job.completed", "job.failed"],
        "secret": secret,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    hooks.append(entry)
    _webhooks_path().write_text(json.dumps(hooks, indent=2) + "\n", encoding="utf-8")
    return {k: v for k, v in entry.items() if k != "secret"}


def delete_webhook(webhook_id: str) -> bool:
    hooks = list_webhooks()
    kept = [h for h in hooks if h.get("id") != webhook_id]
    if len(kept) == len(hooks):
        return False
    _webhooks_path().write_text(json.dumps(kept, indent=2) + "\n", encoding="utf-8")
    return True


def dispatch_webhook_event(event_type: str, payload: dict[str, Any], *, timeout: float = 3.0) -> list[dict[str, Any]]:
    """Send HMAC-SHA256 signed JSON webhook notifications to all matching subscribers."""
    hooks = list_webhooks()
    if not hooks:
        return []

    envelope = {
        "event": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "payload": payload,
    }
    raw_body = json.dumps(envelope).encode("utf-8")
    deliveries: list[dict[str, Any]] = []

    for h in hooks:
        subscribed = h.get("events") or []
        if "*" not in subscribed and event_type not in subscribed:
            continue
        headers = {
            "Content-Type": "application/json",
            "X-Tvashter-Event": event_type,
        }
        secret = str(h.get("secret", ""))
        if secret:
            sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
            headers["X-Tvashter-Signature"] = f"sha256={sig}"

        req = urllib.request.Request(h["url"], data=raw_body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                deliveries.append({"webhook_id": h["id"], "url": h["url"], "status": resp.status, "ok": True})
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            deliveries.append({"webhook_id": h["id"], "url": h["url"], "status": 0, "ok": False, "error": str(exc)})
    return deliveries
