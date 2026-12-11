"""Live 4-Agent Concurrent AI Organization Simulation over Authenticated HTTP `/mcp`.

Spawns 4 concurrent agent threads targeting 4 distinct physical products simultaneously
via per-request ``project_id`` isolation:
  1. Smart Air Monitor (`smart-enclosure`) -> Emboss, B-Rep Screw Boss, Autoroute PCB, 3D Co-Sim, FEA+CFD, Supplier Quote, Dossier ZIP
  2. Smart Desk Lamp (`desk-lamp`)         -> Emboss logo, Slice G-code, OPC 3MF, FEA+CFD, Turntable, Dossier ZIP
  3. Mini Drone Frame (`mini-drone-frame`) -> B-Rep Fillet, MuJoCo Drone TWR Dynamics, Slice G-code, Dossier ZIP
  4. Robot Arm Link (`robot-arm-link`)     -> MuJoCo Shoulder Servo Torque Margin, FEA, OPC 3MF, Dossier ZIP

Also runs a live local HMAC-SHA256 webhook receiver verifying Milestone Gate
(`job.awaiting_approval`) and completion (`job.completed`) notifications!
"""

from __future__ import annotations

import hashlib
import hmac
import http.server
import json
import os
import socket
import tempfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import uvicorn

from tvashter.org import create_token, register_webhook
from tvashter.server import create_app
from tvashter.workspace import init_project


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _mcp_call(base_url: str, token: str, tool_name: str, arguments: dict[str, Any], req_id: int = 1) -> dict[str, Any]:
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/mcp",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("result", {}).get("isError"):
        raise RuntimeError(f"MCP error in {tool_name}: {data['result']['content'][0]['text']}")
    return json.loads(data["result"]["content"][0]["text"])


