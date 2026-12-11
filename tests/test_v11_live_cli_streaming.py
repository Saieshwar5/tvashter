"""Tests for PR #9: Live CLI Stream Runner, Mid-Chat Handoff, 3-Concept Explorer, Lock Trade-Off Cards, Setup Runner & WorkspaceWatcher."""

from __future__ import annotations

import json
import os
import socket
import stat
import threading
import time
import urllib.request
from pathlib import Path

import uvicorn

from tvashter.agents.concepts import (
    apply_concept_direction,
    apply_lock_tradeoff_choice,
    explore_concept_directions,
)
from tvashter.agents.providers import set_provider_override
from tvashter.agents.runner import (
    _parse_stream_line,
    run_provider_setup_action,
    stream_provider_turn,
)
from tvashter.server import create_app
from tvashter.watcher import WorkspaceWatcher
from tvashter.workspace import init_project, set_param_lock


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_stream_parser_mock_cli_execution_and_mid_chat_handoff(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "cli_proj"
    init_project(proj, name="CLI Stream Test")

    # 1. Parse Claude stream-json & Codex --json events accurately
    cl_tool = _parse_stream_line("claude", json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "tvashter_verify", "input": {}}]}}))
    assert cl_tool["type"] == "tool" and cl_tool["tool"] == "tvashter_verify"
    cl_txt = _parse_stream_line("claude", json.dumps({"type": "result", "result": "All 7 checks passed."}))
    assert cl_txt["type"] == "token" and "7 checks" in cl_txt["text"]

    cx_cmd = _parse_stream_line("codex", json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "tvashter build"}}))
    assert cx_cmd["type"] == "tool" and "tvashter build" in cx_cmd["detail"]

    # 2. Create a mock executable frontier CLI binary and point Claude override to it
    mock_bin = tmp_path / "mock-claude"
    mock_bin.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        'print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "tvashter_build", "input": {}}]}}), flush=True)\n'
        'print(json.dumps({"type": "result", "result": "Built and verified enclosure cleanly."}), flush=True)\n',
        encoding="utf-8",
    )
    mock_bin.chmod(mock_bin.stat().st_mode | stat.S_IEXEC)
    set_provider_override("claude", binary_path=str(mock_bin))

    events = list(
        stream_provider_turn(
            proj,
            "claude",
            "Check enclosure fit",
            effort="deep",
            prev_provider="codex",
        )
    )
    ev_types = [e["type"] for e in events]
    assert "handoff" in ev_types
    assert "cli_started" in ev_types
    assert "tool" in ev_types
    assert "token" in ev_types
    assert "cli_done" in ev_types
    done = next(e for e in events if e["type"] == "cli_done")
    assert done["returncode"] == 0 and "Built and verified" in done["full_text"]

    # 3. Allow-listed provider setup dry-run
    setup_res = run_provider_setup_action("codex", action="install", project_root=proj, dry_run=True)
    assert setup_res["returncode"] == 0 and "@openai/codex" in " ".join(setup_res["command"])


def test_concepts_lock_tradeoffs_watcher_and_sse_stream_endpoint(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "sse_proj"
    init_project(proj, name="Stream Studio", empty_workspace=True)

    # 1. WorkspaceWatcher detects external file edits cleanly
    seen_changes: list[list[str]] = []
    watcher = WorkspaceWatcher(get_root=lambda: proj, on_change=lambda fs: seen_changes.append(fs))
    watcher.poll_once()
    (proj / "specs" / "params.yaml").write_text((proj / "specs" / "params.yaml").read_text(encoding="utf-8") + "\n", encoding="utf-8")
    os.utime(proj / "specs" / "params.yaml", (time.time() + 2, time.time() + 2))
    changed = watcher.poll_once()
    assert "specs/params.yaml" in changed and len(seen_changes) == 1

    # 2. 3-Direction Concept Exploration & Selection
    explored = explore_concept_directions(proj, "Smart desk air monitor")
    assert len(explored["directions"]) == 3
    picked = explored["directions"][1]
    sel = apply_concept_direction(proj, picked["id"], picked["template"], picked["updates"], title=picked["title"])
    assert sel["passed"] is True

    # 3. Human Lock Trade-Off Card flow via live HTTP SSE /api/chat/stream & /api/locks/tradeoff
    set_param_lock(proj, "case_height_mm", True)
    app = create_app(proj)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(40):
            try:
                urllib.request.urlopen(f"{base}/api/status", timeout=5)
                break
            except Exception:
                time.sleep(0.08)

        # Call SSE /api/chat/stream asking Codex (triggers automatic Handoff + Lock Trade-Off Card!)
        req = urllib.request.Request(
            f"{base}/api/chat/stream",
            data=json.dumps({"message": "Change height to 18mm", "provider": "codex", "effort": "balanced"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw_sse = resp.read().decode("utf-8")
        sse_events = [json.loads(line[6:]) for line in raw_sse.splitlines() if line.startswith("data: ")]
        done_ev = next(e for e in sse_events if e["type"] == "done")
        card = done_ev["turn"]["tradeoff_card"]
        assert card is not None and "case_height_mm" in card["locked_keys"]

        # Resolve trade-off via /api/locks/tradeoff
        ch0 = card["choices"][0]
        t_req = urllib.request.Request(
            f"{base}/api/locks/tradeoff",
            data=json.dumps({"choice_id": ch0["id"], "locked_keys": ch0["locked_keys"], "updates": ch0["updates"]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(t_req, timeout=15) as r:
            t_res = json.loads(r.read().decode("utf-8"))
        assert t_res["state"]["parameters"]["case_height_mm"]["value"] == 18.0
        assert t_res["state"]["parameters"]["case_height_mm"]["locked_by_human"] is True  # Re-locked safely!

        # Setup dry-run via HTTP
        s_req = urllib.request.Request(
            f"{base}/api/providers/claude/setup",
            data=json.dumps({"action": "install", "dry_run": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(s_req, timeout=10) as r:
            s_res = json.loads(r.read().decode("utf-8"))
        assert s_res["setup"]["dry_run"] is True
    finally:
        server.should_exit = True
        thread.join(timeout=5)
