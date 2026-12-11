"""Standards-compliant Streamable HTTP MCP Endpoint (`/mcp`) with Scoped Token Enforcement."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request

from .. import __version__
from ..mcp_server import MCP_PROTOCOL_VERSION, TOOL_DEFINITIONS, TvashterMCPHandler
from ..workspace import init_project, set_param_lock
from .auth import record_audit_event, scope_allows, token_allows_project, verify_token
from .delivery import DELIVERY_CATEGORIES, deliver_artifacts
from .jobs import approve_milestone, create_job, get_job, list_jobs, run_job_step

# Exact minimum scope required per MCP tool (default: read_only for safe inspection, builder for mutations, admin for governance)
TOOL_REQUIRED_SCOPE: dict[str, str] = {
    # Read-Only tools
    "tvashter_status": "read_only",
    "tvashter_verify": "read_only",
    "tvashter_measure": "read_only",
    "tvashter_get_pins": "read_only",
    "tvashter_library_search": "read_only",
    "tvashter_dfm_check": "read_only",
    "tvashter_ecad_verify": "read_only",
    "tvashter_ecad_cosim": "read_only",
    "tvashter_ecad_drc": "read_only",
    "tvashter_datasheet_search": "read_only",
    "tvashter_power_budget": "read_only",
    "tvashter_simulate": "read_only",
    "tvashter_simulate_industrial": "read_only",
    "tvashter_run_benchmarks": "read_only",
    "tvashter_bom": "read_only",
    "tvashter_supplier_quote": "read_only",
    "tvashter_deliver": "read_only",
    "tvashter_org_job_status": "read_only",
    "tvashter_comments_list": "read_only",
    "tvashter_fab_quote": "read_only",
    # Builder tools (mutating engineering actions)
    "tvashter_build": "builder",
    "tvashter_render": "builder",
    "tvashter_render_studio": "builder",
    "tvashter_update_params": "builder",
    "tvashter_resolve_pin": "builder",
    "tvashter_emboss": "builder",
    "tvashter_brep_feature": "builder",
    "tvashter_sketch_solve": "builder",
    "tvashter_feature_tree": "builder",
    "tvashter_undo": "builder",
    "tvashter_redo": "builder",
    "tvashter_export_step": "builder",
    "tvashter_export_3mf": "builder",
    "tvashter_slice": "builder",
    "tvashter_ecad_autoroute": "builder",
    "tvashter_ecad_build": "builder",
    "tvashter_ecad_roundtrip": "builder",
    "tvashter_autonomous_design": "builder",
    "tvashter_comment_add": "builder",
    "tvashter_printer_send": "builder",
    "tvashter_generate_firmware": "builder",
    "tvashter_calibrate": "builder",
    "tvashter_org_create_project": "builder",
    "tvashter_org_job_start": "builder",
    # Admin tools (governance & Human Lock overrides)
    "tvashter_org_job_approve": "admin",
    "tvashter_admin_set_lock": "admin",
}

ORG_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "tvashter_org_create_project",
        "description": "Create a new Tvashter physical product workspace from any of the 5 templates (smart-enclosure, desk-lamp, mini-drone-frame, robot-arm-link, cnc-bracket) and return its isolated project_id.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "template": {"type": "string", "default": "smart-enclosure"},
                "empty_workspace": {"type": "boolean", "default": False},
                "activate": {"type": "boolean", "default": True},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_org_job_start",
        "description": "Start a tracked product-engineering job with chosen autonomy mode (co_pilot | milestone_gates | full_auto). Supports optional project_id for concurrent multi-product execution.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal": {"type": "string"},
                "autonomy_mode": {"type": "string", "enum": ["co_pilot", "milestone_gates", "full_auto"], "default": "milestone_gates"},
                "project_id": {"type": "string"},
            },
            "required": ["goal"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_org_job_status",
        "description": "Check the live stage, milestone approval state, retry count, and event timeline of Org jobs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string", "description": "Optional specific job ID; omit to list all jobs."},
                "project_id": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_org_job_approve",
        "description": "[ADMIN] Approve a paused Milestone Gate so an autonomous job advances to its next stage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string"},
                "project_id": {"type": "string"},
            },
            "required": ["job_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_deliver",
        "description": "Build a composable SHA-256 signed Hardware Dossier ZIP containing either ['all'] or any exact custom subset of categories: step, stl, 3mf, gcode, glb, gerbers, kicad, firmware, bom, renders, specs, verification, guide.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "include": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": f"Subset of {list(DELIVERY_CATEGORIES)} or ['all'].",
                },
                "label": {"type": "string", "default": "dossier"},
                "project_id": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tvashter_admin_set_lock",
        "description": "[ADMIN] Lock or unlock a human-owned parameter in specs/params.yaml.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "key": {"type": "string"},
                "locked": {"type": "boolean"},
                "project_id": {"type": "string"},
            },
            "required": ["key", "locked"],
            "additionalProperties": False,
        },
    },
]


def _slugify(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-") or "org-product"


def mount_http_mcp(
    app: FastAPI,
    get_active_root: Callable[[], Path],
    set_active_root: Callable[[Path], None],
    projects_base: Path,
    rate_limit_per_min: int | None = None,
) -> None:
    """Mount the authenticated, concurrent, rate-limited Streamable HTTP MCP endpoint (`/mcp`)."""
    from .concurrency import ProjectConcurrencyManager, TokenRateLimiter

    all_tools = [*TOOL_DEFINITIONS, *ORG_TOOL_DEFINITIONS]
    concurrency = ProjectConcurrencyManager()
    limiter = TokenRateLimiter(max_per_minute=rate_limit_per_min)
    create_lock = __import__("threading").Lock()

    def _authenticate(request: Request) -> dict[str, Any]:
        auth_header = request.headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            record_audit_event("mcp_auth", False, detail="Missing Bearer Authorization header")
            raise HTTPException(status_code=401, detail="Missing Authorization: Bearer <tvashter-token> header.")
        raw_token = auth_header[7:].strip()
        tok = verify_token(raw_token)
        if tok is None:
            record_audit_event("mcp_auth", False, detail="Invalid or revoked API token")
            raise HTTPException(status_code=401, detail="Invalid or revoked Tvashter API token.")
        allowed, retry_after = limiter.check(tok["id"])
        if not allowed:
            record_audit_event(
                "mcp_rate_limit",
                False,
                actor=tok["name"],
                scope=tok["scope"],
                token_id=tok["id"],
                detail=f"Rate limit exceeded ({limiter.max_per_minute}/min)",
            )
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded for token '{tok['name']}'. Retry after {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )
        return tok

    @app.post("/mcp")
    async def mcp_http_endpoint(request: Request) -> dict[str, Any]:
        tok = _authenticate(request)
        body = await request.json()
        req_id = body.get("id")
        method = str(body.get("method", ""))
        params = body.get("params") or {}

        if method == "initialize":
            record_audit_event("mcp_initialize", True, actor=tok["name"], scope=tok["scope"], token_id=tok["id"], tenant_id=tok.get("tenant_id", "default"))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": "tvashter-http-mcp",
                        "version": __version__,
                        "authenticated_as": tok["name"],
                        "scope": tok["scope"],
                        "tenant_id": tok.get("tenant_id", "default"),
                        "allowed_projects": tok.get("allowed_projects", []),
                        "concurrent_project_isolation": True,
                    },
                },
            }

        if method == "tools/list":
            visible = [
                t for t in all_tools
                if scope_allows(tok["scope"], TOOL_REQUIRED_SCOPE.get(t["name"], "builder"))
            ]
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": visible}}

        if method == "tools/call":
            tool_name = str(params.get("name", ""))
            raw_args = dict(params.get("arguments") or {})
            req_scope = TOOL_REQUIRED_SCOPE.get(tool_name, "builder")

            if not scope_allows(tok["scope"], req_scope):
                record_audit_event(
                    f"mcp:{tool_name}",
                    False,
                    actor=tok["name"],
                    scope=tok["scope"],
                    token_id=tok["id"],
                    tenant_id=tok.get("tenant_id", "default"),
                    detail=f"Requires scope '{req_scope}'",
                )
                raise HTTPException(
                    status_code=403,
                    detail=f"Token scope '{tok['scope']}' is not permitted to invoke '{tool_name}' (requires '{req_scope}').",
                )

            # Extract optional per-request project_id (from arguments or X-Tvashter-Project header)
            project_id = raw_args.pop("project_id", None) or request.headers.get("x-tvashter-project")
            arguments = raw_args

            if tool_name != "tvashter_org_create_project":
                resolved_check = concurrency.resolve_project_root(
                    project_id,
                    default_root=get_active_root(),
                    projects_base=projects_base,
                )
                if not token_allows_project(tok, resolved_check.name):
                    record_audit_event(
                        "mcp_tenant_denied",
                        False,
                        actor=tok["name"],
                        scope=tok["scope"],
                        token_id=tok["id"],
                        tenant_id=tok.get("tenant_id", "default"),
                        detail=f"Project '{resolved_check.name}' outside allowed_projects {tok.get('allowed_projects', [])}",
                    )
                    raise HTTPException(
                        status_code=403,
                        detail=f"Tenant isolation: token '{tok['name']}' (tenant={tok.get('tenant_id', 'default')}) is not authorized for project '{resolved_check.name}'.",
                    )

            try:
                if tool_name == "tvashter_org_create_project":
                    with create_lock:
                        slug = _slugify(str(arguments["name"]))
                        if not token_allows_project(tok, slug):
                            raise HTTPException(
                                status_code=403,
                                detail=f"Tenant isolation: token '{tok['name']}' cannot create project '{slug}'.",
                            )
                        target = projects_base / slug
                        n = 2
                        while target.exists() and (target / "tvashter.yaml").exists():
                            target = projects_base / f"{slug}-{n}"
                            n += 1
                        res = init_project(
                            target,
                            name=str(arguments["name"]),
                            template=str(arguments.get("template", "smart-enclosure")),
                            empty_workspace=bool(arguments.get("empty_workspace", False)),
                        )
                    created_root = Path(res["root"]).resolve()
                    if bool(arguments.get("activate", True)):
                        set_active_root(created_root)
                    res["project_id"] = created_root.name
                    root = created_root
                    payload: Any = res
                else:
                    target_root = concurrency.resolve_project_root(
                        project_id,
                        default_root=get_active_root(),
                        projects_base=projects_base,
                    )
                    with concurrency.project_lock(target_root) as root:
                        if tool_name == "tvashter_org_job_start":
                            payload = create_job(
                                root,
                                goal=str(arguments["goal"]),
                                autonomy_mode=str(arguments.get("autonomy_mode", "milestone_gates")),
                                auto_advance=True,
                            )
                        elif tool_name == "tvashter_org_job_status":
                            jid = arguments.get("job_id")
                            payload = get_job(root, str(jid)) if jid else {"jobs": list_jobs(root)}
                        elif tool_name == "tvashter_org_job_approve":
                            payload = approve_milestone(root, str(arguments["job_id"]), approver=tok["name"])
                        elif tool_name == "tvashter_deliver":
                            payload = deliver_artifacts(
                                root,
                                include=arguments.get("include"),
                                label=str(arguments.get("label", "dossier")),
                            )
                        elif tool_name == "tvashter_admin_set_lock":
                            payload = set_param_lock(root, str(arguments["key"]), bool(arguments["locked"]))
                        else:
                            handler = TvashterMCPHandler(root)
                            payload = handler.execute_tool(tool_name, arguments)

                record_audit_event(
                    f"mcp:{tool_name}",
                    True,
                    actor=tok["name"],
                    scope=tok["scope"],
                    token_id=tok["id"],
                    detail=f"project={root.name}",
                )
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": __import__("json").dumps(payload, indent=2)}],
                        "structuredContent": payload,
                        "isError": False,
                    },
                }
            except HTTPException:
                raise
            except Exception as exc:
                record_audit_event(
                    f"mcp:{tool_name}",
                    False,
                    actor=tok["name"],
                    scope=tok["scope"],
                    token_id=tok["id"],
                    detail=str(exc),
                )
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
