"""T3-Code-style CLI Provider Control Plane for Claude, Codex, and Antigravity CLIs.

Handles live binary & authentication detection, safe install/login metadata,
effort-tier mapping ([Fast | Balanced | Deep]), Automatic Handoff Briefs when
switching CLIs mid-chat, and independent cross-CLI Second Opinion audits.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..engine import build_assembly, verify_assembly
from ..pins import list_pins
from ..registry import load_studio_config, save_studio_config
from ..yaml_io import load_yaml_file


@dataclass
class ProviderSpec:
    id: str
    display_name: str
    binary: str
    install_cmd: list[str]
    install_hint: str
    login_cmd: list[str]
    auth_check_cmd: list[str]
    auth_env_vars: list[str]
    auth_files: list[str]
    mcp_config_path: str
    effort_flags: dict[str, list[str]]


PROVIDER_CATALOG: dict[str, ProviderSpec] = {
    "claude": ProviderSpec(
        id="claude",
        display_name="Claude Code CLI",
        binary="claude",
        install_cmd=["npm", "install", "-g", "@anthropic-ai/claude-code"],
        install_hint="npm install -g @anthropic-ai/claude-code",
        login_cmd=["claude", "auth", "login"],
        auth_check_cmd=["claude", "auth", "status"],
        auth_env_vars=["ANTHROPIC_API_KEY"],
        auth_files=["~/.claude/.credentials.json", "~/.claude.json"],
        mcp_config_path=".mcp.json",
        effort_flags={
            "fast": ["--model", "sonnet"],
            "balanced": ["--model", "sonnet"],
            "deep": ["--model", "opus"],
        },
    ),
    "codex": ProviderSpec(
        id="codex",
        display_name="OpenAI Codex CLI",
        binary="codex",
        install_cmd=["npm", "install", "-g", "@openai/codex"],
        install_hint="npm install -g @openai/codex",
        login_cmd=["codex", "login"],
        auth_check_cmd=["codex", "login", "status"],
        auth_env_vars=["OPENAI_API_KEY"],
        auth_files=["~/.codex/auth.json", "~/.codex/config.toml"],
        mcp_config_path=".codex/config.toml",
        effort_flags={
            "fast": ["-c", 'model_reasoning_effort="low"'],
            "balanced": ["-c", 'model_reasoning_effort="medium"'],
            "deep": ["-c", 'model_reasoning_effort="high"'],
        },
    ),
    "agy": ProviderSpec(
        id="agy",
        display_name="Antigravity CLI",
        binary="agy",
        install_cmd=["pipx", "install", "google-antigravity"],
        install_hint="Install Antigravity CLI (`agy`) via https://antigravity.google",
        login_cmd=["agy"],
        auth_check_cmd=["agy", "--version"],
        auth_env_vars=["GEMINI_API_KEY", "GOOGLE_API_KEY"],
        auth_files=["~/.gemini/antigravity-cli/settings.json"],
        mcp_config_path=".agents/mcp_config.json",
        effort_flags={
            "fast": ["--model", "flash"],
            "balanced": [],
            "deep": ["--model", "pro"],
        },
    ),
}


def _resolve_binary(provider_id: str) -> str | None:
    spec = PROVIDER_CATALOG[provider_id]
    cfg = load_studio_config()
    override = cfg.get("provider_overrides", {}).get(provider_id, {}).get("binary_path", "").strip()
    if override and Path(override).expanduser().exists():
        return str(Path(override).expanduser())
    return shutil.which(spec.binary)


def _detect_version(binary_path: str) -> str:
    try:
        res = subprocess.run(
            [binary_path, "--version"],
            text=True,
            capture_output=True,
            timeout=3,
            check=False,
        )
        out = (res.stdout or res.stderr).strip().splitlines()
        return out[0][:80] if out else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _detect_authenticated(spec: ProviderSpec, binary_path: str | None) -> tuple[bool, str]:
    for env_var in spec.auth_env_vars:
        if os.environ.get(env_var):
            return True, f"Authenticated via {env_var}"
    for rel in spec.auth_files:
        if Path(rel).expanduser().exists():
            return True, f"Found local credentials ({rel})"
    if binary_path and spec.id in ("claude", "codex"):
        try:
            res = subprocess.run(
                [binary_path, *spec.auth_check_cmd[1:]],
                text=True,
                capture_output=True,
                timeout=3,
                check=False,
            )
            if res.returncode == 0 and "not logged" not in (res.stdout + res.stderr).lower():
                return True, "Signed in via CLI"
        except (OSError, subprocess.SubprocessError):
            pass
    return False, "Not signed in yet"


def inspect_provider(provider_id: str, project_root: Path | None = None) -> dict[str, Any]:
    """Inspect install, auth, MCP wiring, and override state for one CLI provider."""
    if provider_id not in PROVIDER_CATALOG:
        raise KeyError(f"Unknown provider: {provider_id}")
    spec = PROVIDER_CATALOG[provider_id]
    cfg = load_studio_config()
    override = cfg.get("provider_overrides", {}).get(provider_id, {})

    bin_path = _resolve_binary(provider_id)
    installed = bin_path is not None
    version = _detect_version(bin_path) if bin_path else ""
    authenticated, auth_detail = _detect_authenticated(spec, bin_path)

    if not installed:
        status = "not_installed"
    elif not authenticated:
        status = "needs_login"
    else:
        status = "ready"

    mcp_wired = False
    if project_root is not None:
        mcp_wired = (project_root / spec.mcp_config_path).exists()

    return {
        "id": spec.id,
        "display_name": spec.display_name,
        "binary": spec.binary,
        "installed": installed,
        "binary_path": bin_path or "",
        "version": version,
        "authenticated": authenticated,
        "auth_detail": auth_detail,
        "status": status,
        "mcp_wired": mcp_wired,
        "mcp_config_path": spec.mcp_config_path,
        "install_hint": spec.install_hint,
        "login_command": " ".join(spec.login_cmd),
        "override": override,
    }


def list_providers(project_root: Path | None = None) -> list[dict[str, Any]]:
    """Inspect all 3 first-class CLI providers (Claude, Codex, Antigravity)."""
    return [inspect_provider(pid, project_root=project_root) for pid in ("claude", "codex", "agy")]


def set_provider_override(
    provider_id: str,
    binary_path: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Save optional custom binary path or base URL override for a provider."""
    if provider_id not in PROVIDER_CATALOG:
        raise KeyError(f"Unknown provider: {provider_id}")
    cfg = load_studio_config()
    ov = cfg["provider_overrides"].setdefault(provider_id, {"binary_path": "", "base_url": ""})
    if binary_path is not None:
        ov["binary_path"] = binary_path.strip()
    if base_url is not None:
        ov["base_url"] = base_url.strip()
    save_studio_config(cfg)
    return inspect_provider(provider_id)


