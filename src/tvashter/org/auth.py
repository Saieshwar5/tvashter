"""Hardened Multi-Tenant API Token Manager (`read_only`, `builder`, `admin`).

Stores API tokens and immutable audit logs inside a file-permission-hardened (`0o600`)
SQLite database (`<TVASHTER_HOME>/auth.db`) using salted PBKDF2-HMAC-SHA256 hashing
(200,000 iterations per token) with per-token `tenant_id` and `allowed_projects`
workspace isolation. Legacy `tokens.json` SHA-256 tokens are automatically migrated
on first access for zero-downtime upgrades.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..registry import get_studio_home

SCOPES = ("read_only", "builder", "admin")
_SCOPE_RANK = {"read_only": 1, "builder": 2, "admin": 3}
_PBKDF2_ITERATIONS = 200_000


def _auth_db_path() -> Path:
    return get_studio_home() / "auth.db"


def _legacy_tokens_path() -> Path:
    return get_studio_home() / "tokens.json"


def _legacy_audit_path() -> Path:
    return get_studio_home() / "audit.jsonl"


def _hash_legacy_sha256(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _hash_pbkdf2(secret: str, salt_hex: str | None = None, iterations: int = _PBKDF2_ITERATIONS) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, iterations)
    return salt.hex(), f"pbkdf2_sha256${iterations}${dk.hex()}"


def _verify_hash(secret: str, stored_hash: str, salt_hex: str) -> bool:
    if stored_hash.startswith("pbkdf2_sha256$"):
        parts = stored_hash.split("$", 2)
        if len(parts) != 3:
            return False
        iters = int(parts[1])
        _, candidate = _hash_pbkdf2(secret, salt_hex=salt_hex, iterations=iters)
        return secrets.compare_digest(stored_hash, candidate)
    return secrets.compare_digest(stored_hash, _hash_legacy_sha256(secret))


def _connect() -> sqlite3.Connection:
    db_path = _auth_db_path()
    is_new = not db_path.exists()
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS api_tokens (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            scope TEXT NOT NULL,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            allowed_projects_json TEXT NOT NULL DEFAULT '[]',
            prefix TEXT NOT NULL,
            salt_hex TEXT NOT NULL DEFAULT '',
            secret_hash TEXT NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_events (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            token_id TEXT NOT NULL DEFAULT '',
            tenant_id TEXT NOT NULL DEFAULT 'default',
            actor TEXT NOT NULL,
            scope TEXT NOT NULL,
            action TEXT NOT NULL,
            allowed INTEGER NOT NULL,
            detail TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.commit()
    if is_new:
        try:
            os.chmod(db_path, 0o600)
        except OSError:
            pass
    _migrate_legacy_json(conn)
    return conn


def _migrate_legacy_json(conn: sqlite3.Connection) -> None:
    legacy = _legacy_tokens_path()
    if not legacy.exists():
        return
    try:
        rows = json.loads(legacy.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            return
    except (json.JSONDecodeError, OSError):
        return

    for t in rows:
        if not isinstance(t, dict) or not t.get("id"):
            continue
        conn.execute(
            """
            INSERT OR IGNORE INTO api_tokens
            (id, name, scope, tenant_id, allowed_projects_json, prefix, salt_hex, secret_hash, revoked, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(t["id"]),
                str(t.get("name", t["id"])),
                str(t.get("scope", "read_only")),
                str(t.get("tenant_id", "default")),
                json.dumps(t.get("allowed_projects") or []),
                str(t.get("prefix", "")),
                "",
                str(t.get("sha256", "")),
                1 if t.get("revoked") else 0,
                str(t.get("created_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))),
            ),
        )
    conn.commit()
    try:
        legacy.unlink()
    except OSError:
        pass


def record_audit_event(
    action: str,
    allowed: bool,
    actor: str = "anonymous",
    scope: str = "none",
    token_id: str = "",
    detail: str = "",
    tenant_id: str = "default",
) -> dict[str, Any]:
    """Append an immutable audit log entry inside SQLite auth.db (and mirror jsonl if needed)."""
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entry = {
        "timestamp": ts,
        "token_id": token_id,
        "tenant_id": tenant_id,
        "actor": actor,
        "scope": scope,
        "action": action,
        "allowed": bool(allowed),
        "detail": detail,
    }
    conn = _connect()
    try:
        conn.execute(
            """
            INSERT INTO audit_events (timestamp, token_id, tenant_id, actor, scope, action, allowed, detail)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ts, token_id, tenant_id, actor, scope, action, 1 if allowed else 0, detail),
        )
        conn.commit()
    finally:
        conn.close()
    return entry


def read_audit_log(limit: int = 100, *, tenant_id: str | None = None) -> list[dict[str, Any]]:
    """Return the most recent immutable audit log events in chronological order."""
    conn = _connect()
    try:
        if tenant_id:
            rows = conn.execute(
                """
                SELECT timestamp, token_id, tenant_id, actor, scope, action, allowed, detail
                FROM audit_events WHERE tenant_id = ?
                ORDER BY seq DESC LIMIT ?
                """,
                (tenant_id, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT timestamp, token_id, tenant_id, actor, scope, action, allowed, detail
                FROM audit_events
                ORDER BY seq DESC LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
    finally:
        conn.close()

    return [
        {
            "timestamp": r["timestamp"],
            "token_id": r["token_id"],
            "tenant_id": r["tenant_id"],
            "actor": r["actor"],
            "scope": r["scope"],
            "action": r["action"],
            "allowed": bool(r["allowed"]),
            "detail": r["detail"],
        }
        for r in reversed(rows)
    ]


def create_token(
    name: str,
    scope: str = "read_only",
    *,
    tenant_id: str = "default",
    allowed_projects: list[str] | None = None,
) -> dict[str, Any]:
    """Issue a scoped, multi-tenant API token hashed with salted PBKDF2-HMAC-SHA256."""
    norm_scope = scope.strip().lower()
    if norm_scope not in SCOPES:
        raise ValueError(f"Invalid scope {scope!r}. Must be one of: {SCOPES}")
    clean_tenant = (tenant_id or "default").strip()[:64] or "default"
    clean_projects = [str(p).strip() for p in (allowed_projects or []) if str(p).strip()]

    conn = _connect()
    try:
        count = int(conn.execute("SELECT COUNT(*) FROM api_tokens").fetchone()[0])
        tok_id = f"tok_{count + 1:03d}"
        while conn.execute("SELECT 1 FROM api_tokens WHERE id = ?", (tok_id,)).fetchone():
            count += 1
            tok_id = f"tok_{count + 1:03d}"

        secret = f"tva_{norm_scope[:3]}_{secrets.token_urlsafe(24)}"
        prefix = secret[:12] + "..."
        salt_hex, secret_hash = _hash_pbkdf2(secret)
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        clean_name = name.strip() or tok_id

        conn.execute(
            """
            INSERT INTO api_tokens
            (id, name, scope, tenant_id, allowed_projects_json, prefix, salt_hex, secret_hash, revoked, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (tok_id, clean_name, norm_scope, clean_tenant, json.dumps(clean_projects), prefix, salt_hex, secret_hash, created_at),
        )
        conn.commit()
    finally:
        conn.close()

    record_audit_event(
        "token_create",
        True,
        actor="admin",
        scope="admin",
        token_id=tok_id,
        tenant_id=clean_tenant,
        detail=f"{clean_name} ({norm_scope}, tenant={clean_tenant}, projects={clean_projects or ['*']})",
    )

    return {
        "id": tok_id,
        "name": clean_name,
        "scope": norm_scope,
        "tenant_id": clean_tenant,
        "allowed_projects": clean_projects,
        "prefix": prefix,
        "hash_algorithm": "pbkdf2_hmac_sha256",
        "token": secret,  # Returned once to caller
        "created_at": created_at,
    }


def list_tokens(*, tenant_id: str | None = None) -> list[dict[str, Any]]:
    """Return metadata for all issued tokens (never exposes secrets, salts, or hashes)."""
    conn = _connect()
    try:
        if tenant_id:
            rows = conn.execute(
                "SELECT id, name, scope, tenant_id, allowed_projects_json, prefix, revoked, created_at FROM api_tokens WHERE tenant_id = ? ORDER BY rowid ASC",
                (tenant_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, name, scope, tenant_id, allowed_projects_json, prefix, revoked, created_at FROM api_tokens ORDER BY rowid ASC"
            ).fetchall()
    finally:
        conn.close()

    return [
        {
            "id": r["id"],
            "name": r["name"],
            "scope": r["scope"],
            "tenant_id": r["tenant_id"],
            "allowed_projects": json.loads(r["allowed_projects_json"] or "[]"),
            "prefix": r["prefix"],
            "revoked": bool(r["revoked"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def revoke_token(token_id: str) -> dict[str, Any]:
    """Revoke an existing API token immediately."""
    conn = _connect()
    try:
        row = conn.execute("SELECT id, name, tenant_id FROM api_tokens WHERE id = ?", (token_id,)).fetchone()
        if row is None:
            raise FileNotFoundError(f"Token {token_id!r} not found.")
        conn.execute("UPDATE api_tokens SET revoked = 1 WHERE id = ?", (token_id,))
        conn.commit()
    finally:
        conn.close()

    record_audit_event(
        "token_revoke",
        True,
        actor="admin",
        scope="admin",
        token_id=token_id,
        tenant_id=str(row["tenant_id"]),
        detail=str(row["name"]),
    )
    return {"id": token_id, "revoked": True}


def verify_token(raw_token: str) -> dict[str, Any] | None:
    """Validate a plaintext Bearer token against salted PBKDF2-HMAC-SHA256 (or legacy SHA-256) records."""
    if not raw_token or not raw_token.startswith("tva_"):
        return None
    candidate = raw_token.strip()
    prefix = candidate[:12] + "..."

    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT id, name, scope, tenant_id, allowed_projects_json, prefix, salt_hex, secret_hash
            FROM api_tokens
            WHERE revoked = 0 AND (prefix = ? OR prefix = '')
            """,
            (prefix,),
        ).fetchall()
    finally:
        conn.close()

    for r in rows:
        if _verify_hash(candidate, str(r["secret_hash"]), str(r["salt_hex"] or "")):
            return {
                "id": r["id"],
                "name": r["name"],
                "scope": r["scope"],
                "tenant_id": r["tenant_id"],
                "allowed_projects": json.loads(r["allowed_projects_json"] or "[]"),
                "prefix": r["prefix"],
            }
    return None


def scope_allows(actual_scope: str, required_scope: str) -> bool:
    """Check whether ``actual_scope`` satisfies ``required_scope``."""
    return _SCOPE_RANK.get(actual_scope, 0) >= _SCOPE_RANK.get(required_scope, 99)


def token_allows_project(token_info: dict[str, Any], project_id: str) -> bool:
    """Enforce multi-tenant workspace isolation: restrict token access to its allowed_projects list if non-empty."""
    allowed = token_info.get("allowed_projects") or []
    if not allowed or "*" in allowed:
        return True
    norm = project_id.strip().lower()
    return any(str(p).strip().lower() == norm for p in allowed)
