"""Product workspace initialization, discovery, and Human-Lock-safe parameter management."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .agents.sync import sync_agent_configs
from .registry import register_project
from .yaml_io import dump_yaml_file, load_yaml_file


def find_project_root(start: Path | None = None) -> Path:
    """Walk upwards from ``start`` until ``tvashter.yaml`` is found."""
    cur = (start or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / "tvashter.yaml").exists():
            return candidate
    raise FileNotFoundError(
        f"No tvashter.yaml found starting from {cur}. Run `tvashter init <dir>` first."
    )


def init_project(
    target_dir: Path,
    name: str | None = None,
    template: str = "smart-enclosure",
    empty_workspace: bool = False,
) -> dict[str, Any]:
    """Scaffold a complete, runnable Tvashter physical product workspace."""
    root = target_dir.resolve()
    project_name = name or root.name

    for rel in (
        "specs",
        "mech",
        "mech/imports",
        "elec/datasheets",
        "tests",
        "lab",
        ".tvashter/build",
        ".tvashter/renders",
        ".tvashter/pins",
        ".tvashter/snapshots",
    ):
        (root / rel).mkdir(parents=True, exist_ok=True)

    dump_yaml_file(
        root / "tvashter.yaml",
        {
            "version": "0.2",
            "project": {
                "name": project_name,
                "template": "empty" if empty_workspace else template,
                "built": not empty_workspace,
                "units": "mm",
            },
            "agents": ["claude", "codex", "antigravity"],
        },
    )

    # Tailored requirements & parameters per physical product domain template
    if template == "desk-lamp" and not empty_workspace:
        req_payload = {
            "requirements": {
                "max_mass_g": 1200.0,
                "min_wall_thickness_mm": 1.8,
                "min_internal_clearance_mm": 1.0,
                "max_port_misalignment_mm": 0.5,
                "max_envelope_mm": {"length_x": 180.0, "depth_y": 180.0, "height_z": 320.0},
            }
        }
        param_payload = {
            "parameters": {
                "base_diameter_mm": {"value": 110.0, "min": 80.0, "max": 160.0, "step": 2.0, "unit": "mm", "label": "Base Diameter", "locked_by_human": False},
                "base_height_mm": {"value": 22.0, "min": 14.0, "max": 40.0, "step": 1.0, "unit": "mm", "label": "Base Height", "locked_by_human": False},
                "stem_height_mm": {"value": 165.0, "min": 100.0, "max": 240.0, "step": 5.0, "unit": "mm", "label": "Stem Height", "locked_by_human": False},
                "shade_diameter_mm": {"value": 125.0, "min": 80.0, "max": 170.0, "step": 5.0, "unit": "mm", "label": "Shade Diameter", "locked_by_human": False},
                "shade_height_mm": {"value": 78.0, "min": 50.0, "max": 120.0, "step": 2.0, "unit": "mm", "label": "Shade Height", "locked_by_human": False},
                "wall_thickness_mm": {"value": 3.0, "min": 1.8, "max": 6.0, "step": 0.2, "unit": "mm", "label": "Wall Thickness", "locked_by_human": False},
            }
        }
    elif template == "mini-drone-frame" and not empty_workspace:
        req_payload = {
            "requirements": {
                "max_mass_g": 260.0,
                "min_wall_thickness_mm": 2.0,
                "min_internal_clearance_mm": 1.0,
                "max_port_misalignment_mm": 0.5,
                "max_envelope_mm": {"length_x": 200.0, "depth_y": 200.0, "height_z": 65.0},
            }
        }
        param_payload = {
            "parameters": {
                "arm_span_mm": {"value": 150.0, "min": 110.0, "max": 195.0, "step": 5.0, "unit": "mm", "label": "Motor Arm Span", "locked_by_human": False},
                "body_length_mm": {"value": 56.0, "min": 42.0, "max": 80.0, "step": 2.0, "unit": "mm", "label": "Body Length", "locked_by_human": False},
                "body_width_mm": {"value": 40.0, "min": 32.0, "max": 58.0, "step": 2.0, "unit": "mm", "label": "Body Width", "locked_by_human": False},
                "wall_thickness_mm": {"value": 3.5, "min": 2.0, "max": 6.0, "step": 0.5, "unit": "mm", "label": "Frame Plate Thickness", "locked_by_human": False},
            }
        }
    elif template == "robot-arm-link" and not empty_workspace:
        req_payload = {
            "requirements": {
                "max_mass_g": 450.0,
                "min_wall_thickness_mm": 2.0,
                "min_internal_clearance_mm": 1.0,
                "max_port_misalignment_mm": 0.5,
                "max_envelope_mm": {"length_x": 240.0, "depth_y": 120.0, "height_z": 150.0},
            }
        }
        param_payload = {
            "parameters": {
                "link_length_mm": {"value": 130.0, "min": 80.0, "max": 180.0, "step": 5.0, "unit": "mm", "label": "Arm Link Length", "locked_by_human": False},
                "base_diameter_mm": {"value": 82.0, "min": 60.0, "max": 110.0, "step": 2.0, "unit": "mm", "label": "Base Pedestal Diameter", "locked_by_human": False},
                "wall_thickness_mm": {"value": 4.0, "min": 2.0, "max": 8.0, "step": 0.5, "unit": "mm", "label": "Structural Wall", "locked_by_human": False},
            }
        }
    elif template == "cnc-bracket" and not empty_workspace:
        req_payload = {
            "requirements": {
                "max_mass_g": 600.0,
                "min_wall_thickness_mm": 3.0,
                "min_internal_clearance_mm": 0.5,
                "max_port_misalignment_mm": 0.2,
                "max_envelope_mm": {"length_x": 120.0, "depth_y": 120.0, "height_z": 100.0},
            }
        }
        param_payload = {
            "parameters": {
                "bracket_width_mm": {"value": 62.0, "min": 50.0, "max": 100.0, "step": 2.0, "unit": "mm", "label": "Bracket Width", "locked_by_human": False},
                "bracket_depth_mm": {"value": 64.0, "min": 54.0, "max": 100.0, "step": 2.0, "unit": "mm", "label": "Bracket Depth", "locked_by_human": False},
                "bracket_height_mm": {"value": 58.0, "min": 50.0, "max": 90.0, "step": 2.0, "unit": "mm", "label": "Bracket Height", "locked_by_human": False},
                "wall_thickness_mm": {"value": 6.0, "min": 3.0, "max": 12.0, "step": 0.5, "unit": "mm", "label": "Plate Thickness", "locked_by_human": False},
                "fillet_radius_mm": {"value": 3.0, "min": 1.5, "max": 8.0, "step": 0.5, "unit": "mm", "label": "CNC Fillet Radius", "locked_by_human": False},
            }
        }
    else:
        req_payload = {
            "requirements": {
                "max_mass_g": 140.0,
                "min_wall_thickness_mm": 1.4,
                "min_internal_clearance_mm": 1.0,
                "max_port_misalignment_mm": 0.35,
                "max_envelope_mm": {
                    "length_x": 95.0,
                    "depth_y": 75.0,
                    "height_z": 36.0,
                },
            }
        }
        param_payload = {
            "parameters": {
                "case_length_mm": {
                    "value": 78.0,
                    "min": 60.0,
                    "max": 95.0,
                    "step": 1.0,
                    "unit": "mm",
                    "label": "Case Length (X)",
                    "locked_by_human": False,
                },
                "case_depth_mm": {
                    "value": 52.0,
                    "min": 42.0,
                    "max": 75.0,
                    "step": 1.0,
                    "unit": "mm",
                    "label": "Case Depth (Y)",
                    "locked_by_human": False,
                },
                "case_height_mm": {
                    "value": 24.0,
                    "min": 14.0,
                    "max": 36.0,
                    "step": 1.0,
                    "unit": "mm",
                    "label": "Case Height (Z)",
                    "locked_by_human": False,
                },
                "wall_thickness_mm": {
                    "value": 2.2,
                    "min": 0.8,
                    "max": 4.0,
                    "step": 0.1,
                    "unit": "mm",
                    "label": "Wall Thickness",
                    "locked_by_human": False,
                },
                "pcb_standoff_mm": {
                    "value": 3.0,
                    "min": 1.5,
                    "max": 6.0,
                    "step": 0.5,
                    "unit": "mm",
                    "label": "PCB Standoff Height",
                    "locked_by_human": False,
                },
                "battery_type": {
                    "value": "lipo_603450",
                    "options": ["lipo_603450", "cell_18350", "cell_18650"],
                    "label": "Battery Cell",
                    "locked_by_human": False,
                },
                "shell_material": {
                    "value": "PETG",
                    "options": ["PETG", "PLA", "ABS", "ALU6061"],
                    "label": "Enclosure Material",
                    "locked_by_human": False,
                },
                "usbc_cutout_z_offset_mm": {
                    "value": 0.0,
                    "min": -3.0,
                    "max": 3.0,
                    "step": 0.1,
                    "unit": "mm",
                    "label": "USB-C Cutout Z Offset",
                    "locked_by_human": False,
                },
            }
        }

    dump_yaml_file(root / "specs" / "requirements.yaml", req_payload)
    dump_yaml_file(root / "specs" / "params.yaml", param_payload)

    dump_yaml_file(
        root / "specs" / "interfaces.yaml",
        {
            "pcb": {
                "length_x_mm": 44.0,
                "depth_y_mm": 38.0,
                "thickness_mm": 1.6,
                "mounting_screw": "M2.5",
            },
            "usbc_port": {
                "edge": "-X",
                "width_y_mm": 9.0,
                "height_z_mm": 3.4,
                "depth_x_mm": 7.4,
            },
        },
    )

    dump_yaml_file(
        root / "lab" / "workshop_profiles.yaml",
        {
            "printer": {
                "name": "Default FDM Printer",
                "nozzle_mm": 0.4,
                "hole_shrink_compensation_mm": 0.18,
                "sliding_fit_clearance_mm": 0.25,
            }
        },
    )

    active_tpl = "smart-enclosure" if empty_workspace else template
    (root / "mech" / "assembly.py").write_text(
        '"""Parametric mechanical assembly recipe.\n'
        "\n"
        "Customize ``build_parts(params, locks, interfaces)`` to add bosses, vents,\n"
        "hinges, or custom components — Tvashter rebuilds GLB, STL, STEP, PNG renders,\n"
        "and Hardware CI checks automatically on every edit.\n"
        '"""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        "from typing import Any\n"
        "\n"
        "from tvashter.engine.geometry import build_parts_for_template\n"
        "from tvashter.schema import Box3D\n"
        "\n"
        "\n"
        "def build_parts(\n"
        "    params: dict[str, Any],\n"
        "    locks: dict[str, bool],\n"
        "    interfaces: dict[str, Any],\n"
        ") -> list[Box3D]:\n"
        f"    parts, _ = build_parts_for_template({active_tpl!r}, params, locks, interfaces)\n"
        "    return parts\n",
        encoding="utf-8",
    )

    (root / "tests" / "test_hardware_ci.py").write_text(
        '"""Project-level Hardware CI assertions runnable via `pytest`."""\n'
        "\n"
        "from pathlib import Path\n"
        "\n"
        "from tvashter.engine import build_assembly, verify_assembly\n"
        "\n"
        "\n"
        "def test_hardware_ci_passes() -> None:\n"
        "    root = Path(__file__).resolve().parents[1]\n"
        "    assembly = build_assembly(root)\n"
        "    report = verify_assembly(assembly, root)\n"
        "    failures = [c.summary for c in report.checks if c.status == 'FAIL']\n"
        "    assert report.passed, f'Hardware CI failed: {failures}'\n",
        encoding="utf-8",
    )

    dump_yaml_file(root / "specs" / "design_rules.yaml", {"rules": []})
    synced = sync_agent_configs(root)
    register_project(root, name=project_name, template="empty" if empty_workspace else template)
    return {
        "root": str(root),
        "project_name": project_name,
        "empty_workspace": empty_workspace,
        "synced_agents": synced,
    }


