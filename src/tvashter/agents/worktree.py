"""Git worktree manager for safe parallel multi-agent design variants."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any


def _sanitize_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip()).strip("-")
    if not cleaned:
        raise ValueError("Variant name must contain letters or digits.")
    return cleaned


def _run_git(project_root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(project_root),
        text=True,
        capture_output=True,
        check=False,
    )


def create_variant_worktree(project_root: Path, variant_name: str, agent: str = "any") -> dict[str, Any]:
    """Create an isolated Git worktree under ``.tvashter/worktrees/<variant>``."""
    safe = _sanitize_name(variant_name)
    branch = f"tvashter/variant-{safe}"
    wt_dir = project_root / ".tvashter" / "worktrees" / safe
    wt_dir.parent.mkdir(parents=True, exist_ok=True)

    res = _run_git(project_root, ["worktree", "add", "-b", branch, str(wt_dir)])
    if res.returncode != 0:
        raise RuntimeError(f"git worktree add failed: {res.stderr.strip() or res.stdout.strip()}")

    return {
        "variant": safe,
        "agent": agent,
        "branch": branch,
        "path": str(wt_dir),
    }


def list_variant_worktrees(project_root: Path) -> list[dict[str, str]]:
    """List active Tvashter variant worktrees."""
    res = _run_git(project_root, ["worktree", "list", "--porcelain"])
    if res.returncode != 0:
        return []

    variants: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in res.stdout.splitlines():
        if not line.strip():
            if current.get("branch", "").startswith("refs/heads/tvashter/variant-"):
                variants.append(current)
            current = {}
            continue
        if line.startswith("worktree "):
            current["path"] = line[len("worktree ") :].strip()
        elif line.startswith("branch "):
            current["branch"] = line[len("branch ") :].strip()
        elif line.startswith("HEAD "):
            current["head"] = line[len("HEAD ") :].strip()

    if current.get("branch", "").startswith("refs/heads/tvashter/variant-"):
        variants.append(current)
    return variants


def remove_variant_worktree(project_root: Path, variant_name: str) -> dict[str, str]:
    """Remove an isolated variant worktree and its temporary branch."""
    safe = _sanitize_name(variant_name)
    branch = f"tvashter/variant-{safe}"
    wt_dir = project_root / ".tvashter" / "worktrees" / safe

    res = _run_git(project_root, ["worktree", "remove", "--force", str(wt_dir)])
    if res.returncode != 0:
        raise RuntimeError(f"git worktree remove failed: {res.stderr.strip() or res.stdout.strip()}")
    _run_git(project_root, ["branch", "-D", branch])
    return {"removed_variant": safe, "branch": branch}