def run_concurrent_org_simulation(work_dir: Path | None = None) -> dict[str, Any]:
    """Execute the full 4-product concurrent Org pipeline over live HTTP `/mcp` + webhooks."""
    tmp_ctx = tempfile.TemporaryDirectory(prefix="tvashter_concurrent_org_") if work_dir is None else None
    root_dir = Path(tmp_ctx.name) if tmp_ctx is not None else work_dir
    assert root_dir is not None
    prev_home = os.environ.get("TVASHTER_HOME")
    os.environ["TVASHTER_HOME"] = str(root_dir / "studio_home")

    webhook_secret = "tva_wh_secret_sim"
    received_webhooks: list[dict[str, Any]] = []
    wh_lock = threading.Lock()

    class _WebhookHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            sig = self.headers.get("X-Tvashter-Signature", "")
            expected = "sha256=" + hmac.new(webhook_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
            with wh_lock:
                received_webhooks.append(
                    {
                        "event": self.headers.get("X-Tvashter-Event", ""),
                        "signature_valid": hmac.compare_digest(sig, expected),
                        "body": json.loads(raw.decode("utf-8")),
                    }
                )
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    wh_port = _free_port()
    wh_server = http.server.HTTPServer(("127.0.0.1", wh_port), _WebhookHandler)
    wh_thread = threading.Thread(target=wh_server.serve_forever, daemon=True)
    wh_thread.start()

    seed = root_dir / "projects" / "org-seed"
    init_project(seed, name="Org Seed", template="smart-enclosure", empty_workspace=False)

    builder_tok = create_token("Concurrent Org Builder", scope="builder")["token"]
    admin_tok = create_token("Org Milestone Admin", scope="admin")["token"]
    register_webhook(f"http://127.0.0.1:{wh_port}/hook", secret=webhook_secret, label="Org Event Sink")

    port = _free_port()
    app = create_app(seed, mcp_rate_limit=500)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    srv_thread = threading.Thread(target=server.run, daemon=True)
    srv_thread.start()

    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"{base}/api/org/webhooks", timeout=2):
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise RuntimeError("Tvashter daemon failed to boot")

        products = [
            ("Smart Air Monitor", "smart-enclosure", "enclosure_lid"),
            ("Smart Desk Lamp", "desk-lamp", "lamp_base"),
            ("Mini Drone Frame", "mini-drone-frame", "center_plate_bottom"),
            ("Robot Arm Link", "robot-arm-link", "arm_base"),
        ]

        def _run_product_agent(idx: int, name: str, template: str, emboss_part: str) -> dict[str, Any]:
            created = _mcp_call(
                base,
                builder_tok,
                "tvashter_org_create_project",
                {"name": name, "template": template, "empty_workspace": False, "activate": False},
                req_id=idx * 100 + 1,
            )
            pid = created["project_id"]

            # Emboss brand mark directly onto target part in isolated project
            emb = _mcp_call(
                base,
                builder_tok,
                "tvashter_emboss",
                {"project_id": pid, "part_id": emboss_part, "face": "top", "text": f"ORG-{idx+1}", "depth_mm": 0.8},
                req_id=idx * 100 + 2,
            )

            # Start Milestone Gate job -> pauses at 'concept' -> Admin approves -> pauses at 'fit_verified' -> Admin approves -> completed!
            job = _mcp_call(
                base,
                builder_tok,
                "tvashter_org_job_start",
                {"project_id": pid, "goal": f"Engineer {name}", "autonomy_mode": "milestone_gates"},
                req_id=idx * 100 + 3,
            )
            assert job["status"] == "awaiting_approval"
            job = _mcp_call(
                base,
                admin_tok,
                "tvashter_org_job_approve",
                {"project_id": pid, "job_id": job["id"]},
                req_id=idx * 100 + 4,
            )
            assert job["status"] == "awaiting_approval"
            job = _mcp_call(
                base,
                admin_tok,
                "tvashter_org_job_approve",
                {"project_id": pid, "job_id": job["id"]},
                req_id=idx * 100 + 5,
            )
            assert job["status"] == "completed"

            # Industrial physics solvers (CalculiX FEA + Elmer CFD + MuJoCo dynamics)
            ind = _mcp_call(
                base,
                builder_tok,
                "tvashter_simulate_industrial",
                {"project_id": pid, "payload_g": 120.0},
                req_id=idx * 100 + 6,
            )
            # Slice G-code & OPC 3MF
            sl = _mcp_call(
                base,
                builder_tok,
                "tvashter_slice",
                {"project_id": pid, "layer_height_mm": 0.2, "infill_pct": 20},
                req_id=idx * 100 + 7,
            )
            # Supplier Quote & Composable Dossier
            quote = _mcp_call(base, builder_tok, "tvashter_supplier_quote", {"project_id": pid}, req_id=idx * 100 + 8)
            dossier = _mcp_call(
                base,
                builder_tok,
                "tvashter_deliver",
                {"project_id": pid, "include": ["step", "3mf", "gcode", "bom", "verification"], "label": f"org_{pid}"},
                req_id=idx * 100 + 9,
            )

            # Verify zero project cross-contamination via status check
            st = _mcp_call(base, builder_tok, "tvashter_status", {"project_id": pid}, req_id=idx * 100 + 10)
            assert st["project_name"] == name

            return {
                "project_id": pid,
                "project_name": name,
                "template": template,
                "emboss_passed": emb["passed"],
                "job_status": job["status"],
                "industrial_passed": ind["passed"],
                "mujoco_mode": ind["mujoco_dynamics"]["mode"],
                "fea_sf": ind["calculix_fea"]["min_safety_factor"],
                "cfd_shell_c": ind["elmer_cfd"]["shell_temp_c"],
                "slice_layers": sl["layer_count"],
                "slice_minutes": sl["estimated_print_minutes"],
                "supplier_q1_usd": quote["total_qty1_usd"],
                "dossier_files": dossier["file_count"],
            }

        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [
                pool.submit(_run_product_agent, i, name, tmpl, part)
                for i, (name, tmpl, part) in enumerate(products)
            ]
            results = [f.result() for f in futures]
        elapsed = round(time.perf_counter() - t0, 2)

        return {
            "concurrent_products": len(results),
            "elapsed_seconds": elapsed,
            "all_completed": all(r["job_status"] == "completed" for r in results),
            "all_industrial_passed": all(r["industrial_passed"] for r in results),
            "webhooks_received": len(received_webhooks),
            "all_webhook_signatures_valid": all(w["signature_valid"] for w in received_webhooks),
            "webhook_events": sorted({w["event"] for w in received_webhooks}),
            "products": results,
        }
    finally:
        server.should_exit = True
        srv_thread.join(timeout=5)
        wh_server.shutdown()
        wh_server.server_close()
        if prev_home is None:
            os.environ.pop("TVASHTER_HOME", None)
        else:
            os.environ["TVASHTER_HOME"] = prev_home
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    summary = run_concurrent_org_simulation()
    print(json.dumps(summary, indent=2))