def update_params(
    project_root: Path,
    updates: dict[str, Any],
    actor: str = "agent",
) -> dict[str, Any]:
    """Update ``specs/params.yaml`` while enforcing Human Lock guardrails.

    When ``actor == "agent"``, any parameter with ``locked_by_human: true``
    raises ``PermissionError`` so AI CLIs cannot override human-locked dimensions.
    """
    params_path = project_root / "specs" / "params.yaml"
    doc = load_yaml_file(params_path)
    params = doc.get("parameters", {})

    locked_violations: list[str] = []
    unknown_keys: list[str] = []

    for key in updates:
        if key not in params:
            unknown_keys.append(key)
            continue
        spec = params[key]
        if actor == "agent" and isinstance(spec, dict) and spec.get("locked_by_human"):
            locked_violations.append(key)

    if unknown_keys:
        raise KeyError(f"Unknown parameter(s): {', '.join(unknown_keys)}")
    if locked_violations:
        raise PermissionError(
            "Cannot modify human-locked parameter(s): "
            + ", ".join(locked_violations)
            + ". Ask the human to unlock them first."
        )

    applied: dict[str, Any] = {}
    for key, new_val in updates.items():
        spec = params[key]
        if isinstance(spec, dict) and "value" in spec:
            if "options" in spec and new_val not in spec["options"]:
                raise ValueError(
                    f"Invalid value {new_val!r} for {key}; allowed: {spec['options']}"
                )
            if isinstance(spec["value"], (int, float)) and not isinstance(spec["value"], bool):
                num_val = float(new_val)
                if "min" in spec and num_val < float(spec["min"]):
                    raise ValueError(f"{key}={num_val} is below min {spec['min']}")
                if "max" in spec and num_val > float(spec["max"]):
                    raise ValueError(f"{key}={num_val} exceeds max {spec['max']}")
                spec["value"] = round(num_val, 3)
            else:
                spec["value"] = new_val
            applied[key] = spec["value"]
        else:
            params[key] = new_val
            applied[key] = new_val

    doc["parameters"] = params
    dump_yaml_file(params_path, doc)
    return {"applied": applied, "parameters": params}


def set_param_lock(project_root: Path, key: str, locked: bool) -> dict[str, Any]:
    """Toggle a parameter's ``locked_by_human`` ownership flag."""
    params_path = project_root / "specs" / "params.yaml"
    doc = load_yaml_file(params_path)
    params = doc.get("parameters", {})
    if key not in params or not isinstance(params[key], dict):
        raise KeyError(f"Unknown parameter: {key}")
    params[key]["locked_by_human"] = bool(locked)
    dump_yaml_file(params_path, doc)
    return {"key": key, "locked_by_human": bool(locked)}