def build_cli_invocation(
    provider_id: str,
    prompt: str,
    project_root: Path,
    effort: str = "balanced",
    permission_mode: str = "safe_auto",
) -> dict[str, Any]:
    """Build a safe, effort-tuned headless invocation command for Claude, Codex, or Antigravity."""
    if provider_id not in PROVIDER_CATALOG:
        raise KeyError(f"Unknown provider: {provider_id}")
    spec = PROVIDER_CATALOG[provider_id]
    bin_path = _resolve_binary(provider_id) or spec.binary
    eff_flags = spec.effort_flags.get(effort, [])

    if provider_id == "claude":
        cmd = [bin_path, "-p", prompt, "--output-format", "stream-json", *eff_flags]
        if permission_mode == "full_auto":
            cmd.append("--dangerously-skip-permissions")
    elif provider_id == "codex":
        cmd = [bin_path, "exec", prompt, "--json", *eff_flags]
        if permission_mode == "safe_auto":
            cmd.extend(["--sandbox", "workspace-write"])
    else:  # agy
        cmd = [bin_path, "--print", prompt, *eff_flags]

    return {
        "provider": provider_id,
        "cwd": str(project_root.resolve()),
        "effort": effort,
        "permission_mode": permission_mode,
        "command": cmd,
    }


