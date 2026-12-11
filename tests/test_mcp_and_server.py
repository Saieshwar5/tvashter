"""Tests for unified MCP JSON-RPC 2.0 server, CLI, and FastAPI local Studio daemon."""

import io
import json
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import uvicorn

from tvashter.agents.worktree import (
    create_variant_worktree,
    list_variant_worktrees,
    remove_variant_worktree,
)
from tvashter.cli import main as cli_main
from tvashter.mcp_server import TvashterMCPHandler, serve_stdio
from tvashter.pins import create_pin
from tvashter.server import create_app
from tvashter.workspace import init_project, set_param_lock


def test_mcp_stdio_protocol_and_tools(tmp_path: Path) -> None:
    proj = tmp_path / "mcp-demo"
    init_project(proj, name="MCP Demo Gadget")
    pin = create_pin(proj, "battery_cell", "Make sure 18350 battery fits with >= 1mm clearance")

    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "tvashter_get_pins", "arguments": {}}},
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "tvashter_update_params",
                "arguments": {"updates": {"battery_type": "cell_18350", "case_height_mm": 26.0}},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "tvashter_resolve_pin",
                "arguments": {"pin_id": pin["id"], "resolution_note": "Increased case height to 26mm; all checks pass."},
            },
        },
    ]

    stdin = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
    stdout = io.StringIO()
    serve_stdio(project_root=proj, stdin=stdin, stdout=stdout)

    replies = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
    assert len(replies) == 5  # notification gets no reply
    assert replies[0]["result"]["serverInfo"]["name"] == "tvashter"

    tool_names = {t["name"] for t in replies[1]["result"]["tools"]}
    assert {"tvashter_status", "tvashter_build", "tvashter_verify", "tvashter_render", "tvashter_update_params"}.issubset(
        tool_names
    )

    pins_data = json.loads(replies[2]["result"]["content"][0]["text"])
    assert len(pins_data["pins"]) == 1

    upd_data = json.loads(replies[3]["result"]["content"][0]["text"])
    assert upd_data["verification"]["passed"] is True

    res_data = json.loads(replies[4]["result"]["content"][0]["text"])
    assert res_data["status"] == "resolved"


def test_mcp_enforces_human_locks(tmp_path: Path) -> None:
    proj = tmp_path / "lock-mcp"
    init_project(proj, name="Lock Check")
    set_param_lock(proj, "case_height_mm", True)

    handler = TvashterMCPHandler(proj)
    reply = handler.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "tvashter_update_params", "arguments": {"updates": {"case_height_mm": 30.0}}},
        }
    )
    assert reply is not None
    assert reply["result"]["isError"] is True
    assert "human-locked" in reply["result"]["content"][0]["text"]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_fastapi_studio_daemon_and_cli(tmp_path: Path) -> None:
    proj = tmp_path / "web-demo"
    assert cli_main(["init", str(proj), "--name", "Desk Monitor"]) == 0
    assert cli_main(["build", "--root", str(proj)]) == 0
    assert cli_main(["verify", "--root", str(proj)]) == 0
    assert cli_main(["render", "--root", str(proj)]) == 0

    port = _free_port()
    app = create_app(proj)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    try:
        # Wait briefly for uvicorn startup
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{base}/") as resp:
                    if resp.status == 200:
                        html = resp.read().decode("utf-8")
                        assert "Tvashter Studio" in html
                        break
            except OSError:
                time.sleep(0.05)
        else:
            raise AssertionError("Studio server failed to start in time")

        with urllib.request.urlopen(f"{base}/api/status") as resp:
            status = json.loads(resp.read().decode("utf-8"))
        assert status["project_name"] == "Desk Monitor"
        assert status["verification"]["passed"] is True
        assert status["agent_configs"] == {"claude": True, "codex": True, "antigravity": True}

        # Drop a pin via POST /api/pins
        req = urllib.request.Request(
            f"{base}/api/pins",
            data=json.dumps({"part_id": "usbc_port", "note": "Widen USB-C slot by 1mm"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            pin_body = json.loads(resp.read().decode("utf-8"))
        assert len(pin_body["pins"]) == 1

        # Verify GLB, STL, and PNG render downloads
        with urllib.request.urlopen(f"{base}/api/export/glb") as resp:
            assert resp.read()[:4] == b"glTF"
        with urllib.request.urlopen(f"{base}/api/export/stl") as resp:
            assert b"solid Desk_Monitor" in resp.read()
        with urllib.request.urlopen(f"{base}/api/renders/cutaway.png") as resp:
            assert resp.headers.get_content_type() == "image/png"
            assert resp.read()[:8] == b"\x89PNG\r\n\x1a\n"
    finally:
        server.should_exit = True
        thread.join(timeout=3)


def test_git_worktree_variants_lifecycle(tmp_path: Path) -> None:
    proj = tmp_path / "wt-demo"
    init_project(proj, name="Variant Test")

    subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@tvashter.local"], cwd=proj, check=True)
    subprocess.run(["git", "config", "user.name", "Tvashter Test"], cwd=proj, check=True)
    subprocess.run(["git", "add", "."], cwd=proj, check=True)
    subprocess.run(["git", "commit", "-m", "Initial product"], cwd=proj, check=True, capture_output=True)

    created = create_variant_worktree(proj, "snap-fit", agent="claude")
    assert Path(created["path"]).exists()
    assert len(list_variant_worktrees(proj)) == 1

    remove_variant_worktree(proj, "snap-fit")
    assert len(list_variant_worktrees(proj)) == 0
