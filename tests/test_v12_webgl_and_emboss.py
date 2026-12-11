"""Tests for Tvashter v1.2 Offline WebGL2 PBR .GLB Parser & 3D Text/SVG Emboss Engine."""

from __future__ import annotations

import json
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import uvicorn

from tvashter.engine import (
    add_emboss_feature,
    build_assembly,
    export_assembly,
    list_emboss_features,
    parse_svg_primitives,
    remove_emboss_feature,
    verify_assembly,
)
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.server import create_app
from tvashter.workspace import init_project


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_webgl_glb_parser_validates_syntax_and_parses_curved_desk_lamp(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    webgl_js = repo_root / "src" / "tvashter" / "web" / "vendor" / "tvashter-webgl.js"
    assert webgl_js.exists()

    # 1. Verify zero syntax errors in vendor WebGL2 JS
    chk = subprocess.run(["node", "--check", str(webgl_js)], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, f"tvashter-webgl.js syntax error:\n{chk.stderr}"

    # 2. Export a real curved desk-lamp assembly (cylinder base + tube stem + cone shade) to binary .glb
    proj = tmp_path / "lamp"
    init_project(proj, name="Curved Desk Lamp", template="desk-lamp", empty_workspace=False)
    asm = build_assembly(proj)
    exports = export_assembly(asm, proj)
    glb_path = proj / exports["glb"]
    assert glb_path.exists()

    # 3. Execute parseGLB() in real Node.js against the exported binary .glb
    node_script = (
        f"const fs = require('fs');"
        f"const mod = require({json.dumps(str(webgl_js))});"
        f"const buf = fs.readFileSync({json.dumps(str(glb_path))});"
        f"const parsed = mod.parseGLB(buf);"
        f"console.log(JSON.stringify({{"
        f"  sceneName: parsed.sceneName,"
        f"  meshCount: parsed.meshes.length,"
        f"  totalVertices: parsed.totalVertices,"
        f"  totalTriangles: parsed.totalTriangles,"
        f"  partIds: parsed.meshes.map(m => m.partId),"
        f"  shapes: parsed.meshes.map(m => m.extras.shape),"
        f"  boundsMaxMm: parsed.boundsMaxMm,"
        f"  firstMetallic: parsed.meshes[0].material.metallic"
        f"}}));"
    )
    run = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, check=False)
    assert run.returncode == 0, f"Node parseGLB failed:\n{run.stderr}"
    info = json.loads(run.stdout)

    assert info["sceneName"] == "Curved Desk Lamp"
    assert info["meshCount"] >= 4
    assert "lamp_base" in info["partIds"]
    assert "lamp_stem" in info["partIds"]
    assert "lamp_shade" in info["partIds"]
    assert "cylinder" in info["shapes"]
    assert "tube" in info["shapes"]
    assert "cone" in info["shapes"]
    assert info["totalTriangles"] > 150
    assert info["boundsMaxMm"][2] > 200.0  # Lamp stands >200mm tall in CAD Z-up mm
    assert info["firstMetallic"] > 0.5  # Aluminum base has metallic PBR factor


def test_text_and_svg_emboss_deboss_export_and_ci_pass(tmp_path: Path) -> None:
    proj = tmp_path / "emboss-box"
    init_project(proj, name="Branded Air Monitor", template="smart-enclosure", empty_workspace=False)

    # 1. Raised text emboss on top lid
    f1 = add_emboss_feature(proj, part_id="enclosure_lid", face="top", text="TVASHTER V1", depth_mm=0.8, height_mm=5.5)
    assert f1["mode"] == "emboss"

    # 2. Engraved SVG logo deboss on front wall
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
        '<rect x="4" y="4" width="32" height="32"/>'
        '<circle cx="20" cy="20" r="10"/>'
        '<path d="M 10 20 L 30 20 M 20 10 L 20 30 Z"/>'
        "</svg>"
    )
    segs = parse_svg_primitives(svg, target_height_mm=10.0)
    assert len(segs) >= 20
    f2 = add_emboss_feature(proj, part_id="wall_front", face="front", svg_content=svg, depth_mm=-0.6, height_mm=8.0)
    assert f2["mode"] == "deboss"
    assert len(list_emboss_features(proj)) == 2

    # 3. Build, export, and verify Hardware CI passes with zero false collisions
    asm = build_assembly(proj)
    part_ids = {p.part_id for p in asm.parts}
    assert f1["id"] in part_ids
    assert f2["id"] in part_ids

    exports = export_assembly(asm, proj)
    assert (proj / exports["glb"]).stat().st_size > 2000
    assert (proj / exports["stl"]).stat().st_size > 2000
    assert (proj / exports["step"]).stat().st_size > 2000

    report = verify_assembly(asm, proj)
    assert report.passed, f"Hardware CI failed after embossing: {report.to_dict()}"

    # 4. Removal works cleanly
    assert remove_emboss_feature(proj, f2["id"]) is True
    assert len(list_emboss_features(proj)) == 1


def test_emboss_mcp_and_http_static_webgl_routes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "web-emboss"
    init_project(proj, name="WebGL Studio Test", template="smart-enclosure", empty_workspace=False)

    # MCP tvashter_emboss tool
    handler = TvashterMCPHandler(proj)
    res = handler.execute_tool(
        "tvashter_emboss",
        {"part_id": "enclosure_lid", "face": "top", "text": "PRO", "depth_mm": 1.0, "height_mm": 6.0},
    )
    assert res["passed"] is True
    assert res["feature"]["id"] == "emboss_001"

    # Live FastAPI server check for /static/tvashter-webgl.js and /api/parts/emboss
    port = _free_port()
    app = create_app(proj)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{base}/static/tvashter-webgl.js", timeout=2) as resp:
                    js_body = resp.read().decode("utf-8")
                    assert "TvashterWebGLRenderer" in js_body
                    assert "parseGLB" in js_body
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise AssertionError("Server did not start in time")

        req = urllib.request.Request(
            f"{base}/api/parts/emboss",
            data=json.dumps({"part_id": "wall_back", "face": "back", "text": "SN-01", "depth_mm": -0.5}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            created = json.loads(resp.read().decode("utf-8"))
        assert created["feature"]["mode"] == "deboss"
        assert len(created["state"]["emboss_features"]) == 2
    finally:
        server.should_exit = True
        thread.join(timeout=5)