def build_handoff_brief(
    project_root: Path,
    from_provider: str,
    to_provider: str,
    recent_messages: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate a compact Automatic Handoff Brief when switching CLIs mid-project."""
    assembly = build_assembly(project_root)
    report = verify_assembly(assembly, project_root)
    params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
    params = params_doc.get("parameters", {})
    locked = [k for k, v in params.items() if isinstance(v, dict) and v.get("locked_by_human")]
    open_pins = list_pins(project_root, include_resolved=False)

    tail_msgs = (recent_messages or [])[-6:]
    recent_lines = [
        f"- {m.get('role', 'user').upper()} ({m.get('provider', 'human')}): {str(m.get('text', ''))[:240]}"
        for m in tail_msgs
    ]

    cutaway_png = project_root / ".tvashter" / "renders" / "cutaway.png"
    failing_checks = [c.summary for c in report.checks if c.status == "FAIL"]

    brief_text = "\n".join(
        [
            f"# Tvashter Automatic Handoff Brief ({from_provider} -> {to_provider})",
            f"Project: {assembly.project_name} ({assembly.outer_envelope_mm} mm, {assembly.total_mass_g} g)",
            f"Hardware CI: {'ALL PASS' if report.passed else 'FAILING -> ' + '; '.join(failing_checks)}",
            f"Human-Locked Parameters (DO NOT EDIT): {', '.join(locked) if locked else 'None'}",
            f"Open 3D Spatial Pins: {len(open_pins)}",
            f"Latest Cutaway Render: {cutaway_png if cutaway_png.exists() else 'Run tvashter_render()'}",
            "Recent Chat Decisions:",
            *(recent_lines if recent_lines else ["- (New project conversation)"]),
        ]
    )

    return {
        "from_provider": from_provider,
        "to_provider": to_provider,
        "project_name": assembly.project_name,
        "locked_parameters": locked,
        "failing_checks": failing_checks,
        "open_pin_count": len(open_pins),
        "cutaway_render_path": str(cutaway_png) if cutaway_png.exists() else "",
        "brief_markdown": brief_text,
    }


def run_second_opinion_audit(project_root: Path, reviewer_provider: str = "agy") -> dict[str, Any]:
    """Run an independent deterministic pre-manufacturing audit & prepare reviewer prompt."""
    assembly = build_assembly(project_root)
    report = verify_assembly(assembly, project_root)
    params_doc = load_yaml_file(project_root / "specs" / "params.yaml")
    params = params_doc.get("parameters", {})

    findings: list[dict[str, str]] = []

    for check in report.checks:
        if check.status == "FAIL":
            findings.append(
                {
                    "severity": "critical",
                    "area": check.name,
                    "message": check.summary,
                    "suggestion": f"Resolve failing Hardware CI check `{check.name}` before ordering prototypes.",
                }
            )

    # Proactive engineering & ergonomic recommendations beyond hard pass/fail checks
    wall = float(assembly.params_snapshot.get("wall_thickness_mm", 2.0))
    if 1.4 <= wall < 2.0:
        findings.append(
            {
                "severity": "advisory",
                "area": "durability",
                "message": f"Wall thickness ({wall:.1f} mm) passes minimum 1.4 mm, but >= 2.0 mm resists drop impacts much better for online 3D prints.",
                "suggestion": "Consider bumping wall_thickness_mm to 2.0–2.4 mm for drop durability.",
            }
        )

    lx, ly, lz = assembly.outer_envelope_mm
    if lz > 30.0:
        findings.append(
            {
                "severity": "advisory",
                "area": "ergonomics",
                "message": f"Height is {lz} mm — verify pocket comfort with the 3D Hand / Phone Scale Ref.",
                "suggestion": "Check whether a flatter LiPo battery allows a slimmer profile.",
            }
        )

    locked_count = sum(1 for v in params.values() if isinstance(v, dict) and v.get("locked_by_human"))
    if locked_count == 0:
        findings.append(
            {
                "severity": "info",
                "area": "human_locks",
                "message": "No dimensions are human-locked yet.",
                "suggestion": "Lock outer dimensions you already love so future AI edits only adjust internals.",
            }
        )

    if not findings:
        findings.append(
            {
                "severity": "ok",
                "area": "overall",
                "message": "No critical collisions, clearances, or durability risks detected.",
                "suggestion": "Ready for visual cutaway inspection and prototype export.",
            }
        )

    reviewer_prompt = (
        f"Act as an independent hardware design reviewer ({reviewer_provider}). "
        f"Inspect {assembly.project_name}, view .tvashter/renders/iso.png and cutaway.png, "
        f"review these deterministic findings ({len(findings)}), and highlight any ergonomic, "
        f"assembly, thermal, or online-manufacturing risks before ordering."
    )

    return {
        "reviewer_provider": reviewer_provider,
        "project_name": assembly.project_name,
        "passed_hard_checks": report.passed,
        "findings": findings,
        "reviewer_prompt": reviewer_prompt,
    }
