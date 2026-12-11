"""End-to-End Multi-Product & Multi-Agent AI Organization Simulation for Tvashter v1.0.

Boots a live Tvashter Studio + Streamable HTTP `/mcp` server and simulates a full
multi-agent organization designing, verifying, auditing, and delivering 3 distinct
physical products (Smart Air Monitor, Smart Desk Lamp, and Mini Drone Frame) with
scoped Bearer tokens (`Admin`, `Builder`, `Read-Only`), Milestone Gates, collision
recovery, physics simulations, and composable ZIP deliveries.
"""

from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import uvicorn

from tvashter.agents.providers import run_second_opinion_audit
from tvashter.org.auth import create_token, read_audit_log
from tvashter.server import create_app
from tvashter.workspace import init_project


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _mcp_call(base_url: str, token: str, tool_name: str, arguments: dict[str, Any] | None = None, req_id: int = 1) -> tuple[int, dict[str, Any]]:
    payload = {
        "jsonrpc": "2.0",
        "id": req_id,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments or {}},
    }
    req = urllib.request.Request(
        f"{base_url}/mcp",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body.get("result", {}).get("structuredContent", body)
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def run_full_org_simulation(work_dir: Path | None = None) -> dict[str, Any]:
    """Execute the full 3-product, 4-agent organization simulation and return verified metrics."""
    base_dir = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="tvashter_org_sim_"))
    base_dir.mkdir(parents=True, exist_ok=True)
    os.environ["TVASHTER_HOME"] = str(base_dir / "home")

    seed_proj = base_dir / "projects" / "seed"
    init_project(seed_proj, name="Org Seed Workspace")

    # Issue 3 real scoped Bearer tokens
    tok_admin = create_token("Founder Admin", scope="admin")["token"]
    tok_builder = create_token("PM Hardware Builder Agent", scope="builder")["token"]
    tok_supply = create_token("Supply Chain Agent", scope="read_only")["token"]
    tok_marketing = create_token("Marketing Agent", scope="read_only")["token"]

    app = create_app(seed_proj)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    summary: dict[str, Any] = {"work_dir": str(base_dir), "products": {}, "security_checks": {}}

    try:
        # Wait for HTTP server readiness
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{base_url}/api/status", timeout=5):
                    break
            except Exception:
                time.sleep(0.08)

        # =====================================================================
        # PRODUCT 1: Smart Air Monitor (18650 collision -> autofix -> Milestone Gates -> Composable Subsets)
        # =====================================================================
        code, p1 = _mcp_call(base_url, tok_builder, "tvashter_org_create_project", {
            "name": "Smart Air Monitor",
            "template": "smart-enclosure",
        })
        assert code == 200
        p1_root = Path(p1["root"])

        # Trigger REAL battery upgrade collision (18650 inside 52mm x 24mm case)
        code, up_res = _mcp_call(base_url, tok_builder, "tvashter_update_params", {
            "updates": {"battery_type": "cell_18650"},
        })
        assert code == 200 and up_res["verification"]["passed"] is False

        # Start Milestone-Gated Org Job -> pauses at 'concept'
        code, job1 = _mcp_call(base_url, tok_builder, "tvashter_org_job_start", {
            "goal": "Resolve 18650 battery fit and deliver manufacturing pack",
            "autonomy_mode": "milestone_gates",
        })
        assert code == 200 and job1["status"] == "awaiting_approval" and job1["stage"] == "concept"

        # Security check #1: Builder MUST get HTTP 403 attempting to self-approve Milestone Gate
        code_b_app, _ = _mcp_call(base_url, tok_builder, "tvashter_org_job_approve", {"job_id": job1["id"]})
        assert code_b_app == 403
        summary["security_checks"]["builder_blocked_on_milestone_approve"] = code_b_app

        # Admin approves 'concept' -> engine runs 3-retry autofix, resolves 18650 collision, verifies FEA/Thermal/ECAD/DFM, pauses at 'fit_verified'
        code, job1 = _mcp_call(base_url, tok_admin, "tvashter_org_job_approve", {"job_id": job1["id"]})
        assert code == 200 and job1["status"] == "awaiting_approval" and job1["stage"] == "fit_verified"
        assert job1["result_summary"]["fit_verified"]["all_passed"] is True

        # Admin approves 'fit_verified' -> completes 'export_ready'
        code, job1 = _mcp_call(base_url, tok_admin, "tvashter_org_job_approve", {"job_id": job1["id"]})
        assert code == 200 and job1["status"] == "completed"

        # Independent Second Opinion Audit
        audit1 = run_second_opinion_audit(p1_root, reviewer_provider="codex")
        assert audit1["passed_hard_checks"] is True

        # Security check #2: Supply Chain Agent (Read-Only) MUST get HTTP 403 on write attempts
        code_sc_write, _ = _mcp_call(base_url, tok_supply, "tvashter_update_params", {"updates": {"wall_thickness_mm": 1.5}})
        assert code_sc_write == 403
        summary["security_checks"]["readonly_blocked_on_param_write"] = code_sc_write

        # Supply Chain Agent pulls ONLY ["step", "gerbers", "bom"]
        code, sc_deliv = _mcp_call(base_url, tok_supply, "tvashter_deliver", {
            "include": ["step", "gerbers", "bom"],
            "label": "supply_chain_air_monitor",
        })
        assert code == 200 and sc_deliv["hardware_ci_passed"] is True
        with zipfile.ZipFile(p1_root / sc_deliv["zip_path"]) as zf:
            sc_names = set(zf.namelist())
        assert "cad/assembly.step" in sc_names and "bom/bom_costed.csv" in sc_names
        assert not any(n.startswith("renders/") for n in sc_names)

        # Marketing Agent pulls ONLY ["renders", "glb", "specs"]
        code, mkt_deliv = _mcp_call(base_url, tok_marketing, "tvashter_deliver", {
            "include": ["renders", "glb", "specs"],
            "label": "marketing_air_monitor",
        })
        assert code == 200
        with zipfile.ZipFile(p1_root / mkt_deliv["zip_path"]) as zf:
            mkt_names = set(zf.namelist())
        assert "renders/studio_hero.png" in mkt_names and "renders/stress_heatmap.png" in mkt_names and "cad/assembly.glb" in mkt_names
        assert not any(n.startswith("ecad/") for n in mkt_names)

        summary["products"]["smart_air_monitor"] = {
            "root": str(p1_root),
            "job_status": job1["status"],
            "autofix_retries": job1["retries"],
            "fit_summary": job1["result_summary"]["fit_verified"],
            "export_summary": job1["result_summary"]["export_ready"],
            "supply_chain_zip_files": sorted(sc_names),
            "marketing_zip_files": sorted(mkt_names),
            "render_paths": {
                "cutaway": str(p1_root / ".tvashter/renders/cutaway.png"),
                "stress_heatmap": str(p1_root / ".tvashter/renders/stress_heatmap.png"),
                "thermal_heatmap": str(p1_root / ".tvashter/renders/thermal_heatmap.png"),
                "studio_hero": str(p1_root / ".tvashter/renders/studio_hero.png"),
            },
        }

        # =====================================================================
        # PRODUCT 2: Minimalist Smart Desk Lamp (full_auto end-to-end)
        # =====================================================================
        code, p2 = _mcp_call(base_url, tok_builder, "tvashter_org_create_project", {
            "name": "Smart Desk Lamp",
            "template": "desk-lamp",
        })
        assert code == 200
        p2_root = Path(p2["root"])
        code, job2 = _mcp_call(base_url, tok_builder, "tvashter_org_job_start", {
            "goal": "Engineer weighted smart desk lamp with diffuser shade",
            "autonomy_mode": "full_auto",
        })
        assert code == 200 and job2["status"] == "completed"
        code, full_deliv = _mcp_call(base_url, tok_supply, "tvashter_deliver", {
            "include": ["all"],
            "label": "full_dossier_desk_lamp",
        })
        assert code == 200 and full_deliv["file_count"] >= 12
        summary["products"]["smart_desk_lamp"] = {
            "root": str(p2_root),
            "job_status": job2["status"],
            "fit_summary": job2["result_summary"]["fit_verified"],
            "export_summary": job2["result_summary"]["export_ready"],
            "dossier_file_count": full_deliv["file_count"],
            "studio_hero": str(p2_root / ".tvashter/renders/studio_hero.png"),
        }

        # =====================================================================
        # PRODUCT 3: Quadcopter Mini Drone Frame (full_auto end-to-end)
        # =====================================================================
        code, p3 = _mcp_call(base_url, tok_builder, "tvashter_org_create_project", {
            "name": "Mini Drone Frame",
            "template": "mini-drone-frame",
        })
        assert code == 200
        p3_root = Path(p3["root"])
        code, job3 = _mcp_call(base_url, tok_builder, "tvashter_org_job_start", {
            "goal": "Engineer carbon-fiber 150mm quadcopter frame with four 2204 motors",
            "autonomy_mode": "full_auto",
        })
        assert code == 200 and job3["status"] == "completed"
        summary["products"]["mini_drone_frame"] = {
            "root": str(p3_root),
            "job_status": job3["status"],
            "fit_summary": job3["result_summary"]["fit_verified"],
            "export_summary": job3["result_summary"]["export_ready"],
            "studio_hero": str(p3_root / ".tvashter/renders/studio_hero.png"),
        }

        summary["audit_events_recorded"] = len(read_audit_log(limit=200))
    finally:
        server.should_exit = True
        thread.join(timeout=5)

    return summary


if __name__ == "__main__":
    report = run_full_org_simulation()
    print(json.dumps(report, indent=2))
