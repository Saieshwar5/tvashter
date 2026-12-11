"""Clean external desktop pro-tool launcher (Open in FreeCAD, Blender, or KiCad)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

TOOL_SPECS: dict[str, dict[str, Any]] = {
    "freecad": {
        "display_name": "FreeCAD",
        "binaries": ["freecad", "FreeCAD", "freecadcmd"],
        "target_rel": ".tvashter/build/assembly.step",
        "install_arch": "sudo pacman -S freecad",
    },
    "blender": {
        "display_name": "Blender",
        "binaries": ["blender"],
        "target_rel": ".tvashter/build/assembly.glb",
        "install_arch": "sudo pacman -S blender",
    },
    "kicad": {
        "display_name": "KiCad",
        "binaries": ["kicad", "pcbnew"],
        "target_rel": "elec/kicad/main.kicad_pcb",
        "install_arch": "sudo pacman -S kicad",
    },
}


def launch_external_tool(app_name: str, project_root: Path, execute: bool = False) -> dict[str, Any]:
    """Resolve and optionally launch FreeCAD, Blender, or KiCad on the active product file."""
    key = app_name.strip().lower()
    if key not in TOOL_SPECS:
        raise KeyError(f"Unsupported desktop tool {app_name!r}. Supported: {list(TOOL_SPECS)}")

    spec = TOOL_SPECS[key]
    binary_path = None
    for candidate in spec["binaries"]:
        found = shutil.which(candidate)
        if found:
            binary_path = found
            break

    target_file = (project_root / spec["target_rel"]).resolve()
    command = [binary_path or spec["binaries"][0], str(target_file)]
    launched = False

    if execute and binary_path and target_file.exists():
        subprocess.Popen(
            command,
            cwd=str(project_root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        launched = True

    return {
        "app": key,
        "display_name": spec["display_name"],
        "installed": binary_path is not None,
        "binary_path": binary_path or "",
        "target_file": str(target_file),
        "target_exists": target_file.exists(),
        "command": command,
        "launched": launched,
        "install_hint": spec["install_arch"],
    }
