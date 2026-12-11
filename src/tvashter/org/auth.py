"""Scoped API Token Manager (`read_only`, `builder`, `admin`) with SHA-256 hashing & audit logs."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..registry import get_studio_home

SCOPES = ("read_only", "builder", "admin")
_SCOPE_RANK = {"read_only": 1, "builder": 2, "admin": 3}


def _tokens_path() -> Path:
    return get_studio_home() / "tokens.json"


def _audit_path() -> Path:
    return get_studio_home() / "audit.jsonl"


def _hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _load_tokens_raw() -> list[dict[str, Any]]:
    path = _tokens_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _save_tokens_raw(tokens: list[dict[str, Any]]) -> None:
    _tokens_path().write_text(json.dumps(tokens, indent=2) + "\n", encoding="utf-8")


def record_audit_event(
    action: str,
    allowed: bool,
    actor: str = "anonymous",
    scope: str = "none",
    token_id: str = "",
    detail: str = "",
) -> dict[str, Any]:
    """Append an immutable audit log entry for AI Org governance & traceability."""
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "token_id": token_id,
        "actor": actor,
        "scope": scope,
        "action": action,
        "allowed": bool(allowed),
        "detail": detail,
    }
    with _audit_path().open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return entry


def read_audit_log(limit: int = 100) -> list[dict[str, Any]]:
    """Return the most recent audit log events."""
    path = _audit_path()
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    out: list[dict[str, Any]] = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def create_token(name: str, scope: str = "read_only") -> dict[str, Any]:
    """Issue a new scoped API token. The plaintext token is returned ONCE; only its SHA-256 hash is stored."""
    norm_scope = scope.strip().lower()
    if norm_scope not in SCOPES:
        raise ValueError(f"Invalid scope {scope!r}. Must be one of: {SCOPES}")

    tokens = _load_tokens_raw()
    tok_id = f"tok_{len(tokens) + 1:03d}"
    secret = f"tva_{norm_scope[:3]}_{secrets.token_urlsafe(24)}"
    record = {
        "id": tok_id,
        "name": name.strip() or tok_id,
        "scope": norm_scope,
        "prefix": secret[:12] + "...",
        "sha256": _hash_secret(secret),
        "revoked": False,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    tokens.append(record)
    _save_tokens_raw(tokens)
    record_audit_event("token_create", True, actor="admin", scope="admin", token_id=tok_id, detail=f"{record['name']} ({norm_scope})")

    return {
        "id": tok_id,
        "name": record["name"],
        "scope": norm_scope,
        "prefix": record["prefix"],
        "token": secret,  # Returned once to caller
        "created_at": record["created_at"],
    }


def list_tokens() -> list[dict[str, Any]]:
    """Return metadata for all issued tokens (never exposes secrets or hashes)."""
    return [
        {
            "id": t["id"],
            "name": t["name"],
            "scope": t["scope"],
            "prefix": t["prefix"],
            "revoked": bool(t.get("revoked", False)),
            "created_at": t.get("created_at", ""),
        }
        for t in _load_tokens_raw()
    ]


def revoke_token(token_id: str) -> dict[str, Any]:
    """Revoke an existing API token immediately."""
    tokens = _load_tokens_raw()
    for t in tokens:
        if t["id"] == token_id:
            t["revoked"] = True
            _save_tokens_raw(tokens)
            record_audit_event("token_revoke", True, actor="admin", scope="admin", token_id=token_id, detail=t["name"])
            return {"id": token_id, "revoked": True}
    raise FileNotFoundError(f"Token {token_id!r} not found.")


def verify_token(raw_token: str) -> dict[str, Any] | None:
    """Validate a plaintext Bearer token against stored SHA-256 hashes."""
    if not raw_token or not raw_token.startswith("tva_"):
        return None
    digest = _hash_secret(raw_token.strip())
    for t in _load_tokens_raw():
        if t.get("revoked"):
            continue
        if secrets.compare_digest(str(t.get("sha256", "")), digest):
            return {
                "id": t["id"],
                "name": t["name"],
                "scope": t["scope"],
                "prefix": t["prefix"],
            }
    return None


def scope_allows(actual_scope: str, required_scope: str) -> bool:
    """Check whether ``actual_scope`` satisfies ``required_scope``."""
    return _SCOPE_RANK.get(actual_scope, 0) >= _SCOPE_RANK.get(required_scope, 99)
