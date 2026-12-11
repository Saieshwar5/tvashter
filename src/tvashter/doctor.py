"""Linux & Arch environment health checker (`tvashter doctor`)."""

from __future__ import annotations

import importlib.util
import platform
import shutil
import sys
from pathlib import Path
from typing import Any

from .agents.providers import list_providers

ENGINEERING_TOOLS: list[dict[str, str]] = [
    {"id": "git", "category": "core", "binary": "git", "arch_hint": "sudo pacman -S git"},
    {"id": "tmux", "category": "core", "binary": "tmux", "arch_hint": "sudo pacman -S tmux"},
    {"id": "uv", "category": "core", "binary": "uv", "arch_hint": "sudo pacman -S uv"},
    {"id": "freecad", "category": "mcad", "binary": "freecad", "arch_hint": "sudo pacman -S freecad"},
    {"id": "kicad-cli", "category": "ecad", "binary": "kicad-cli", "arch_hint": "sudo pacman -S kicad"},
    {"id": "orca-slicer", "category": "cam", "binary": "orca-slicer", "arch_hint": "yay -S orca-slicer-bin"},
    {"id": "blender", "category": "render", "binary": "blender", "arch_hint": "sudo pacman -S blender"},
    {"id": "gmsh", "category": "cae", "binary": "gmsh", "arch_hint": "sudo pacman -S gmsh"},
    {"id": "calculix", "category": "cae", "binary": "ccx", "arch_hint": "yay -S calculix"},
    {"id": "pdftotext", "category": "ecad", "binary": "pdftotext", "arch_hint": "sudo pacman -S poppler"},
    {"id": "podman", "category": "containers", "binary": "podman", "arch_hint": "sudo pacman -S podman"},
    {"id": "docker", "category": "containers", "binary": "docker", "arch_hint": "sudo pacman -S docker"},
]

PYTHON_EXTRAS: list[dict[str, str]] = [
    {"id": "fastapi", "module": "fastapi", "install_hint": "uv pip install fastapi uvicorn"},
    {"id": "pillow", "module": "PIL", "install_hint": "uv pip install pillow"},
    {"id": "pyyaml", "module": "yaml", "install_hint": "uv pip install PyYAML (optional; built-in fallback active)"},
    {"id": "numpy", "module": "numpy", "install_hint": "pip install 'tvashter[science]'"},
    {"id": "scipy", "module": "scipy", "install_hint": "pip install 'tvashter[science]' (3D FVM thermal PDE)"},
    {"id": "manifold3d", "module": "manifold3d", "install_hint": "pip install 'tvashter[cad]' (watertight C++ CSG)"},
    {"id": "trimesh", "module": "trimesh", "install_hint": "pip install 'tvashter[cad]'"},
    {"id": "build123d", "module": "build123d", "install_hint": "pip install 'tvashter[cad]' (OpenCascade B-rep)"},
    {"id": "mujoco", "module": "mujoco", "install_hint": "pip install 'tvashter[physics]' (rigid-body dynamics)"},
    {"id": "websockets", "module": "websockets", "install_hint": "pip install 'tvashter[collab]'"},
]


def run_doctor(project_root: Path | None = None) -> dict[str, Any]:
    """Inspect OS, Python libraries, AI CLIs, and optional Linux hardware engines."""
    tools_status: list[dict[str, Any]] = []
    for t in ENGINEERING_TOOLS:
        path = shutil.which(t["binary"])
        tools_status.append(
            {
                "id": t["id"],
                "category": t["category"],
                "installed": path is not None,
                "path": path or "",
                "arch_hint": t["arch_hint"],
            }
        )

    py_status: list[dict[str, Any]] = []
    for p in PYTHON_EXTRAS:
        avail = importlib.util.find_spec(p["module"]) is not None
        py_status.append(
            {
                "id": p["id"],
                "installed": avail,
                "install_hint": p["install_hint"],
            }
        )

    providers = list_providers(project_root=project_root)
    return {
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "providers": providers,
        "python_packages": py_status,
        "linux_tools": tools_status,
        "ready_provider_count": sum(1 for pr in providers if pr["status"] == "ready"),
    }
