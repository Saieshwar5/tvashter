"""Heavy end-to-end tests for PR #7: Streamable HTTP MCP, Scoped Tokens, Autonomy Gates, Composable Delivery & 3-Product Org Simulation."""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import uvicorn

from tvashter.org import (
    approve_milestone,
    create_job,
    create_token,
    deliver_artifacts,
    list_tokens,
    read_audit_log,
    revoke_token,
    verify_token,
)
from tvashter.server import create_app
from tvashter.workspace import init_project


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_scoped_tokens_revocation_and_http_401_403_enforcement(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "proj"
    init_project(proj, name="Auth Test")

    t_ro = create_token("ReadOnly Bot", scope="read_only")
    t_bld = create_token("Builder Bot", scope="builder")
    t_adm = create_token("Admin Bot", scope="admin")

    assert verify_token(t_ro["token"])["scope"] == "read_only"
    assert len(list_tokens()) == 3
    # Plaintext secrets never persisted in SQLite auth.db
    raw_bytes = (tmp_path / "home" / "auth.db").read_bytes()
    assert t_adm["token"].encode("utf-8") not in raw_bytes

    app = create_app(proj)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    def _post_mcp(token: str | None, method: str, params: dict | None = None) -> tuple[int, dict]:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(
            f"{base}/mcp",
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    try:
        for _ in range(40):
            try:
                urllib.request.urlopen(f"{base}/api/status", timeout=5)
                break
            except Exception:
                time.sleep(0.08)

        # 1. Missing token -> 401
        code, _ = _post_mcp(None, "initialize")
        assert code == 401

        # 2. Read-only can call tvashter_status (200), blocked on tvashter_update_params (403)
        code, body = _post_mcp(t_ro["token"], "tools/call", {"name": "tvashter_status"})
        assert code == 200 and body["result"]["structuredContent"]["project_name"] == "Auth Test"
        code, _ = _post_mcp(t_ro["token"], "tools/call", {"name": "tvashter_update_params", "arguments": {"updates": {"wall_thickness_mm": 2.4}}})
        assert code == 403

        # 3. Builder can call tvashter_update_params (200), blocked on tvashter_admin_set_lock (403)
        code, _ = _post_mcp(t_bld["token"], "tools/call", {"name": "tvashter_update_params", "arguments": {"updates": {"wall_thickness_mm": 2.4}}})
        assert code == 200
        code, _ = _post_mcp(t_bld["token"], "tools/call", {"name": "tvashter_admin_set_lock", "arguments": {"key": "wall_thickness_mm", "locked": True}})
        assert code == 403

        # 4. Admin can toggle Human Lock (200)
        code, _ = _post_mcp(t_adm["token"], "tools/call", {"name": "tvashter_admin_set_lock", "arguments": {"key": "wall_thickness_mm", "locked": True}})
        assert code == 200

        # 5. Revoked token immediately rejected with 401
        revoke_token(t_ro["id"])
        code, _ = _post_mcp(t_ro["token"], "initialize")
        assert code == 401

        # Audit log recorded allowed & denied actions
        events = read_audit_log(limit=100)
        assert any(e["allowed"] is False and e["action"] == "mcp:tvashter_update_params" for e in events)
        assert any(e["allowed"] is True and e["action"] == "mcp:tvashter_admin_set_lock" for e in events)
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_composable_delivery_and_full_three_product_org_simulation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    import sys

    scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)

    from simulate_org_pipeline import run_full_org_simulation

    report = run_full_org_simulation(work_dir=tmp_path / "org_sim")
    assert report["security_checks"]["builder_blocked_on_milestone_approve"] == 403
    assert report["security_checks"]["readonly_blocked_on_param_write"] == 403

    air = report["products"]["smart_air_monitor"]
    assert air["job_status"] == "completed"
    assert air["autofix_retries"] >= 1
    assert air["fit_summary"]["all_passed"] is True
    assert "cad/assembly.step" in air["supply_chain_zip_files"]
    assert "renders/studio_hero.png" in air["marketing_zip_files"]

    lamp = report["products"]["smart_desk_lamp"]
    assert lamp["job_status"] == "completed"
    assert lamp["dossier_file_count"] >= 12
    assert Path(lamp["studio_hero"]).exists()

    drone = report["products"]["mini_drone_frame"]
    assert drone["job_status"] == "completed"
    assert drone["fit_summary"]["all_passed"] is True
    assert Path(drone["studio_hero"]).exists()
    assert report["audit_events_recorded"] >= 10
