"""Local FastAPI Studio Daemon powering the interactive 3-Panel Tvashter Workbench UI."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import re
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from . import __version__
from .agents.cofounder import handle_chat_turn
from .agents.providers import (
    build_handoff_brief,
    list_providers,
    run_second_opinion_audit,
    set_provider_override,
)
from .agents.sync import sync_agent_configs
from .agents.worktree import list_variant_worktrees
from .chat_store import (
    append_chat_message,
    compare_snapshots,
    create_snapshot,
    list_snapshots,
    load_chat,
    restore_snapshot,
)
from .doctor import run_doctor
from .engine import build_assembly, export_assembly, measure_parts, render_views, verify_assembly
from .engine.geometry import MATERIAL_SWATCHES
from .pins import create_pin, get_pin_sketch_path, list_pins, resolve_pin
from .registry import (
    get_design_rules,
    list_registered_projects,
    load_studio_config,
    register_project,
    save_design_rules,
    update_appearance,
)
from .workspace import init_project, set_param_lock, update_params
from .yaml_io import dump_yaml_file, load_yaml_file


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
    kind: str = "pin"
    camera_angle: dict[str, Any] | None = None
    sketch_data_url: str = ""
    area_bounds_mm: list[list[float]] | None = None
    move_target_mm: list[float] | None = None


class PinResolveRequest(BaseModel):
    resolution_note: str = ""


class MeasureRequest(BaseModel):
    part_a: str
    part_b: str


class ProjectCreateRequest(BaseModel):
    name: str
    empty_workspace: bool = True
    template: str = "smart-enclosure"


class ProjectSelectRequest(BaseModel):
    path: str


class ChatSendRequest(BaseModel):
    message: str
    provider: str = "claude"
    effort: str = "balanced"
    attachments: list[dict[str, Any]] = []
    use_live_cli: bool = False


class SnapshotCreateRequest(BaseModel):
    label: str = "Manual checkpoint"
    author: str = "human"


class ProviderOverrideRequest(BaseModel):
    binary_path: str | None = None
    api_base_url: str | None = None
    default_model: str | None = None


class AuditRequest(BaseModel):
    reviewer_provider: str = "codex"
    author_provider: str = "claude"


class RulesUpdateRequest(BaseModel):
    scope: str = "global"  # "global" | "project"
    rules: list[str]


class AppearanceUpdateRequest(BaseModel):
    theme: str | None = None
    chat_side: str | None = None
    units: str | None = None
    ui_mode: str | None = None
    onboarding_completed: bool | None = None


class PartMaterialRequest(BaseModel):
    part_id: str
    swatch: str
    color_hex: str | None = None


class _EventHub:
    """Broadcast live Studio updates to connected WebSocket clients."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        message = json.dumps({"type": event_type, "payload": payload})
        for ws in list(self._clients):
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    def notify(self, event_type: str, payload: dict[str, Any]) -> None:
        if not self._clients:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.broadcast(event_type, payload))
        except RuntimeError:
            pass


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-")
    return slug or "tvashter-project"


