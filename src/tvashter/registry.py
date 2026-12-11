"""Global Tvashter Studio registry, multi-project index, theme settings, and My Design Rules."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .yaml_io import dump_yaml_file, load_yaml_file


def get_studio_home() -> Path:
    """Return the global Tvashter config directory (respecting ``TVASHTER_HOME``)."""
    override = os.environ.get("TVASHTER_HOME")
    base = Path(override).expanduser() if override else (Path.home() / ".tvashter")
    base.mkdir(parents=True, exist_ok=True)
    return base


def _default_studio_config() -> dict[str, Any]:
    return {
        "version": "0.2",
        "appearance": {
            "theme": "obsidian_forge",  # "obsidian_forge" | "neutral_matte"
            "units_display": "mm",      # "mm" | "in" (internal is ALWAYS metric mm/g/C)
            "chat_side": "left",        # "left" | "right" relative to 3D workspace
            "sidebar_collapsed": False,
            "ui_mode": "pro",           # "beginner" | "pro"
            "onboarding_completed": False,
        },
        "defaults": {
            "provider": "claude",
            "effort": "balanced",       # "fast" | "balanced" | "deep"
            "permission_mode": "safe_auto",  # "safe_auto" | "supervised" | "full_auto"
            "max_autofix_retries": 3,
            "autonomy_mode": "milestone_gates",  # "co_pilot" | "milestone_gates" | "full_auto"
        },
        "global_design_rules": [
            "Use metric millimeters internally for all dimensions and clearances.",
            "Prefer USB-C over legacy USB connectors and include safe ESD/charging clearance.",
            "Maintain at least 1.4 mm minimum wall thickness for printable enclosures.",
        ],
        "provider_overrides": {
            "claude": {"binary_path": "", "base_url": ""},
            "codex": {"binary_path": "", "base_url": ""},
            "agy": {"binary_path": "", "base_url": ""},
        },
        "projects": [],
    }


def _config_path() -> Path:
    return get_studio_home() / "studio.json"


def load_studio_config() -> dict[str, Any]:
    """Load global Tvashter studio config, merging defaults cleanly."""
    path = _config_path()
    defaults = _default_studio_config()
    if not path.exists():
        path.write_text(json.dumps(defaults, indent=2) + "\n", encoding="utf-8")
        return defaults
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return defaults
    # Merge top-level sections safely
    for section in ("appearance", "defaults", "provider_overrides"):
        merged = dict(defaults[section])
        if isinstance(loaded.get(section), dict):
            merged.update(loaded[section])
        loaded[section] = merged
    loaded.setdefault("global_design_rules", list(defaults["global_design_rules"]))
    loaded.setdefault("projects", [])
    return loaded


def save_studio_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Persist global studio config atomically."""
    path = _config_path()
    path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return cfg


def register_project(project_root: Path, name: str | None = None, template: str = "smart-enclosure") -> dict[str, Any]:
    """Register or update a physical product workspace in the Studio Home Gallery."""
    root = project_root.resolve()
    cfg = load_studio_config()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    proj_name = name or root.name
    if (root / "tvashter.yaml").exists():
        manifest = load_yaml_file(root / "tvashter.yaml")
        proj_meta = manifest.get("project", {})
        proj_name = name or str(proj_meta.get("name", proj_name))
        template = str(proj_meta.get("template", template))

    projects: list[dict[str, Any]] = [
        p for p in cfg.get("projects", []) if Path(p.get("root", "")).resolve() != root
    ]
    entry = {
        "id": root.name.lower().replace(" ", "-"),
        "name": proj_name,
        "root": str(root),
        "template": template,
        "updated_at": now,
    }
    projects.insert(0, entry)
    cfg["projects"] = projects
    save_studio_config(cfg)
    return entry


def list_registered_projects() -> list[dict[str, Any]]:
    """Return registered projects that still exist on disk."""
    cfg = load_studio_config()
    valid: list[dict[str, Any]] = []
    for item in cfg.get("projects", []):
        p = Path(item.get("root", ""))
        if p.exists() and (p / "tvashter.yaml").exists():
            valid.append(item)
    return valid


def update_appearance(updates: dict[str, Any]) -> dict[str, Any]:
    """Update visual theme, display units, or panel layout preferences."""
    cfg = load_studio_config()
    app = cfg["appearance"]
    if "theme" in updates and updates["theme"] in ("obsidian_forge", "neutral_matte"):
        app["theme"] = updates["theme"]
    if "units_display" in updates and updates["units_display"] in ("mm", "in"):
        app["units_display"] = updates["units_display"]
    if "chat_side" in updates and updates["chat_side"] in ("left", "right"):
        app["chat_side"] = updates["chat_side"]
    if "sidebar_collapsed" in updates:
        app["sidebar_collapsed"] = bool(updates["sidebar_collapsed"])
    if "ui_mode" in updates and updates["ui_mode"] in ("beginner", "pro"):
        app["ui_mode"] = updates["ui_mode"]
    if "onboarding_completed" in updates:
        app["onboarding_completed"] = bool(updates["onboarding_completed"])
    save_studio_config(cfg)
    return app


def get_design_rules(project_root: Path | None = None) -> dict[str, list[str]]:
    """Return both Global and Per-Project plain-English My Design Rules."""
    cfg = load_studio_config()
    global_rules = [str(r) for r in cfg.get("global_design_rules", [])]
    project_rules: list[str] = []
    if project_root is not None:
        rules_file = project_root / "specs" / "design_rules.yaml"
        if rules_file.exists():
            data = load_yaml_file(rules_file)
            project_rules = [str(r) for r in data.get("rules", [])]
    return {"global": global_rules, "project": project_rules}


def save_design_rules(
    global_rules: list[str] | None = None,
    project_rules: list[str] | None = None,
    project_root: Path | None = None,
) -> dict[str, list[str]]:
    """Persist Global and/or Per-Project My Design Rules."""
    cfg = load_studio_config()
    if global_rules is not None:
        cfg["global_design_rules"] = [r.strip() for r in global_rules if r.strip()]
        save_studio_config(cfg)
    if project_rules is not None and project_root is not None:
        cleaned = [r.strip() for r in project_rules if r.strip()]
        dump_yaml_file(project_root / "specs" / "design_rules.yaml", {"rules": cleaned})
    return get_design_rules(project_root)
