"""Tests for Tvashter v1.5 Industrial Solvers (CalculiX/Elmer/MuJoCo), Concurrent Org MCP, Rate Limits, Webhooks, Voice & Packaging."""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import uvicorn

from tvashter.engine import build_assembly
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.org import create_token
from tvashter.server import create_app
from tvashter.sim import (
    generate_blender_turntable_script,
    run_calculix_volumetric_fea,
    run_elmer_cfd_thermal,
    run_industrial_sim_suite,
    run_mujoco_dynamics,
)
from tvashter.voice import detect_whisper
from tvashter.workspace import init_project


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_calculix_fea_elmer_cfd_mujoco_dynamics_and_turntable(tmp_path: Path) -> None:
    # 1. Smart enclosure: Gmsh .geo + CalculiX .inp + Elmer .sif + Blender 360 turntable
    box_dir = tmp_path / "enclosure"
    init_project(box_dir, name="Industrial Box", template="smart-enclosure", empty_workspace=False)
    box_asm = build_assembly(box_dir)

    fea = run_calculix_volumetric_fea(box_asm, box_dir, load_n=25.0, use_native_cli=False)
    assert fea["passed"] is True
    assert fea["node_count"] > 40
    assert fea["element_count"] >= 32
    assert (box_dir / fea["geo_path"]).exists()
    inp_txt = (box_dir / fea["inp_path"]).read_text(encoding="utf-8")
    assert "*ELEMENT, TYPE=C3D8" in inp_txt
    assert "*STATIC" in inp_txt

    cfd = run_elmer_cfd_thermal(box_asm, box_dir, power_w=1.8, ambient_c=25.0, airflow_m_s=0.2)
    assert cfd["passed"] is True
    assert cfd["shell_temp_c"] < 55.0
    sif_txt = (box_dir / cfd["sif_path"]).read_text(encoding="utf-8")
    assert 'Equation = "Heat Equation"' in sif_txt
    assert 'Equation = "Navier-Stokes"' in sif_txt

    tt = generate_blender_turntable_script(box_asm, box_dir, frames=24)
    tt_txt = (box_dir / tt["script_path"]).read_text(encoding="utf-8")
    assert "ShaderNodeTexSky" in tt_txt
    assert "scene.frame_end = 24" in tt_txt

    # 2. Robot Arm Link: MuJoCo MJCF + shoulder servo torque margin
    arm_dir = tmp_path / "robot-arm"
    init_project(arm_dir, name="2DOF Arm", template="robot-arm-link", empty_workspace=False)
    arm_dyn = run_mujoco_dynamics(build_assembly(arm_dir), arm_dir, payload_g=150.0)
    assert arm_dyn["mode"] == "robotic_arm_dynamics"
    assert arm_dyn["passed"] is True
    assert arm_dyn["torque_safety_factor"] >= 1.5
    mjcf_root = ET.fromstring((arm_dir / arm_dyn["mjcf_path"]).read_text(encoding="utf-8"))
    assert mjcf_root.tag == "mujoco"
    assert len(mjcf_root.findall(".//joint")) >= 1

    # 3. Mini Drone Frame: MuJoCo MJCF + thrust-to-weight ratio
    drone_dir = tmp_path / "drone"
    init_project(drone_dir, name="Quad Mini", template="mini-drone-frame", empty_workspace=False)
    drone_dyn = run_mujoco_dynamics(build_assembly(drone_dir), drone_dir, payload_g=100.0)
    assert drone_dyn["mode"] == "aerial_multirotor_dynamics"
    assert drone_dyn["passed"] is True
    assert drone_dyn["thrust_to_weight_ratio"] >= 2.0

    # 4. Combined suite + MCP tool
    handler = TvashterMCPHandler(box_dir)
    mcp_res = handler.execute_tool("tvashter_simulate_industrial", {"load_n": 20.0})
    assert mcp_res["passed"] is True
    assert run_industrial_sim_suite(box_asm, box_dir)["passed"] is True


def test_concurrent_four_agent_org_simulation_and_signed_webhooks(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    scripts_dir = str(repo_root / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from simulate_concurrent_org import run_concurrent_org_simulation

    summary = run_concurrent_org_simulation(work_dir=tmp_path / "concurrent_sim")
    assert summary["concurrent_products"] == 4
    assert summary["all_completed"] is True
    assert summary["all_industrial_passed"] is True
    assert summary["webhooks_received"] >= 8
    assert summary["all_webhook_signatures_valid"] is True
    assert "job.awaiting_approval" in summary["webhook_events"]
    assert "job.completed" in summary["webhook_events"]
    modes = {p["mujoco_mode"] for p in summary["products"]}
    assert "robotic_arm_dynamics" in modes
    assert "aerial_multirotor_dynamics" in modes


def test_mcp_token_rate_limiting_429_voice_and_deployment_assets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "rate-proj"
    init_project(proj, name="Rate Limit Device", template="smart-enclosure", empty_workspace=False)
    tok = create_token("Tight Quota Agent", scope="read_only")["token"]

    port = _free_port()
    app = create_app(proj, mcp_rate_limit=3)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{base}/api/voice/status", timeout=2) as r:
                    v = json.loads(r.read().decode("utf-8"))
                    assert "installed" in v
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise AssertionError("Server did not start in time")

        # First 3 MCP calls succeed; 4th triggers HTTP 429 Too Many Requests with Retry-After
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode("utf-8")
        for _ in range(3):
            req = urllib.request.Request(
                f"{base}/mcp",
                data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                assert resp.status == 200

        req4 = urllib.request.Request(
            f"{base}/mcp",
            data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"},
            method="POST",
        )
        got_429 = False
        try:
            urllib.request.urlopen(req4, timeout=5)
        except urllib.error.HTTPError as err:
            assert err.code == 429
            assert err.headers.get("Retry-After") is not None
            got_429 = True
        assert got_429, "Expected 4th MCP call to be rate-limited with HTTP 429"
    finally:
        server.should_exit = True
        t.join(timeout=5)

    # Verify voice detector and production Linux deploy/packaging manifests
    assert isinstance(detect_whisper()["installed"], bool)
    repo_root = Path(__file__).resolve().parents[1]
    assert "reverse_proxy /mcp" in (repo_root / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert "tailscale serve" in (repo_root / "deploy" / "tailscale-serve.sh").read_text(encoding="utf-8")
    assert "pkgname=tvashter" in (repo_root / "packaging" / "arch" / "PKGBUILD").read_text(encoding="utf-8")