def create_app(project_root: Path, *, mcp_rate_limit: int | None = None) -> FastAPI:
    """Build the FastAPI local Studio daemon for a given Tvashter product directory."""
    initial_root = project_root.resolve()
    state: dict[str, Path] = {"active_root": initial_root, "projects_base": initial_root.parent}
    web_html = Path(__file__).resolve().parent / "web" / "index.html"
    from .collab import CollabHub

    hub = _EventHub()
    collab_hub = CollabHub()

    # Ensure initial project is in the Studio registry
    if (initial_root / "tvashter.yaml").exists():
        manifest = load_yaml_file(initial_root / "tvashter.yaml")
        proj = manifest.get("project", {}) if isinstance(manifest, dict) else {}
        register_project(
            initial_root,
            name=str(proj.get("name", initial_root.name)),
            template=str(proj.get("template", "smart-enclosure")),
        )

    from .watcher import WorkspaceWatcher

    def _root() -> Path:
        return state["active_root"]

    watcher = WorkspaceWatcher(
        get_root=_root,
        on_change=lambda files: hub.notify("fs_changed", {"files": files, "project_root": str(_root())}),
    )

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        watcher.start()
        try:
            yield
        finally:
            await watcher.stop()

    app = FastAPI(title="Tvashter Studio Daemon", version=__version__, lifespan=_lifespan)
    started_at = time.monotonic()
    metrics_state: dict[str, int] = {
        "http_requests_total": 0,
        "http_errors_total": 0,
        "mcp_requests_total": 0,
    }

    @app.middleware("http")
    async def _metrics_middleware(request: Request, call_next):
        metrics_state["http_requests_total"] += 1
        if request.url.path == "/mcp":
            metrics_state["mcp_requests_total"] += 1
        response = await call_next(request)
        if response.status_code >= 400:
            metrics_state["http_errors_total"] += 1
        return response

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        from .sim.native_solvers import _detect_solvers

        solvers = _detect_solvers()
        return {
            "status": "ok",
            "version": __version__,
            "uptime_seconds": round(time.monotonic() - started_at, 2),
            "active_project": _root().name,
            "ws_event_clients": len(hub._clients),
            "collab_peers": collab_hub.active_connection_count(),
            "native_solvers": {k: bool(v) for k, v in solvers.items()},
        }

    @app.get("/metrics", response_class=PlainTextResponse)
    def prometheus_metrics() -> PlainTextResponse:
        from .comments import get_review_signoff_summary

        uptime = round(time.monotonic() - started_at, 2)
        signoff = get_review_signoff_summary(_root())
        lines = [
            "# HELP tvashter_uptime_seconds Process uptime in seconds.",
            "# TYPE tvashter_uptime_seconds gauge",
            f"tvashter_uptime_seconds {uptime}",
            "# HELP tvashter_http_requests_total Total HTTP requests handled.",
            "# TYPE tvashter_http_requests_total counter",
            f"tvashter_http_requests_total {metrics_state['http_requests_total']}",
            "# HELP tvashter_http_errors_total Total HTTP 4xx/5xx responses.",
            "# TYPE tvashter_http_errors_total counter",
            f"tvashter_http_errors_total {metrics_state['http_errors_total']}",
            "# HELP tvashter_mcp_requests_total Total /mcp JSON-RPC requests.",
            "# TYPE tvashter_mcp_requests_total counter",
            f"tvashter_mcp_requests_total {metrics_state['mcp_requests_total']}",
            "# HELP tvashter_active_collab_peers Active real-time collaboration WebSocket peers.",
            "# TYPE tvashter_active_collab_peers gauge",
            f"tvashter_active_collab_peers {collab_hub.active_connection_count()}",
            "# HELP tvashter_active_ws_events Active Studio event WebSocket clients.",
            "# TYPE tvashter_active_ws_events gauge",
            f"tvashter_active_ws_events {len(hub._clients)}",
            "# HELP tvashter_open_review_comments Open 3D design-review comment threads.",
            "# TYPE tvashter_open_review_comments gauge",
            f"tvashter_open_review_comments {signoff['open_count']}",
            "# HELP tvashter_registered_projects Registered projects in Studio Home.",
            "# TYPE tvashter_registered_projects gauge",
            f"tvashter_registered_projects {len(list_registered_projects())}",
        ]
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    def _full_snapshot(do_render: bool = True) -> dict[str, Any]:
        root = _root()
        manifest = load_yaml_file(root / "tvashter.yaml")
        proj_meta = manifest.get("project", {}) if isinstance(manifest, dict) else {}
        is_empty = proj_meta.get("built") is False

        assembly = build_assembly(root)
        exports = export_assembly(assembly, root)
        report = verify_assembly(assembly, root)
        renders = render_views(assembly, root, report=report) if do_render else {}
        params_doc = load_yaml_file(root / "specs" / "params.yaml")
        reqs_doc = load_yaml_file(root / "specs" / "requirements.yaml")
        imports_dir = root / "mech" / "imports"
        imported_files = (
            sorted(p.name for p in imports_dir.iterdir() if p.is_file())
            if imports_dir.exists()
            else []
        )

        from .comments import get_review_signoff_summary, list_comments
        from .engine.emboss import list_emboss_features
        from .engine.feature_tree import load_feature_tree
        from .engine.sketch import list_sketches
        from .history import get_history_status
        from .printers import _redact_printer, list_printers

        return {
            "version": __version__,
            "project_root": str(root),
            "project_name": assembly.project_name,
            "is_empty": is_empty,
            "assembly": assembly.to_meta_dict(),
            "verification": report.to_dict(),
            "parameters": params_doc.get("parameters", {}),
            "requirements": reqs_doc.get("requirements", {}),
            "exports": exports,
            "renders": renders,
            "pins": list_pins(root, include_resolved=False),
            "chat": load_chat(root),
            "snapshots": list_snapshots(root),
            "history": get_history_status(root),
            "feature_tree": load_feature_tree(root),
            "sketches": list_sketches(root),
            "comments": list_comments(root),
            "review_signoff": get_review_signoff_summary(root),
            "collab": {
                "revision": collab_hub.get_revision(root),
                "peers": collab_hub.list_peers(root),
            },
            "printers": [_redact_printer(p) for p in list_printers()],
            "projects": list_registered_projects(),
            "providers": list_providers(project_root=root),
            "appearance": load_studio_config()["appearance"],
            "rules": get_design_rules(root),
            "material_swatches": MATERIAL_SWATCHES,
            "emboss_features": list_emboss_features(root),
            "imported_files": imported_files,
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

    @app.get("/favicon.ico")
    def serve_favicon() -> PlainTextResponse:
        return PlainTextResponse("", status_code=204)

    @app.get("/static/tvashter-webgl.js")
    def serve_webgl_vendor() -> FileResponse:
        js_path = Path(__file__).resolve().parent / "web" / "vendor" / "tvashter-webgl.js"
        if not js_path.exists():
            raise HTTPException(status_code=404, detail="WebGL vendor module not found")
        return FileResponse(js_path, media_type="application/javascript")

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket) -> None:
        await hub.connect(websocket)
        try:
            await websocket.send_text(
                json.dumps({"type": "connected", "payload": {"project_root": str(_root())}})
            )
            while True:
                msg = await websocket.receive_text()
                if msg == "ping":
                    await websocket.send_text(json.dumps({"type": "pong"}))
        except WebSocketDisconnect:
            hub.disconnect(websocket)

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        return _full_snapshot(do_render=True)

    @app.post("/api/build")
    def api_build() -> dict[str, Any]:
        snap = _full_snapshot(do_render=True)
        hub.notify("build", {"project_root": str(_root()), "passed": snap["verification"]["passed"]})
        return snap

    # ---------------- Multi-Project Gallery & Switching ----------------
    @app.get("/api/projects")
    def api_projects() -> dict[str, Any]:
        return {"projects": list_registered_projects(), "active_root": str(_root())}

    @app.post("/api/projects/create")
    def api_create_project(req: ProjectCreateRequest) -> dict[str, Any]:
        slug = _slugify(req.name)
        base = state["projects_base"]
        target = base / slug
        suffix = 2
        while target.exists() and (target / "tvashter.yaml").exists():
            target = base / f"{slug}-{suffix}"
            suffix += 1
        info = init_project(
            target,
            name=req.name.strip() or slug,
            template=req.template,
            empty_workspace=req.empty_workspace,
        )
        state["active_root"] = Path(info["root"]).resolve()
        snap = _full_snapshot(do_render=True)
        hub.notify("project_changed", {"project_root": str(_root())})
        return snap

    @app.post("/api/projects/select")
    def api_select_project(req: ProjectSelectRequest) -> dict[str, Any]:
        candidate = Path(req.path).resolve()
        if not (candidate / "tvashter.yaml").exists():
            raise HTTPException(status_code=404, detail=f"No tvashter.yaml found at {candidate}")
        state["active_root"] = candidate
        snap = _full_snapshot(do_render=True)
        hub.notify("project_changed", {"project_root": str(_root())})
        return snap

    # ---------------- Continuous Chat & Visual Snapshots ----------------
    @app.get("/api/chat")
    def api_get_chat() -> dict[str, Any]:
        return {"messages": load_chat(_root())}

    @app.post("/api/chat")
    def api_send_chat(req: ChatSendRequest) -> dict[str, Any]:
        if not req.message.strip():
            raise HTTPException(status_code=400, detail="Message cannot be empty.")
        turn = handle_chat_turn(
            _root(),
            message=req.message.strip(),
            provider_id=req.provider,
            effort=req.effort,
            attachments=req.attachments,
            use_live_cli=req.use_live_cli,
        )
        snap = _full_snapshot(do_render=False)
        hub.notify("chat", {"snapshot_id": turn["snapshot"]["id"]})
        return {"turn": turn, "state": snap}

    @app.post("/api/chat/stream")
    def api_send_chat_stream(req: ChatSendRequest) -> StreamingResponse:
        if not req.message.strip():
            raise HTTPException(status_code=400, detail="Message cannot be empty.")
        from .agents.cofounder import stream_chat_turn

        def _gen():
            for ev in stream_chat_turn(
                _root(),
                message=req.message.strip(),
                provider_id=req.provider,
                effort=req.effort,
                attachments=req.attachments,
                use_live_cli=req.use_live_cli,
            ):
                if ev["type"] == "done":
                    state_snap = _full_snapshot(do_render=False)
                    hub.notify("chat", {"snapshot_id": ev["turn"]["snapshot"]["id"]})
                    ev = {"type": "done", "turn": ev["turn"], "state": state_snap}
                yield f"data: {json.dumps(ev)}\n\n"

        return StreamingResponse(_gen(), media_type="text/event-stream")

    @app.post("/api/concepts/explore")
    def api_concepts_explore(payload: dict[str, Any]) -> dict[str, Any]:
        from .agents.concepts import explore_concept_directions

        brief = str(payload.get("brief", "")).strip() or "Smart connected physical device"
        res = explore_concept_directions(_root(), brief)
        return {"concepts": res, "state": _full_snapshot(do_render=False)}

    @app.post("/api/concepts/select")
    def api_concepts_select(payload: dict[str, Any]) -> dict[str, Any]:
        from .agents.concepts import apply_concept_direction

        res = apply_concept_direction(
            _root(),
            direction_id=str(payload.get("direction_id", "custom")),
            template=str(payload.get("template", "smart-enclosure")),
            updates=dict(payload.get("updates") or {}),
            title=str(payload.get("title", "")),
        )
        snap = _full_snapshot(do_render=False)
        hub.notify("concept_selected", {"direction_id": res["direction_id"]})
        return {"applied": res, "state": snap}

    @app.post("/api/locks/tradeoff")
    def api_locks_tradeoff(payload: dict[str, Any]) -> dict[str, Any]:
        from .agents.concepts import apply_lock_tradeoff_choice

        res = apply_lock_tradeoff_choice(
            _root(),
            choice_id=str(payload.get("choice_id", "keep_locked_compact")),
            locked_keys=list(payload.get("locked_keys") or []),
            updates=dict(payload.get("updates") or {}),
        )
        snap = _full_snapshot(do_render=False)
        hub.notify("lock_tradeoff", {"choice_id": payload.get("choice_id")})
        return {"result": res, "state": snap}

    @app.get("/api/snapshots")
    def api_list_snapshots() -> dict[str, Any]:
        return {"snapshots": list_snapshots(_root())}

    @app.post("/api/snapshots")
    def api_create_snapshot(req: SnapshotCreateRequest) -> dict[str, Any]:
        snap = create_snapshot(_root(), label=req.label, provider=req.author)
        hub.notify("snapshot", {"snapshot_id": snap["id"]})
        return {"snapshot": snap, "snapshots": list_snapshots(_root())}

    @app.post("/api/snapshots/{snapshot_id}/restore")
    def api_restore_snapshot(snapshot_id: str) -> dict[str, Any]:
        try:
            restored = restore_snapshot(_root(), snapshot_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        state_snap = _full_snapshot(do_render=True)
        hub.notify("snapshot_restored", {"snapshot_id": snapshot_id})
        return {"restored": restored, "state": state_snap}

    @app.get("/api/snapshots/{snapshot_id}/compare")
    def api_compare_snapshot(snapshot_id: str) -> dict[str, Any]:
        try:
            return compare_snapshots(_root(), snapshot_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # ---------------- Parameters, Locks & Material Swatches ----------------
    @app.post("/api/params")
    def api_update_params(req: ParamUpdateRequest) -> dict[str, Any]:
        from .history import ensure_baseline_history, record_history_point

        root = _root()
        ensure_baseline_history(root, label="Before parameter edit")
        try:
            update_params(root, req.updates, actor=req.actor)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        record_history_point(root, label="Params: " + ", ".join(sorted(req.updates.keys()))[:48])
        snap = _full_snapshot(do_render=True)
        hub.notify("params_updated", {"updates": req.updates})
        return snap

    @app.post("/api/params/lock")
    def api_set_lock(req: LockToggleRequest) -> dict[str, Any]:
        try:
            set_param_lock(_root(), req.key, req.locked)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        snap = _full_snapshot(do_render=False)
        hub.notify("lock_toggled", {"key": req.key, "locked": req.locked})
        return snap

    @app.post("/api/parts/material")
    def api_set_part_material(req: PartMaterialRequest) -> dict[str, Any]:
        root = _root()
        swatch_key = req.swatch.upper()
        if swatch_key not in MATERIAL_SWATCHES:
            raise HTTPException(status_code=400, detail=f"Unknown material swatch: {req.swatch}")
        mat_path = root / "specs" / "part_materials.yaml"
        doc = load_yaml_file(mat_path) if mat_path.exists() else {"materials": {}}
        mats = doc.get("materials") if isinstance(doc.get("materials"), dict) else {}
        sw = MATERIAL_SWATCHES[swatch_key]
        mats[req.part_id] = {
            "swatch": swatch_key,
            "label": sw["label"],
            "color_hex": req.color_hex or sw["color_hex"],
            "density_g_cm3": sw["density_g_cm3"],
        }
        doc["materials"] = mats
        dump_yaml_file(mat_path, doc)
        snap = _full_snapshot(do_render=True)
        hub.notify("material_updated", {"part_id": req.part_id, "swatch": swatch_key})
        return snap

    @app.get("/api/parts/emboss")
    def api_list_emboss() -> dict[str, Any]:
        from .engine.emboss import list_emboss_features

        return {"features": list_emboss_features(_root())}

    @app.post("/api/parts/emboss")
    def api_add_emboss(payload: dict[str, Any]) -> dict[str, Any]:
        from .engine.emboss import add_emboss_feature

        try:
            feat = add_emboss_feature(
                _root(),
                part_id=str(payload["part_id"]),
                face=str(payload.get("face", "top")),
                text=str(payload.get("text", "")),
                svg_content=str(payload.get("svg_content", "")),
                depth_mm=float(payload.get("depth_mm", 0.8)),
                height_mm=float(payload.get("height_mm", 6.0)),
                stroke_width_mm=float(payload.get("stroke_width_mm", 0.9)),
                offset_u_mm=float(payload.get("offset_u_mm", 0.0)),
                offset_v_mm=float(payload.get("offset_v_mm", 0.0)),
                color_hex=payload.get("color_hex"),
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        snap = _full_snapshot(do_render=True)
        hub.notify("emboss_added", {"feature_id": feat["id"], "part_id": feat["part_id"]})
        return {"feature": feat, "state": snap}

    @app.delete("/api/parts/emboss/{feature_id}")
    def api_delete_emboss(feature_id: str) -> dict[str, Any]:
        from .engine.emboss import remove_emboss_feature

        removed = remove_emboss_feature(_root(), feature_id)
        if not removed:
            raise HTTPException(status_code=404, detail=f"Emboss feature not found: {feature_id}")
        snap = _full_snapshot(do_render=True)
        hub.notify("emboss_removed", {"feature_id": feature_id})
        return {"removed": True, "state": snap}

    # ---------------- 6 Visual Guidance Tools (Pins / Sketches / Areas / Ghost Moves) ----------------
    @app.get("/api/pins")
    def api_list_pins(include_resolved: bool = False) -> dict[str, Any]:
        return {"pins": list_pins(_root(), include_resolved=include_resolved)}

    @app.post("/api/pins")
    def api_create_pin(req: PinCreateRequest) -> dict[str, Any]:
        pin = create_pin(
            _root(),
            part_id=req.part_id,
            note=req.note,
            point_mm=req.point_mm,
            semantic_tag=req.semantic_tag,
            source_file=req.source_file,
            kind=req.kind,
            camera_angle=req.camera_angle,
            sketch_data_url=req.sketch_data_url,
            area_bounds_mm=req.area_bounds_mm,
            move_target_mm=req.move_target_mm,
        )
        hub.notify("pin_created", {"pin_id": pin["id"], "kind": pin["kind"]})
        return {"pin": pin, "pins": list_pins(_root(), include_resolved=False)}

    @app.post("/api/pins/sketch")
    def api_create_sketch_pin(req: PinCreateRequest) -> dict[str, Any]:
        pin = create_pin(
            _root(),
            part_id=req.part_id or "assembly",
            note=req.note or "Freehand 3D sketch overlay",
            point_mm=req.point_mm,
            semantic_tag=req.semantic_tag or "freehand_sketch",
            source_file=req.source_file,
            kind="sketch",
            camera_angle=req.camera_angle,
            sketch_data_url=req.sketch_data_url,
        )
        hub.notify("pin_created", {"pin_id": pin["id"], "kind": "sketch"})
        return {"pin": pin, "pins": list_pins(_root(), include_resolved=False)}

    @app.get("/api/pins/{pin_id}/sketch.png")
    def api_pin_sketch_png(pin_id: str) -> FileResponse:
        try:
            path = get_pin_sketch_path(_root(), pin_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FileResponse(path, media_type="image/png")

    @app.post("/api/pins/{pin_id}/resolve")
    def api_resolve_pin(pin_id: str, req: PinResolveRequest) -> dict[str, Any]:
        try:
            resolved = resolve_pin(_root(), pin_id, req.resolution_note)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        hub.notify("pin_resolved", {"pin_id": pin_id})
        return {"pin": resolved, "pins": list_pins(_root(), include_resolved=False)}

    @app.post("/api/measure")
    def api_measure(req: MeasureRequest) -> dict[str, Any]:
        assembly = build_assembly(_root())
        try:
            return measure_parts(assembly, req.part_a, req.part_b)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # ---------------- Providers, Second Opinion Audit, Rules, Appearance & Doctor ----------------
    @app.get("/api/providers")
    def api_providers() -> dict[str, Any]:
        return {"providers": list_providers(project_root=_root()), "doctor": run_doctor()}

    @app.post("/api/providers/{provider_id}/override")
    def api_provider_override(provider_id: str, req: ProviderOverrideRequest) -> dict[str, Any]:
        try:
            set_provider_override(
                provider_id,
                binary_path=req.binary_path,
                base_url=req.api_base_url,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"providers": list_providers(project_root=_root())}

    @app.post("/api/providers/{provider_id}/setup")
    def api_provider_setup(provider_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        from .agents.runner import run_provider_setup_action

        action = str(payload.get("action", "status"))
        dry_run = bool(payload.get("dry_run", False))
        try:
            res = run_provider_setup_action(provider_id, action=action, project_root=_root(), dry_run=dry_run)
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"setup": res, "providers": list_providers(project_root=_root())}

    @app.get("/api/providers/handoff")
    def api_provider_handoff(from_provider: str = "claude", to_provider: str = "codex") -> dict[str, Any]:
        return {"brief": build_handoff_brief(_root(), from_provider, to_provider, recent_messages=load_chat(_root()))}

    @app.post("/api/audit")
    def api_audit(req: AuditRequest) -> dict[str, Any]:
        from .agents.runner import run_live_second_opinion

        result = run_live_second_opinion(_root(), reviewer_provider=req.reviewer_provider, use_live_cli=False)
        findings_text = "\n".join(
            f"- [{f['severity'].upper()}] {f['area']}: {f['message']}" for f in result["findings"]
        )
        verdict = "Hard checks PASSED" if result["passed_hard_checks"] else "Action required on failing checks"
        msg = append_chat_message(
            _root(),
            role="assistant",
            text=f"Second Opinion Audit ({req.reviewer_provider.upper()}): {verdict}\n\n{findings_text}",
            provider=req.reviewer_provider,
            effort="deep",
            metadata={"audit": result},
        )
        return {"audit": result, "message": msg}

    @app.get("/api/rules")
    def api_get_rules() -> dict[str, Any]:
        return get_design_rules(_root())

    @app.post("/api/rules")
    def api_set_rules(req: RulesUpdateRequest) -> dict[str, Any]:
        root = _root()
        if req.scope == "project":
            res = save_design_rules(project_rules=req.rules, project_root=root)
        else:
            res = save_design_rules(global_rules=req.rules, project_root=root)
        sync_agent_configs(root)
        return res

    @app.get("/api/appearance")
    def api_get_appearance() -> dict[str, Any]:
        return load_studio_config()["appearance"]

    @app.post("/api/appearance")
    def api_set_appearance(req: AppearanceUpdateRequest) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        if req.theme is not None:
            updates["theme"] = req.theme
        if req.chat_side is not None:
            updates["chat_side"] = req.chat_side
        if req.units is not None:
            updates["units_display"] = req.units
        if req.ui_mode is not None:
            updates["ui_mode"] = req.ui_mode
        if req.onboarding_completed is not None:
            updates["onboarding_completed"] = req.onboarding_completed
        return update_appearance(updates)

    @app.post("/api/sync-agents")
    def api_sync_agents() -> dict[str, Any]:
        return {"synced": sync_agent_configs(_root())}

    # ---------------- Drag-and-Drop File Import ----------------
    @app.post("/api/import")
    async def api_import_file(file: UploadFile = File(...)) -> dict[str, Any]:
        root = _root()
        raw_name = Path(file.filename or "upload.bin").name
        ext = Path(raw_name).suffix.lower()
        target_dir = root / ("elec/datasheets" if ext == ".pdf" else "mech/imports")
        target_dir.mkdir(parents=True, exist_ok=True)
        dest = target_dir / raw_name
        content = await file.read()
        dest.write_bytes(content)
        hub.notify("file_imported", {"filename": raw_name, "bytes": len(content)})
        return {
            "filename": raw_name,
            "path": str(dest.relative_to(root)),
            "bytes": len(content),
        }

    # ---------------- Verified Parts Library, DFM, Templates & Desktop Launchers ----------------
    @app.get("/api/library")
    def api_library(q: str = "", category: str | None = None) -> dict[str, Any]:
        from .library import search_parts

        matches = search_parts(query=q, category=category)
        return {"count": len(matches), "parts": matches}

    @app.get("/api/templates")
    def api_templates() -> dict[str, Any]:
        from .engine import TEMPLATE_CATALOG

        return {"templates": TEMPLATE_CATALOG}

    @app.get("/api/dfm")
    def api_dfm(preset: str = "DEFAULT_FDM") -> dict[str, Any]:
        from .engine import FAB_PRESETS, run_dfm_analysis

        assembly = build_assembly(_root())
        try:
            report = run_dfm_analysis(assembly, _root(), preset=preset)
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"dfm": report, "presets": list(FAB_PRESETS.keys())}

    @app.post("/api/launch/{app_name}")
    def api_launch_tool(app_name: str, execute: bool = False) -> dict[str, Any]:
        from .engine import launch_external_tool

        try:
            return launch_external_tool(app_name, _root(), execute=execute)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # ---------------- ECAD Block Map, KiCad/JLCPCB Pack, Datasheets, Power & Firmware ----------------
    @app.get("/api/ecad/status")
    def api_ecad_status() -> dict[str, Any]:
        from .ecad import (
            analyze_power_budget,
            ensure_block_diagram,
            render_wiring_guide,
            verify_electronics,
        )

        root = _root()
        diagram = ensure_block_diagram(root)
        return {
            "diagram": diagram.get("ecad", {}),
            "wiring_guide": render_wiring_guide(diagram),
            "verification": verify_electronics(root),
            "power": analyze_power_budget(root),
        }

    @app.post("/api/ecad/mode")
    def api_ecad_mode(payload: dict[str, Any]) -> dict[str, Any]:
        from .ecad import set_ecad_mode

        mode = str(payload.get("mode", "fast_prototype"))
        try:
            doc = set_ecad_mode(_root(), mode)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        hub.notify("ecad_mode", {"mode": mode})
        return {"mode": doc["ecad"]["mode"]}

    @app.post("/api/ecad/build")
    def api_ecad_build() -> dict[str, Any]:
        from .ecad import build_kicad_and_fab_pack

        res = build_kicad_and_fab_pack(_root())
        hub.notify("ecad_built", {"passed": res["verification"]["passed"]})
        return res

    @app.get("/api/ecad/datasheets")
    def api_ecad_datasheets(q: str = "", reindex: bool = False) -> dict[str, Any]:
        from .ecad import index_datasheets, search_datasheets

        root = _root()
        if reindex:
            index_datasheets(root)
        hits = search_datasheets(root, query=q)
        return {"count": len(hits), "results": hits}

    @app.post("/api/ecad/firmware")
    def api_ecad_firmware() -> dict[str, Any]:
        from .ecad import generate_firmware

        res = generate_firmware(_root())
        hub.notify("firmware_generated", {"pin_map": res["pin_map_h"]})
        return res

    @app.post("/api/ecad/autoroute")
    def api_ecad_autoroute(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        from .ecad import autoroute_project_pcb

        grid_mm = float((payload or {}).get("grid_mm", 0.5))
        res = autoroute_project_pcb(_root(), grid_mm=grid_mm)
        hub.notify("pcb_autorouted", {"segments": res["segment_count"], "vias": res["via_count"]})
        return res

    @app.get("/api/ecad/cosim")
    def api_ecad_cosim() -> dict[str, Any]:
        from .ecad import run_pcb_mechanical_cosim

        return run_pcb_mechanical_cosim(_root())

    # ---------------- Physics Sim, Costed Multi-Tier BOM, Caliper Calibration & Studio Renders ----------------
    @app.get("/api/sim/run")
    def api_sim_run(load_n: float = 25.0, drop_height_m: float = 1.2, ambient_c: float = 25.0) -> dict[str, Any]:
        from .sim import run_kinematics_sim, run_structural_sim, run_thermal_sim

        root = _root()
        assembly = build_assembly(root)
        structural = run_structural_sim(assembly, root, load_n=load_n, drop_height_m=drop_height_m)
        thermal = run_thermal_sim(assembly, root, ambient_c=ambient_c)
        kinematics = run_kinematics_sim(assembly)
        return {
            "passed": structural["passed"] and thermal["passed"] and kinematics["passed"],
            "structural": structural,
            "thermal": thermal,
            "kinematics": kinematics,
        }

    @app.get("/api/bom")
    def api_bom(preset: str = "JLCPCB_MJF") -> dict[str, Any]:
        from .bom import generate_bom

        root = _root()
        assembly = build_assembly(root)
        return generate_bom(assembly, root, fab_preset=preset)

    @app.get("/api/suppliers/quote")
    def api_supplier_quote(preset: str = "JLCPCB_MJF", live: bool = True) -> dict[str, Any]:
        from .bom import generate_bom
        from .suppliers import quote_bom_suppliers

        root = _root()
        assembly = build_assembly(root)
        bom = generate_bom(assembly, root, fab_preset=preset)
        return quote_bom_suppliers(bom, use_live_api=live)

    @app.post("/api/calibrate")
    def api_calibrate(payload: dict[str, Any]) -> dict[str, Any]:
        from .bom import calibrate_workshop

        try:
            return calibrate_workshop(
                _root(),
                target_hole_mm=float(payload["target_hole_mm"]),
                measured_hole_mm=float(payload["measured_hole_mm"]),
                target_outer_mm=float(payload.get("target_outer_mm", 20.0)),
                measured_outer_mm=float(payload.get("measured_outer_mm", 20.0)),
                printer_name=payload.get("printer_name"),
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/renders/studio")
    def api_render_studio() -> dict[str, Any]:
        from .sim import render_studio_showcase

        root = _root()
        assembly = build_assembly(root)
        export_assembly(assembly, root)
        return render_studio_showcase(assembly, root)

    # ---------------- Renders & Exports ----------------
    @app.get("/api/renders/{view_name}.png")
    def api_render_png(view_name: str) -> FileResponse:
        if view_name not in ("iso", "cutaway", "front", "top", "stress_heatmap", "thermal_heatmap", "studio_hero"):
            raise HTTPException(status_code=404, detail="Unknown view")
        root = _root()
        png_path = root / ".tvashter" / "renders" / f"{view_name}.png"
        if not png_path.exists():
            assembly = build_assembly(root)
            if view_name == "stress_heatmap":
                from .sim import run_structural_sim

                run_structural_sim(assembly, root)
            elif view_name == "thermal_heatmap":
                from .sim import run_thermal_sim

                run_thermal_sim(assembly, root)
            elif view_name == "studio_hero":
                from .sim import render_studio_showcase

                render_studio_showcase(assembly, root)
            else:
                report = verify_assembly(assembly, root)
                render_views(assembly, root, report=report, views=[view_name])
        return FileResponse(png_path, media_type="image/png")

    @app.get("/api/export/{fmt}")
    def api_export_file(fmt: str) -> FileResponse:
        root = _root()
        if fmt == "glb":
            path = root / ".tvashter" / "build" / "assembly.glb"
            media = "model/gltf-binary"
            filename = "assembly.glb"
        elif fmt == "stl":
            path = root / ".tvashter" / "build" / "enclosure.stl"
            media = "model/stl"
            filename = "enclosure.stl"
        elif fmt == "3mf":
            path = root / ".tvashter" / "build" / "assembly.3mf"
            media = "model/3mf"
            filename = "assembly.3mf"
        elif fmt == "gcode":
            path = root / ".tvashter" / "build" / "enclosure.gcode"
            media = "text/plain"
            filename = "enclosure.gcode"
            if not path.exists():
                from .engine.slicer import slice_assembly

                slice_assembly(build_assembly(root), root)
        elif fmt == "step":
            path = root / ".tvashter" / "build" / "assembly.step"
            media = "application/step"
            filename = "assembly.step"
        else:
            raise HTTPException(status_code=404, detail="Unsupported export format")
        if not path.exists():
            assembly = build_assembly(root)
            export_assembly(assembly, root)
        return FileResponse(path, media_type=media, filename=filename)

    @app.post("/api/slice")
    def api_slice(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        from .engine.slicer import slice_assembly

        body = payload or {}
        root = _root()
        assembly = build_assembly(root)
        res = slice_assembly(
            assembly,
            root,
            layer_height_mm=float(body.get("layer_height_mm", 0.2)),
            infill_pct=int(body.get("infill_pct", 20)),
            nozzle_mm=float(body.get("nozzle_mm", 0.4)),
            wall_loops=int(body.get("wall_loops", 3)),
            material=str(body.get("material", "PETG")),
            use_native_cli=bool(body.get("use_native_cli", True)),
        )
        hub.notify("sliced", {"minutes": res["estimated_print_minutes"], "grams": res["filament_grams"]})
        return res

    @app.get("/api/brep/features")
    def api_list_brep_features() -> dict[str, Any]:
        from .engine.brep import list_brep_features

        return {"features": list_brep_features(_root())}

    @app.post("/api/brep/features")
    def api_add_brep_feature(payload: dict[str, Any]) -> dict[str, Any]:
        from .engine.brep import add_brep_feature

        try:
            feat = add_brep_feature(
                _root(),
                kind=str(payload["kind"]),
                part_id=str(payload.get("part_id", "enclosure_base")),
                params=dict(payload.get("params") or {}),
                label=str(payload.get("label", "")),
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        snap = _full_snapshot(do_render=True)
        hub.notify("brep_feature_added", {"feature_id": feat["id"], "kind": feat["kind"]})
        return {"feature": feat, "state": snap}

    # ---------------- AI Organization API (Scoped Tokens, Jobs, Composable Delivery & Audit) ----------------
    @app.get("/api/org/tokens")
    def api_org_list_tokens() -> dict[str, Any]:
        from .org import list_tokens

        return {"tokens": list_tokens(), "mcp_endpoint": "/mcp"}

    @app.post("/api/org/tokens/create")
    def api_org_create_token(payload: dict[str, Any]) -> dict[str, Any]:
        from .org import create_token

        raw_allowed = payload.get("allowed_projects")
        if isinstance(raw_allowed, str):
            allowed_list = [p.strip() for p in raw_allowed.split(",") if p.strip()]
        elif isinstance(raw_allowed, list):
            allowed_list = [str(p).strip() for p in raw_allowed if str(p).strip()]
        else:
            allowed_list = []

        try:
            return create_token(
                name=str(payload.get("name", "Org Agent")),
                scope=str(payload.get("scope", "read_only")),
                tenant_id=str(payload.get("tenant_id", "default")),
                allowed_projects=allowed_list,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/org/tokens/{token_id}/revoke")
    def api_org_revoke_token(token_id: str) -> dict[str, Any]:
        from .org import revoke_token

        try:
            return revoke_token(token_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/org/jobs")
    def api_org_list_jobs() -> dict[str, Any]:
        from .org import list_jobs

        return {"jobs": list_jobs(_root())}

    @app.post("/api/org/jobs")
    def api_org_create_job(payload: dict[str, Any]) -> dict[str, Any]:
        from .org import create_job

        try:
            return create_job(
                _root(),
                goal=str(payload.get("goal", "Build physical product")),
                autonomy_mode=str(payload.get("autonomy_mode", "milestone_gates")),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/org/jobs/{job_id}/approve")
    def api_org_approve_job(job_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        from .org import approve_milestone

        approver = str((payload or {}).get("approver", "human_admin"))
        try:
            return approve_milestone(_root(), job_id, approver=approver)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/org/deliver")
    def api_org_deliver(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        from .org import deliver_artifacts

        body = payload or {}
        try:
            return deliver_artifacts(
                _root(),
                include=body.get("include"),
                label=str(body.get("label", "dossier")),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/org/deliver/{zip_filename}")
    def api_org_download_delivery(zip_filename: str) -> FileResponse:
        safe = Path(zip_filename).name
        path = _root() / ".tvashter" / "deliveries" / safe
        if not path.exists():
            raise HTTPException(status_code=404, detail="Delivery archive not found.")
        return FileResponse(path, media_type="application/zip", filename=safe)

    @app.get("/api/org/audit-log")
    def api_org_audit_log(limit: int = 100) -> dict[str, Any]:
        from .org import read_audit_log

        return {"events": read_audit_log(limit=limit)}

    @app.get("/api/org/webhooks")
    def api_org_list_webhooks() -> dict[str, Any]:
        from .org import list_webhooks

        return {"webhooks": [{k: v for k, v in h.items() if k != "secret"} for h in list_webhooks()]}

    @app.post("/api/org/webhooks")
    def api_org_register_webhook(payload: dict[str, Any]) -> dict[str, Any]:
        from .org import register_webhook

        try:
            return register_webhook(
                url=str(payload["url"]),
                events=payload.get("events"),
                secret=str(payload.get("secret", "")),
                label=str(payload.get("label", "")),
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/org/webhooks/{webhook_id}")
    def api_org_delete_webhook(webhook_id: str) -> dict[str, Any]:
        from .org import delete_webhook

        if not delete_webhook(webhook_id):
            raise HTTPException(status_code=404, detail="Webhook not found")
        return {"deleted": True, "webhook_id": webhook_id}

    @app.get("/api/sim/industrial")
    def api_sim_industrial(
        load_n: float = 25.0,
        power_w: float = 1.8,
        ambient_c: float = 25.0,
        airflow_m_s: float = 0.15,
        payload_g: float = 150.0,
    ) -> dict[str, Any]:
        from .sim import run_industrial_sim_suite

        root = _root()
        assembly = build_assembly(root)
        return run_industrial_sim_suite(
            assembly,
            root,
            load_n=load_n,
            power_w=power_w,
            ambient_c=ambient_c,
            airflow_m_s=airflow_m_s,
            payload_g=payload_g,
        )

    @app.get("/api/sim/benchmarks")
    def api_sim_benchmarks() -> dict[str, Any]:
        from .sim import run_all_benchmarks

        return run_all_benchmarks()

    @app.get("/api/sim/fields")
    def api_sim_fields(kind: str = "fea", run_if_missing: bool = True) -> dict[str, Any]:
        from .sim import run_calculix_volumetric_fea, run_elmer_cfd_thermal

        root = _root()
        sim_dir = root / ".tvashter" / "sim"
        target = sim_dir / ("thermal_field.json" if kind == "thermal" else "fea_field.json")
        if not target.exists() and run_if_missing:
            asm = build_assembly(root)
            if kind == "thermal":
                run_elmer_cfd_thermal(asm, root)
            else:
                run_calculix_volumetric_fea(asm, root)
        if not target.exists():
            return {"kind": kind, "nodes": []}
        return {"kind": kind, **json.loads(target.read_text(encoding="utf-8"))}

    @app.get("/api/voice/status")
    def api_voice_status() -> dict[str, Any]:
        from .voice import detect_whisper

        return detect_whisper()

    @app.post("/api/voice/transcribe")
    async def api_voice_transcribe(file: UploadFile = File(...)) -> dict[str, Any]:
        from .voice import transcribe_audio_file

        root = _root()
        tmp_dir = root / ".tvashter" / "voice"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        dest = tmp_dir / Path(file.filename or "clip.wav").name
        dest.write_bytes(await file.read())
        return transcribe_audio_file(dest)

    # ---------------- v1.7 Undo/Redo History, Parametric Feature Tree & 2D Sketches ----------------
    @app.get("/api/history")
    def api_history_status() -> dict[str, Any]:
        from .history import get_history_status

        return get_history_status(_root())

    @app.post("/api/history/undo")
    def api_history_undo() -> dict[str, Any]:
        from .history import undo_workspace

        try:
            res = undo_workspace(_root())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        snap = _full_snapshot(do_render=True)
        hub.notify("history_undo", {"restored": res["restored"]["id"]})
        return {"restored": res["restored"], "state": snap}

    @app.post("/api/history/redo")
    def api_history_redo() -> dict[str, Any]:
        from .history import redo_workspace

        try:
            res = redo_workspace(_root())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        snap = _full_snapshot(do_render=True)
        hub.notify("history_redo", {"restored": res["restored"]["id"]})
        return {"restored": res["restored"], "state": snap}

    @app.get("/api/features")
    def api_list_features() -> dict[str, Any]:
        from .engine.feature_tree import load_feature_tree

        return load_feature_tree(_root())

    @app.post("/api/features")
    def api_add_feature(payload: dict[str, Any]) -> dict[str, Any]:
        from .engine.feature_tree import add_tree_feature
        from .history import ensure_baseline_history, record_history_point

        root = _root()
        ensure_baseline_history(root, label="Before feature")
        try:
            feat = add_tree_feature(
                root,
                kind=str(payload["kind"]),
                name=str(payload.get("name", "")),
                params=dict(payload.get("params") or {}),
                enabled=bool(payload.get("enabled", True)),
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        record_history_point(root, label=f"Add {feat['kind']}: {feat['name']}")
        snap = _full_snapshot(do_render=True)
        hub.notify("feature_added", {"feature_id": feat["id"]})
        return {"feature": feat, "state": snap}

    @app.put("/api/features/{feature_id}")
    def api_update_feature(feature_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        from .engine.feature_tree import update_tree_feature
        from .history import ensure_baseline_history, record_history_point

        root = _root()
        ensure_baseline_history(root, label="Before feature update")
        try:
            feat = update_tree_feature(
                root,
                feature_id,
                params=payload.get("params"),
                enabled=payload.get("enabled"),
                name=payload.get("name"),
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        record_history_point(root, label=f"Update feature {feature_id}")
        snap = _full_snapshot(do_render=True)
        hub.notify("feature_updated", {"feature_id": feature_id})
        return {"feature": feat, "state": snap}

    @app.delete("/api/features/{feature_id}")
    def api_delete_feature(feature_id: str) -> dict[str, Any]:
        from .engine.feature_tree import delete_tree_feature
        from .history import ensure_baseline_history, record_history_point

        root = _root()
        ensure_baseline_history(root, label="Before feature delete")
        if not delete_tree_feature(root, feature_id):
            raise HTTPException(status_code=404, detail=f"Feature {feature_id!r} not found")
        record_history_point(root, label=f"Delete feature {feature_id}")
        snap = _full_snapshot(do_render=True)
        hub.notify("feature_deleted", {"feature_id": feature_id})
        return {"deleted": True, "feature_id": feature_id, "state": snap}

    @app.post("/api/features/rollback")
    def api_rollback_features(payload: dict[str, Any]) -> dict[str, Any]:
        from .engine.feature_tree import set_feature_rollback

        tree = set_feature_rollback(_root(), payload.get("rollback_index"))
        snap = _full_snapshot(do_render=True)
        hub.notify("feature_rollback", {"rollback_index": tree["rollback_index"]})
        return {"feature_tree": tree, "state": snap}

    @app.get("/api/sketches")
    def api_list_sketches() -> dict[str, Any]:
        from .engine.sketch import list_sketches

        return {"sketches": list_sketches(_root())}

    @app.post("/api/sketches")
    def api_save_sketch(payload: dict[str, Any]) -> dict[str, Any]:
        from .engine.sketch import save_sketch, solve_sketch
        from .history import ensure_baseline_history, record_history_point

        root = _root()
        ensure_baseline_history(root, label="Before sketch edit")
        saved = save_sketch(root, payload)
        solved = solve_sketch(saved)
        record_history_point(root, label=f"Sketch {saved['id']}")
        return {"sketch": saved, "solved": solved}

    @app.post("/api/sketches/solve")
    def api_solve_sketch(payload: dict[str, Any]) -> dict[str, Any]:
        from .engine.sketch import solve_sketch

        return solve_sketch(payload)

    @app.get("/api/parts/{part_id}/mesh-info")
    def api_part_mesh_info(part_id: str) -> dict[str, Any]:
        from .engine.csg_kernel import inspect_mesh_watertight

        asm = build_assembly(_root())
        part = asm.get_part(part_id)
        if part is None:
            raise HTTPException(status_code=404, detail=f"Part {part_id!r} not found")
        return {"part_id": part_id, "shape": part.shape, **inspect_mesh_watertight(part)}

    # ---------------- v1.8 Pin-Level ECAD Spatial DRC, Impedance & KiCad Round-Trip ----------------
    @app.get("/api/ecad/drc")
    def api_ecad_drc() -> dict[str, Any]:
        from .ecad import autoroute_project_pcb

        routed = autoroute_project_pcb(_root())
        return {"drc_passed": routed["drc_passed"], "spatial_drc": routed["spatial_drc"], "diff_pair_spec": routed["diff_pair_spec"], "pad_count": routed["pad_count"]}

    @app.get("/api/ecad/impedance")
    def api_ecad_impedance(target_diff_ohm: float = 90.0, dielectric_h_mm: float = 0.20, spacing_mm: float = 0.15, er: float = 4.4) -> dict[str, Any]:
        from .ecad import solve_diff_pair_geometry

        return solve_diff_pair_geometry(target_diff_ohm=target_diff_ohm, dielectric_h_mm=dielectric_h_mm, spacing_mm=spacing_mm, er=er)

    @app.post("/api/ecad/roundtrip")
    def api_ecad_roundtrip() -> dict[str, Any]:
        from .ecad import sync_from_kicad_pcb

        try:
            res = sync_from_kicad_pcb(_root())
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        snap = _full_snapshot(do_render=True)
        hub.notify("ecad_roundtrip_synced", {"moved": len(res["moved_components"]), "board_changed": res["board_size_changed"]})
        return {"sync": res, "state": snap}

    # ---------------- v1.9 Autonomous AI Design-Simulate-Repair Loop ----------------
    @app.post("/api/agents/plan")
    def api_agent_plan(payload: dict[str, Any]) -> dict[str, Any]:
        from .agents.designer import plan_with_frontier_provider

        return plan_with_frontier_provider(
            _root(),
            str(payload.get("brief", "")),
            provider=str(payload.get("provider", "auto")),
        )

    @app.post("/api/agents/design-loop")
    def api_agent_design_loop(payload: dict[str, Any]) -> dict[str, Any]:
        from .agents.designer import run_autonomous_design_loop

        res = run_autonomous_design_loop(
            _root(),
            brief=str(payload.get("brief", "")),
            provider=str(payload.get("provider", "auto")),
            load_n=float(payload["load_n"]) if payload.get("load_n") is not None else None,
            power_w=float(payload["power_w"]) if payload.get("power_w") is not None else None,
            airflow_m_s=float(payload.get("airflow_m_s", 0.15)),
            payload_g=float(payload["payload_g"]) if payload.get("payload_g") is not None else None,
            max_iterations=int(payload.get("max_iterations", 4)),
            apply_brief=bool(payload.get("apply_brief", True)),
        )
        snap = _full_snapshot(do_render=True)
        hub.notify("autonomous_design_completed", {"passed": res["all_gates_passed"], "iterations": res["iterations_run"]})
        return {"result": res, "state": snap}

    # ---------------- v1.9.5 Real-Time Collab, 3D Review Comments, Direct 3D Printers & Live Fab Quotes ----------------
    @app.websocket("/ws/collab")
    async def ws_collab(websocket: WebSocket, user: str = "Engineer") -> None:
        root = _root()
        peer = await collab_hub.join(root, websocket, user_name=user)
        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    payload = {"type": "ping"}
                if isinstance(payload, dict):
                    await collab_hub.handle_message(root, peer, payload)
        except WebSocketDisconnect:
            await collab_hub.leave(root, peer.client_id)

    @app.get("/api/collab/presence")
    def api_collab_presence() -> dict[str, Any]:
        root = _root()
        return {
            "project_root": str(root),
            "revision": collab_hub.get_revision(root),
            "peers": collab_hub.list_peers(root),
        }

    @app.post("/api/collab/check-rev")
    def api_collab_check_rev(payload: dict[str, Any]) -> dict[str, Any]:
        expected = payload.get("expected_rev")
        res = collab_hub.check_optimistic_lock(_root(), int(expected) if expected is not None else None)
        if not res["ok"]:
            raise HTTPException(status_code=409, detail=res)
        if payload.get("bump", False):
            res["current_rev"] = collab_hub.bump_revision(_root())
        return res

    @app.get("/api/comments")
    def api_list_comments(part_id: str | None = None, status: str | None = None) -> dict[str, Any]:
        from .comments import get_review_signoff_summary, list_comments

        root = _root()
        return {
            "comments": list_comments(root, part_id=part_id, status=status),
            "summary": get_review_signoff_summary(root),
        }

    @app.get("/api/comments/summary")
    def api_comments_summary() -> dict[str, Any]:
        from .comments import get_review_signoff_summary

        return get_review_signoff_summary(_root())

    @app.post("/api/comments")
    def api_create_comment(payload: dict[str, Any]) -> dict[str, Any]:
        from .comments import create_comment, get_review_signoff_summary

        root = _root()
        try:
            item = create_comment(
                root,
                body=str(payload.get("body", "")),
                author=str(payload.get("author", "Engineer")),
                part_id=str(payload.get("part_id", "")),
                point_mm=payload.get("point_mm"),
                category=str(payload.get("category", "review")),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        hub.notify("comment_created", {"comment_id": item["id"], "part_id": item["part_id"]})
        return {"comment": item, "summary": get_review_signoff_summary(root)}

    @app.post("/api/comments/{comment_id}/reply")
    def api_reply_comment(comment_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        from .comments import add_comment_reply

        try:
            item = add_comment_reply(
                _root(),
                comment_id,
                body=str(payload.get("body", "")),
                author=str(payload.get("author", "Engineer")),
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        hub.notify("comment_replied", {"comment_id": comment_id})
        return {"comment": item}

    @app.post("/api/comments/{comment_id}/status")
    def api_comment_status(comment_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        from .comments import get_review_signoff_summary, update_comment_status

        root = _root()
        try:
            item = update_comment_status(
                root,
                comment_id,
                status=str(payload.get("status", "resolved")),
                actor=str(payload.get("actor", "Lead Engineer")),
                note=str(payload.get("note", "")),
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        hub.notify("comment_status_updated", {"comment_id": comment_id, "status": item["status"]})
        return {"comment": item, "summary": get_review_signoff_summary(root)}

    @app.get("/api/printers")
    def api_list_printers() -> dict[str, Any]:
        from .printers import _redact_printer, list_printers

        return {"printers": [_redact_printer(p) for p in list_printers()]}

    @app.post("/api/printers")
    def api_register_printer(payload: dict[str, Any]) -> dict[str, Any]:
        from .printers import register_printer

        try:
            prn = register_printer(
                name=str(payload.get("name", "Workshop Printer")),
                kind=str(payload.get("kind", "octoprint")),
                base_url=str(payload.get("base_url", "")),
                api_key=str(payload.get("api_key", "")),
                bed_mm=payload.get("bed_mm"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"printer": prn}

    @app.delete("/api/printers/{printer_id}")
    def api_delete_printer(printer_id: str) -> dict[str, Any]:
        from .printers import delete_printer

        if not delete_printer(printer_id):
            raise HTTPException(status_code=404, detail=f"Printer {printer_id!r} not found")
        return {"deleted": True, "printer_id": printer_id}

    @app.get("/api/printers/{printer_id}/status")
    def api_printer_status(printer_id: str) -> dict[str, Any]:
        from .printers import query_printer_status

        try:
            return query_printer_status(printer_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/printers/{printer_id}/print")
    def api_printer_send(printer_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        from .printers import send_project_to_printer

        body = payload or {}
        try:
            return send_project_to_printer(
                _root(),
                printer_id,
                start_print=bool(body.get("start_print", False)),
                layer_height_mm=float(body.get("layer_height_mm", 0.2)),
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/suppliers/fab-quote")
    def api_suppliers_fab_quote(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        from .suppliers import submit_fab_quote

        body = payload or {}
        try:
            return submit_fab_quote(
                _root(),
                vendor=str(body.get("vendor", "jlcpcb")),
                process=str(body.get("process", "pcba")),
                qty=int(body.get("qty", 10)),
                endpoint_url=body.get("endpoint_url"),
                api_key=body.get("api_key"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    from .org import mount_http_mcp

    mount_http_mcp(
        app,
        get_active_root=_root,
        set_active_root=lambda p: state.__setitem__("active_root", p),
        projects_base=state["projects_base"],
        rate_limit_per_min=mcp_rate_limit,
    )

    return app
