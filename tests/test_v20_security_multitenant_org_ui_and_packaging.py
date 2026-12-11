"""Tests for Tvashter v2.0: SQLite PBKDF2 Auth, Multi-Tenant MCP Isolation, /healthz, /metrics, Org Admin UI, Packaging & Docs."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from tvashter import __version__
from tvashter.org.auth import create_token, list_tokens, read_audit_log, revoke_token, verify_token
from tvashter.server import create_app
from tvashter.workspace import init_project

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_sqlite_pbkdf2_salted_auth_permissions_and_legacy_migration(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("TVASHTER_HOME", str(home))
    home.mkdir(parents=True, exist_ok=True)

    # Seed a legacy v1.5 unsalted SHA-256 tokens.json to prove automatic migration
    legacy_secret = "tva_rea_legacy_migrated_token_value_12345"
    legacy_file = home / "tokens.json"
    legacy_file.write_text(
        json.dumps(
            [
                {
                    "id": "tok_legacy",
                    "name": "Legacy Bot",
                    "scope": "read_only",
                    "prefix": legacy_secret[:12] + "...",
                    "sha256": hashlib.sha256(legacy_secret.encode("utf-8")).hexdigest(),
                    "revoked": False,
                    "created_at": "2026-01-01T00:00:00+00:00",
                }
            ]
        ),
        encoding="utf-8",
    )

    # Issue a new v2.0 PBKDF2-HMAC-SHA256 salted token
    issued = create_token("Acme Hardware Agent", scope="builder", tenant_id="acme", allowed_projects=["alpha-sensor"])
    assert issued["hash_algorithm"] == "pbkdf2_hmac_sha256"
    assert issued["tenant_id"] == "acme"
    assert issued["allowed_projects"] == ["alpha-sensor"]

    # Legacy file migrated & removed; auth.db exists with 0o600 permissions
    db_path = home / "auth.db"
    assert db_path.exists()
    assert not legacy_file.exists()
    mode = stat.S_IMODE(db_path.stat().st_mode)
    assert mode == 0o600

    # Verify secret is NEVER stored in plaintext and uses salted pbkdf2_sha256$200000$
    conn = sqlite3.connect(str(db_path))
    row = conn.execute("SELECT salt_hex, secret_hash FROM api_tokens WHERE id = ?", (issued["id"],)).fetchone()
    conn.close()
    assert row is not None
    assert len(row[0]) == 32  # 16 random bytes hex
    assert row[1].startswith("pbkdf2_sha256$200000$")
    assert issued["token"] not in row[1]

    # Verify both new salted token and migrated legacy token authenticate cleanly
    v_new = verify_token(issued["token"])
    assert v_new is not None and v_new["tenant_id"] == "acme" and v_new["allowed_projects"] == ["alpha-sensor"]
    v_leg = verify_token(legacy_secret)
    assert v_leg is not None and v_leg["id"] == "tok_legacy"

    # Revoke invalidates immediately
    revoke_token(issued["id"])
    assert verify_token(issued["token"]) is None
    assert any(t["id"] == issued["id"] and t["revoked"] for t in list_tokens(tenant_id="acme"))


def test_multitenant_mcp_workspace_isolation_and_read_only_scopes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    ws_base = tmp_path / "org_ws"
    alpha = ws_base / "alpha-sensor"
    beta = ws_base / "beta-drone"
    init_project(alpha, name="Alpha Sensor", template="smart-enclosure", empty_workspace=False)
    init_project(beta, name="Beta Drone", template="mini-drone-frame", empty_workspace=False)

    client = TestClient(create_app(alpha))

    # Issue tenant-restricted token via HTTP API (allowed ONLY on alpha-sensor)
    rt = client.post(
        "/api/org/tokens/create",
        json={"name": "Tenant-A-Agent", "scope": "builder", "tenant_id": "tenant-a", "allowed_projects": "alpha-sensor"},
    )
    assert rt.status_code == 200
    tok_a = rt.json()["token"]
    headers_a = {"Authorization": f"Bearer {tok_a}"}

    # Initialize reflects tenant_id & allowed_projects
    r_init = client.post("/mcp", headers=headers_a, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert r_init.status_code == 200
    sinfo = r_init.json()["result"]["serverInfo"]
    assert sinfo["tenant_id"] == "tenant-a"
    assert sinfo["allowed_projects"] == ["alpha-sensor"]

    # Authorized workspace succeeds (200)
    r_ok = client.post(
        "/mcp",
        headers=headers_a,
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "tvashter_status", "arguments": {"project_id": "alpha-sensor"}}},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["result"]["isError"] is False

    # Cross-tenant workspace is BLOCKED with HTTP 403 and logged in SQLite audit log!
    r_deny = client.post(
        "/mcp",
        headers=headers_a,
        json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "tvashter_status", "arguments": {"project_id": "beta-drone"}}},
    )
    assert r_deny.status_code == 403
    assert "Tenant isolation" in r_deny.json()["detail"]

    audit = read_audit_log(limit=50, tenant_id="tenant-a")
    assert any(ev["action"] == "mcp_tenant_denied" and ev["allowed"] is False for ev in audit)

    # Read-only token can call tvashter_comments_list and tvashter_fab_quote
    ro = create_token("Auditor", scope="read_only", tenant_id="audit")
    headers_ro = {"Authorization": f"Bearer {ro['token']}"}
    r_cmt = client.post(
        "/mcp",
        headers=headers_ro,
        json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "tvashter_comments_list", "arguments": {}}},
    )
    assert r_cmt.status_code == 200
    assert r_cmt.json()["result"]["isError"] is False


def test_healthz_prometheus_metrics_and_org_admin_ui(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "ops_proj"
    init_project(proj, name="Ops Telemetry Box", template="smart-enclosure", empty_workspace=False)
    client = TestClient(create_app(proj))

    hz = client.get("/healthz")
    assert hz.status_code == 200
    hdata = hz.json()
    assert hdata["status"] == "ok"
    assert hdata["version"] == __version__ == "2.0.0"
    assert "native_solvers" in hdata

    met = client.get("/metrics")
    assert met.status_code == 200
    text = met.text
    assert "tvashter_uptime_seconds" in text
    assert "tvashter_http_requests_total" in text
    assert "tvashter_mcp_requests_total" in text
    assert "tvashter_active_collab_peers" in text

    html = client.get("/").text
    for marker in ("id=\"tab-org\"", "id=\"orgCreateTokenBtn\"", "id=\"orgJobsList\"", "id=\"orgAuditTableBody\"", "id=\"onboardingModal\"", "id=\"commentsDrawer\""):
        assert marker in html


def test_desktop_tauri_linux_packaging_and_v20_documentation() -> None:
    cargo = (REPO_ROOT / "desktop" / "src-tauri" / "Cargo.toml").read_text(encoding="utf-8")
    tauri_cfg = json.loads((REPO_ROOT / "desktop" / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
    pkgbuild = (REPO_ROOT / "packaging" / "arch" / "PKGBUILD").read_text(encoding="utf-8")
    flatpak = (REPO_ROOT / "packaging" / "flatpak" / "io.tvashter.Studio.yml").read_text(encoding="utf-8")

    assert 'version = "2.0.0"' in cargo
    assert tauri_cfg["version"] == "2.0.0"
    assert "pkgver=2.0.0" in pkgbuild
    assert "io.tvashter.Studio" in flatpak

    for sh in (REPO_ROOT / "packaging" / "deb" / "build-deb.sh", REPO_ROOT / "packaging" / "appimage" / "build-appimage.sh"):
        assert sh.exists()
        proc = subprocess.run(["bash", "-n", str(sh)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"Syntax error in {sh}: {proc.stderr}"

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    guide = (REPO_ROOT / "docs" / "USER_GUIDE.md").read_text(encoding="utf-8")
    api_ref = (REPO_ROOT / "docs" / "API_AND_MCP_REFERENCE.md").read_text(encoding="utf-8")
    assert "Tvashter v2.0" in readme
    assert "CalculiX" in readme and "PBKDF2" in readme
    assert "Beginner Mode" in guide and "Pro CAD" in guide
    assert "/healthz" in api_ref and "/metrics" in api_ref and "/ws/collab" in api_ref
