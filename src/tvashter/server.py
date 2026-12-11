"""Local FastAPI Studio Daemon powering the interactive Tvashter Workbench UI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from . import __version__
from .agents.sync import sync_agent_configs
from .agents.worktree import list_variant_worktrees
from .engine import build_assembly, export_assembly, measure_parts, render_views, verify_assembly
from .pins import create_pin, list_pins, resolve_pin
from .workspace import set_param_lock, update_params
from .yaml_io import load_yaml_file


class ParamUpdateRequest(BaseModel):
    updates: dict[str, Any]
    actor: str = "human"


class LockToggleRequest(BaseModel):
    key: str
    locked: bool


class PinCreateRequest(BaseModel):
    part_id: str
    note: str
    point_mm: list[float] | None = None
    semantic_tag: str = ""
    source_file: str = "mech/assembly.py"


class PinResolveRequest(BaseModel):
    resolution_note: str = ""


class MeasureRequest(BaseModel):
    part_a: str
    part_b: str


def create_app(project_root: Path) -> FastAPI:
    """Build the FastAPI local Studio daemon for a given Tvashter product directory."""
    root = project_root.resolve()
    web_html = Path(__file__).resolve().parent / "web" / "index.html"

    app = FastAPI(title="Tvashter Studio Daemon", version=__version__)

    def _full_snapshot(do_render: bool = True) -> dict[str, Any]:
        assembly = build_assembly(root)
        exports = export_assembly(assembly, root)
        report = verify_assembly(assembly, root)
        renders = render_views(assembly, root, report=report) if do_render else {}
        params_doc = load_yaml_file(root / "specs" / "params.yaml")
        reqs_doc = load_yaml_file(root / "specs" / "requirements.yaml")
        return {
            "version": __version__,
            "project_root": str(root),
            "project_name": assembly.project_name,
            "assembly": assembly.to_meta_dict(),
            "verification": report.to_dict(),
            "parameters": params_doc.get("parameters", {}),
            "requirements": reqs_doc.get("requirements", {}),
            "exports": exports,
            "renders": renders,
            "pins": list_pins(root, include_resolved=False),
            "variants": list_variant_worktrees(root),
            "agent_configs": {
                "claude": (root / ".mcp.json").exists() and (root / "CLAUDE.md").exists(),
                "codex": (root / ".codex" / "config.toml").exists() and (root / "AGENTS.md").exists(),
                "antigravity": (root / ".agents" / "mcp_config.json").exists() and (root / "GEMINI.md").exists(),
            },
        }

    @app.get("/", response_class=HTMLResponse)
    def serve_ui() -> HTMLResponse:
        return HTMLResponse(web_html.read_text(encoding="utf-8"))

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        return _full_snapshot(do_render=True)

    @app.post("/api/build")
    def api_build() -> dict[str, Any]:
        return _full_snapshot(do_render=True)

    @app.post("/api/params")
    def api_update_params(req: ParamUpdateRequest) -> dict[str, Any]:
        try:
            update_params(root, req.updates, actor=req.actor)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _full_snapshot(do_render=True)

    @app.post("/api/params/lock")
    def api_set_lock(req: LockToggleRequest) -> dict[str, Any]:
        try:
            set_param_lock(root, req.key, req.locked)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return _full_snapshot(do_render=False)

    @app.get("/api/pins")
    def api_list_pins(include_resolved: bool = False) -> dict[str, Any]:
        return {"pins": list_pins(root, include_resolved=include_resolved)}

    @app.post("/api/pins")
    def api_create_pin(req: PinCreateRequest) -> dict[str, Any]:
        pin = create_pin(
            root,
            part_id=req.part_id,
            note=req.note,
            point_mm=req.point_mm,
            semantic_tag=req.semantic_tag,
            source_file=req.source_file,
        )
        return {"pin": pin, "pins": list_pins(root, include_resolved=False)}

    @app.post("/api/pins/{pin_id}/resolve")
    def api_resolve_pin(pin_id: str, req: PinResolveRequest) -> dict[str, Any]:
        try:
            resolved = resolve_pin(root, pin_id, req.resolution_note)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"pin": resolved, "pins": list_pins(root, include_resolved=False)}

    @app.post("/api/measure")
    def api_measure(req: MeasureRequest) -> dict[str, Any]:
        assembly = build_assembly(root)
        try:
            return measure_parts(assembly, req.part_a, req.part_b)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sync-agents")
    def api_sync_agents() -> dict[str, Any]:
        return {"synced": sync_agent_configs(root)}

    @app.get("/api/renders/{view_name}.png")
    def api_render_png(view_name: str) -> FileResponse:
        if view_name not in ("iso", "cutaway", "front", "top"):
            raise HTTPException(status_code=404, detail="Unknown view")
        png_path = root / ".tvashter" / "renders" / f"{view_name}.png"
        if not png_path.exists():
            assembly = build_assembly(root)
            report = verify_assembly(assembly, root)
            render_views(assembly, root, report=report, views=[view_name])
        return FileResponse(png_path, media_type="image/png")

    @app.get("/api/export/{fmt}")
    def api_export_file(fmt: str) -> FileResponse:
        if fmt == "glb":
            path = root / ".tvashter" / "build" / "assembly.glb"
            media = "model/gltf-binary"
            filename = "assembly.glb"
        elif fmt == "stl":
            path = root / ".tvashter" / "build" / "enclosure.stl"
            media = "model/stl"
            filename = "enclosure.stl"
        else:
            raise HTTPException(status_code=404, detail="Unsupported export format")
        if not path.exists():
            assembly = build_assembly(root)
            export_assembly(assembly, root)
        return FileResponse(path, media_type=media, filename=filename)

    return app
