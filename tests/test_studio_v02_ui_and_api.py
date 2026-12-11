"""End-to-end tests for Tvashter v0.2 3-Panel Studio UI, 6 Visual Tools, Chat, Snapshots & APIs."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import uvicorn
from PIL import Image

from tvashter.server import create_app
from tvashter.workspace import init_project


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_json(url: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_multipart(url: str, filename: str, content: bytes) -> dict:
    boundary = "----TvashterTestBoundary7MA4YWxkTrZu0gW"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def test_studio_html_offline_and_js_syntax(tmp_path: Path) -> None:
    html_path = Path(__file__).resolve().parents[1] / "src" / "tvashter" / "web" / "index.html"
    html = html_path.read_text(encoding="utf-8")

    # Verify offline-only (no external CDN scripts/styles)
    assert "cdn.jsdelivr.net" not in html
    assert "unpkg.com" not in html
    assert "fonts.googleapis.com" not in html

    # Verify key 3-panel UX elements exist
    for token in (
        "obsidian_forge",
        "neutral_matte",
        "data-tool=\"select\"",
        "data-tool=\"pencil\"",
        "data-tool=\"pin\"",
        "data-tool=\"area\"",
        "data-tool=\"move\"",
        "data-tool=\"ruler\"",
        "viewcube",
        "scaleRefSelect",
        "compareModal",
        "settingsModal",
        "galleryModal",
    ):
        assert token in html, f"Missing expected UI control: {token}"

    # Validate JS syntax with node --check
    match = re.search(r"<script>([\s\S]*)</script>", html)
    assert match, "Missing inline <script> block"
    js_file = tmp_path / "studio_check.js"
    js_file.write_text(match.group(1), encoding="utf-8")
    res = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"JavaScript syntax error:\n{res.stderr}"


def test_full_v02_studio_workflow_empty_chat_tools_snapshots_and_settings(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    initial = tmp_path / "projects" / "seed-device"
    init_project(initial, name="Seed Device")

    app = create_app(initial)
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    try:
        # Wait for server
        for _ in range(40):
            try:
                status = _http_json(f"{base}/api/status")
                break
            except Exception:
                time.sleep(0.08)
        else:
            raise AssertionError("Studio server failed to boot")

        assert status["project_name"] == "Seed Device"
        assert status["is_empty"] is False

        # 1. Create a brand new EMPTY project (UX rule: right workspace completely blank)
        empty_state = _http_json(
            f"{base}/api/projects/create",
            {"name": "Air Quality Pod", "empty_workspace": True},
        )
        assert empty_state["project_name"] == "Air Quality Pod"
        assert empty_state["is_empty"] is True
        assert empty_state["assembly"]["part_count"] == 0
        assert empty_state["verification"]["passed"] is True

        # Empty PNG render succeeds cleanly
        with urllib.request.urlopen(f"{base}/api/renders/iso.png", timeout=10) as r:
            assert r.read(8).startswith(b"\x89PNG\r\n\x1a\n")

        # 2. First Chat prompt turns empty workspace into real 3D build + Snapshot #1
        turn1 = _http_json(
            f"{base}/api/chat",
            {
                "message": "Build a compact PETG air quality monitor 80mm long with 2.4mm walls",
                "provider": "claude",
                "effort": "balanced",
            },
        )
        assert turn1["state"]["is_empty"] is False
        assert turn1["state"]["assembly"]["part_count"] > 5
        assert turn1["state"]["parameters"]["case_length_mm"]["value"] == 80.0
        assert turn1["state"]["parameters"]["wall_thickness_mm"]["value"] == 2.4
        snap1_id = turn1["turn"]["snapshot"]["id"]
        assert snap1_id == "snap_001"

        # 3. Test 6 Visual Guidance Tools: Pencil Sketch PNG, Numbered Pin, Area, Move Ghost
        buf = io.BytesIO()
        Image.new("RGBA", (64, 48), (249, 115, 22, 200)).save(buf, format="PNG")
        data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

        sketch_res = _http_json(
            f"{base}/api/pins/sketch",
            {
                "part_id": "enclosure_lid",
                "note": "Add air intake slots here",
                "camera_angle": {"yaw": 0.68, "pitch": 0.52},
                "sketch_data_url": data_url,
            },
        )
        sketch_pin = sketch_res["pin"]
        assert sketch_pin["kind"] == "sketch"
        assert sketch_pin["sketch_image"].endswith("_sketch.png")
        with urllib.request.urlopen(f"{base}/api/pins/{sketch_pin['id']}/sketch.png", timeout=10) as r:
            assert r.read(8).startswith(b"\x89PNG\r\n\x1a\n")

        area_res = _http_json(
            f"{base}/api/pins",
            {
                "part_id": "wall_front",
                "note": "Recess display bezel in this area",
                "kind": "area",
                "area_bounds_mm": [[10, 10, 0], [50, 40, 0]],
            },
        )
        assert area_res["pin"]["kind"] == "area"
        assert area_res["pin"]["badge_number"] == 2

        move_res = _http_json(
            f"{base}/api/pins",
            {
                "part_id": "battery_cell",
                "note": "Shift battery slightly right",
                "kind": "move_ghost",
                "point_mm": [20.0, 0.0, 6.0],
                "move_target_mm": [24.0, 0.0, 6.0],
            },
        )
        assert move_res["pin"]["kind"] == "move_ghost"
        assert move_res["pin"]["move_target_mm"] == [24.0, 0.0, 6.0]

        # 4. Upgrade battery to 18650 + auto-fit + resolve attached pins in Chat
        turn2 = _http_json(
            f"{base}/api/chat",
            {
                "message": "Upgrade to 18650 battery and auto-fix clearance and apply my pins",
                "provider": "codex",
                "effort": "deep",
                "attachments": [
                    {"pin_id": sketch_pin["id"]},
                    {"pin_id": area_res["pin"]["id"]},
                    {"pin_id": move_res["pin"]["id"]},
                ],
            },
        )
        st2 = turn2["state"]
        assert st2["parameters"]["battery_type"]["value"] == "cell_18650"
        assert st2["verification"]["passed"] is True
        assert st2["parameters"]["case_depth_mm"]["value"] > 52.0
        assert st2["parameters"]["case_height_mm"]["value"] > 24.0
        assert len(st2["pins"]) == 0  # pins resolved cleanly!

        # 5. Human Lock enforcement through Chat
        _http_json(f"{base}/api/params/lock", {"key": "case_height_mm", "locked": True})
        locked_h = st2["parameters"]["case_height_mm"]["value"]
        turn3 = _http_json(
            f"{base}/api/chat",
            {"message": "Change height to 16mm", "provider": "agy", "effort": "fast"},
        )
        assert turn3["state"]["parameters"]["case_height_mm"]["value"] == locked_h
        assert "locked" in turn3["turn"]["assistant_message"]["metadata"]["lock_warning"].lower()

        # 6. Material Swatches update real mass
        mass_before = turn3["state"]["assembly"]["total_mass_g"]
        mat_state = _http_json(
            f"{base}/api/parts/material",
            {"part_id": "enclosure_base", "swatch": "BRASS_RAW"},
        )
        assert mat_state["assembly"]["total_mass_g"] > mass_before

        # 7. Side-by-Side Compare & 1-Click Restore
        cmp_res = _http_json(f"{base}/api/snapshots/{snap1_id}/compare")
        assert cmp_res["left"]["id"] == snap1_id
        assert cmp_res["delta"]["mass_g"] > 0

        restored = _http_json(f"{base}/api/snapshots/{snap1_id}/restore", {})
        assert restored["state"]["parameters"]["battery_type"]["value"] == "lipo_603450"

        # 8. Second Opinion Audit, Rules Sync, Appearance, Provider Override & File Import
        audit_res = _http_json(
            f"{base}/api/audit",
            {"reviewer_provider": "codex", "author_provider": "claude"},
        )
        assert audit_res["audit"]["reviewer_provider"] == "codex"
        assert len(audit_res["audit"]["findings"]) >= 1

        rules_res = _http_json(
            f"{base}/api/rules",
            {"scope": "project", "rules": ["Always use M3 brass heat-set inserts"]},
        )
        assert "Always use M3 brass heat-set inserts" in rules_res["project"]

        ap_res = _http_json(
            f"{base}/api/appearance",
            {"theme": "neutral_matte", "chat_side": "right", "units": "in"},
        )
        assert ap_res["theme"] == "neutral_matte"
        assert ap_res["chat_side"] == "right"
        assert ap_res["units_display"] == "in"

        ov_res = _http_json(
            f"{base}/api/providers/claude/override",
            {"binary_path": "/usr/local/bin/custom-claude"},
        )
        claude_entry = next(p for p in ov_res["providers"] if p["id"] == "claude")
        assert claude_entry["override"]["binary_path"] == "/usr/local/bin/custom-claude"

        imp_stl = _http_multipart(f"{base}/api/import", "sensor_ref.stl", b"solid ref\nendsolid ref\n")
        assert imp_stl["path"] == "mech/imports/sensor_ref.stl"
        imp_pdf = _http_multipart(f"{base}/api/import", "scd41.pdf", b"%PDF-1.4\n")
        assert imp_pdf["path"] == "elec/datasheets/scd41.pdf"

        # 9. Switch back to initial project cleanly
        switched = _http_json(f"{base}/api/projects/select", {"path": str(initial)})
        assert switched["project_name"] == "Seed Device"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
