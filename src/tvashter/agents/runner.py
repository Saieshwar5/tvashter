"""Live streaming runner & T3-Code-style install/login executor for Claude, Codex, and Antigravity CLIs."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Iterator

from .providers import (
    PROVIDER_CATALOG,
    build_cli_invocation,
    build_handoff_brief,
    inspect_provider,
    run_second_opinion_audit,
)


def _parse_stream_line(provider_id: str, line: str) -> dict[str, Any]:
    """Parse one stdout line from Claude stream-json, Codex --json, or Antigravity CLI."""
    text = line.strip()
    if not text:
        return {"type": "noop"}
    if text.startswith("{") and text.endswith("}"):
        try:
            obj = json.loads(text)
            ev_type = str(obj.get("type", "event"))
            # Claude Code stream-json format
            if provider_id == "claude":
                if ev_type == "assistant":
                    msg = obj.get("message", {})
                    parts = msg.get("content", []) if isinstance(msg, dict) else []
                    chunks = []
                    for block in parts:
                        if isinstance(block, dict):
                            if block.get("type") == "text":
                                chunks.append(str(block.get("text", "")))
                            elif block.get("type") == "tool_use":
                                return {"type": "tool", "tool": block.get("name", "tool"), "detail": str(block.get("input", ""))[:160]}
                    if chunks:
                        return {"type": "token", "text": "".join(chunks)}
                if ev_type == "result":
                    return {"type": "token", "text": str(obj.get("result", ""))}
            # Codex CLI --json format
            if provider_id == "codex":
                item = obj.get("item", {}) if isinstance(obj.get("item"), dict) else {}
                if item.get("type") == "command_execution":
                    return {"type": "tool", "tool": "shell", "detail": str(item.get("command", ""))[:160]}
                if "text" in item:
                    return {"type": "token", "text": str(item["text"])}
                if "message" in obj and isinstance(obj["message"], str):
                    return {"type": "token", "text": obj["message"]}
            return {"type": "event", "raw_type": ev_type, "text": text[:200]}
        except json.JSONDecodeError:
            pass
    return {"type": "token", "text": text}


def stream_provider_turn(
    project_root: Path,
    provider_id: str,
    prompt: str,
    effort: str = "balanced",
    permission_mode: str = "safe_auto",
    prev_provider: str | None = None,
    recent_messages: list[dict[str, Any]] | None = None,
    timeout_s: int = 120,
) -> Iterator[dict[str, Any]]:
    """Stream real-time events from an installed frontier CLI (`claude`, `codex`, `agy`).

    Automatically injects an Automatic Handoff Brief whenever switching CLIs mid-chat.
    """
    final_prompt = prompt
    if prev_provider and prev_provider != provider_id:
        brief = build_handoff_brief(
            project_root,
            from_provider=prev_provider,
            to_provider=provider_id,
            recent_messages=recent_messages,
        )
        yield {"type": "handoff", "from": prev_provider, "to": provider_id, "brief": brief}
        final_prompt = brief["brief_markdown"] + "\n\nUser Request:\n" + prompt

    status = inspect_provider(provider_id, project_root=project_root)
    if not status["installed"]:
        yield {
            "type": "unavailable",
            "provider": provider_id,
            "reason": f"{status['display_name']} is not installed on PATH ({status['install_hint']}).",
        }
        return

    inv = build_cli_invocation(
        provider_id,
        final_prompt,
        project_root,
        effort=effort,
        permission_mode=permission_mode,
    )
    yield {"type": "cli_started", "provider": provider_id, "command": inv["command"], "effort": effort}

    try:
        proc = subprocess.Popen(
            inv["command"],
            cwd=str(project_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        assert proc.stdout is not None
        collected: list[str] = []
        for raw_line in proc.stdout:
            ev = _parse_stream_line(provider_id, raw_line)
            if ev["type"] == "noop":
                continue
            if ev["type"] == "token" and ev.get("text"):
                collected.append(ev["text"])
            yield ev
        proc.wait(timeout=timeout_s)
        stderr_out = proc.stderr.read().strip() if proc.stderr else ""
        yield {
            "type": "cli_done",
            "returncode": proc.returncode,
            "full_text": "\n".join(collected).strip(),
            "stderr": stderr_out[:500],
        }
    except (OSError, subprocess.SubprocessError) as exc:
        yield {"type": "cli_error", "error": str(exc)}


def run_provider_setup_action(
    provider_id: str,
    action: str = "status",
    project_root: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run an allow-listed T3-Code-style provider setup action (`status`, `install`, `login`)."""
    if provider_id not in PROVIDER_CATALOG:
        raise KeyError(f"Unknown provider: {provider_id}")
    if action not in ("status", "install", "login"):
        raise ValueError(f"Unsupported setup action {action!r}; expected 'status', 'install', or 'login'.")

    spec = PROVIDER_CATALOG[provider_id]
    if action == "status":
        cmd = list(spec.auth_check_cmd)
    elif action == "install":
        cmd = list(spec.install_cmd)
    else:
        cmd = list(spec.login_cmd)

    if dry_run:
        return {
            "provider_id": provider_id,
            "action": action,
            "dry_run": True,
            "command": cmd,
            "returncode": 0,
            "output": f"[dry-run] Would execute: {' '.join(cmd)}",
            "provider": inspect_provider(provider_id, project_root=project_root),
        }

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[:4000]
        rc = proc.returncode
    except FileNotFoundError:
        output = f"Executable '{cmd[0]}' not found on PATH. Install hint: {spec.install_hint}"
        rc = 127
    except subprocess.TimeoutExpired:
        output = f"Command timed out waiting for interactive input. Run in terminal: {' '.join(cmd)}"
        rc = 124

    return {
        "provider_id": provider_id,
        "action": action,
        "dry_run": False,
        "command": cmd,
        "returncode": rc,
        "output": output,
        "provider": inspect_provider(provider_id, project_root=project_root),
    }


def run_live_second_opinion(
    project_root: Path,
    reviewer_provider: str = "codex",
    use_live_cli: bool = False,
) -> dict[str, Any]:
    """Run deterministic Second Opinion audit and optionally invoke the alternate live frontier CLI."""
    audit = run_second_opinion_audit(project_root, reviewer_provider=reviewer_provider)
    audit["live_cli_review"] = ""
    if use_live_cli:
        chunks: list[str] = []
        for ev in stream_provider_turn(
            project_root,
            reviewer_provider,
            audit["reviewer_prompt"],
            effort="deep",
        ):
            if ev.get("type") == "token" and ev.get("text"):
                chunks.append(ev["text"])
        audit["live_cli_review"] = "\n".join(chunks).strip()
    return audit
