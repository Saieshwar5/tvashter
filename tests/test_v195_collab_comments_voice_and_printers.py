"""Tests for Tvashter v1.9.5: Real-Time Collab, 3D Review Comments/Approvals, Direct 3D Printers, Live Fab Quotes, Voice & Onboarding."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tvashter.mcp_server import TvashterMCPHandler
from tvashter.server import create_app
from tvashter.suppliers import query_digikey_part, query_lcsc_part, query_mouser_part, submit_fab_quote
from tvashter.workspace import init_project


def test_realtime_websocket_collab_presence_and_optimistic_locking(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "collab_proj"
    init_project(proj, name="Collab Monitor", template="smart-enclosure", empty_workspace=False)
    client = TestClient(create_app(proj))

    with client.websocket_connect("/ws/collab?user=Alice") as ws_a:
        welcome_a = ws_a.receive_json()
        assert welcome_a["type"] == "welcome"
        assert welcome_a["revision"] == 1
        assert len(welcome_a["peers"]) == 1

        with client.websocket_connect("/ws/collab?user=Bob") as ws_b:
            welcome_b = ws_b.receive_json()
            assert welcome_b["type"] == "welcome"
            assert len(welcome_b["peers"]) == 2

            # Alice receives presence_update for Bob joining
            joined_evt = ws_a.receive_json()
            assert joined_evt["type"] == "presence_update"
            assert joined_evt["event"] == "joined"
            assert len(joined_evt["peers"]) == 2

            # REST presence endpoint matches live peers
            pres = client.get("/api/collab/presence")
            assert pres.status_code == 200
            assert len(pres.json()["peers"]) == 2

            # Alice selects a part -> Bob receives selection_changed
            ws_a.send_json({"type": "select_part", "part_id": "enclosure_lid"})
            sel_a = ws_a.receive_json()
            sel_b = ws_b.receive_json()
            assert sel_a["type"] == "selection_changed" and sel_b["part_id"] == "enclosure_lid"

            # Alice commits edit at rev 1 -> advances to rev 2
            ws_a.send_json({"type": "propose_edit", "expected_rev": 1, "change": {"wall_thickness_mm": 2.6}})
            commit_a = ws_a.receive_json()
            commit_b = ws_b.receive_json()
            assert commit_a["type"] == "edit_committed" and commit_a["revision"] == 2
            assert commit_b["revision"] == 2

            # Bob attempts stale edit with expected_rev=1 -> rejected with conflict!
            ws_b.send_json({"type": "propose_edit", "expected_rev": 1, "change": {"wall_thickness_mm": 1.8}})
            rej = ws_b.receive_json()
            assert rej["type"] == "edit_rejected"
            assert rej["current_rev"] == 2

            # REST optimistic check returns 409 on stale rev and 200 on current rev
            r_stale = client.post("/api/collab/check-rev", json={"expected_rev": 1})
            assert r_stale.status_code == 409
            r_ok = client.post("/api/collab/check-rev", json={"expected_rev": 2, "bump": True})
            assert r_ok.status_code == 200
            assert r_ok.json()["current_rev"] == 3


def test_3d_review_comments_replies_and_release_signoff(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "review_proj"
    init_project(proj, name="Review Enclosure", template="smart-enclosure", empty_workspace=False)
    client = TestClient(create_app(proj))

    # Initially ready for release (0 open threads)
    s0 = client.get("/api/comments/summary").json()
    assert s0["ready_for_release"] is True

    # Create a 3D pinned review thread
    c1 = client.post(
        "/api/comments",
        json={
            "body": "Add 0.5mm chamfer around USB-C port lip for cable plug relief.",
            "author": "Priya (ME)",
            "part_id": "enclosure_base",
            "point_mm": [38.0, 0.0, 9.5],
            "category": "dfm",
        },
    )
    assert c1.status_code == 200
    cid = c1.json()["comment"]["id"]
    assert c1.json()["summary"]["open_count"] == 1
    assert c1.json()["summary"]["ready_for_release"] is False

    # Reply via API
    r1 = client.post(f"/api/comments/{cid}/reply", json={"body": "Updated bezel chamfer and re-ran Hardware CI.", "author": "Claude Agent"})
    assert r1.status_code == 200
    assert len(r1.json()["comment"]["replies"]) == 1

    # Approve / Sign-off -> ready_for_release flips True!
    ap = client.post(f"/api/comments/{cid}/status", json={"status": "approved", "actor": "Priya (ME)", "note": "Verified in section view"})
    assert ap.status_code == 200
    assert ap.json()["comment"]["status"] == "approved"
    assert ap.json()["summary"]["ready_for_release"] is True
    assert "Priya (ME)" in ap.json()["summary"]["approvers"]

    # Verify MCP tools work over same project
    mcp = TvashterMCPHandler(proj)
    added = mcp.execute_tool("tvashter_comment_add", {"body": "Check thermal margin", "part_id": "pcb_board", "category": "thermal"})
    assert added["status"] == "open"
    listed = mcp.execute_tool("tvashter_comments_list", {})
    assert len(listed["comments"]) == 2
    assert listed["summary"]["open_count"] == 1


def test_direct_3d_printer_octoprint_and_moonraker_live_http(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "print_proj"
    init_project(proj, name="Print Sensor Box", template="smart-enclosure", empty_workspace=False)

    received: list[dict[str, Any]] = []

    class MockPrinterHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/api/printer":
                body = json.dumps({"state": {"text": "Operational"}, "temperature": {"bed": {"actual": 60.0}, "tool0": {"actual": 210.0}}}).encode()
            elif self.path.startswith("/printer/objects/query"):
                body = json.dumps({"result": {"status": {"print_stats": {"state": "standby"}, "heater_bed": {"temperature": 55.2}}}}).encode()
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            received.append(
                {
                    "path": self.path,
                    "api_key": self.headers.get("X-Api-Key", ""),
                    "content_type": self.headers.get("Content-Type", ""),
                    "has_gcode": b"G28" in raw and b"M104" in raw,
                    "bytes": len(raw),
                }
            )
            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"done": True, "path": self.path}).encode())

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockPrinterHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    try:
        client = TestClient(create_app(proj))
        # Register OctoPrint & Klipper Moonraker printers
        r_octo = client.post(
            "/api/printers",
            json={"name": "Prusa MK4 OctoPrint", "kind": "octoprint", "base_url": f"http://127.0.0.1:{port}", "api_key": "OCTO-SECRET-99"},
        )
        assert r_octo.status_code == 200
        octo_id = r_octo.json()["printer"]["id"]
        assert r_octo.json()["printer"]["has_api_key"] is True
        assert "OCTO-SECRET-99" not in json.dumps(r_octo.json())

        r_klip = client.post(
            "/api/printers",
            json={"name": "Voron 2.4 Klipper", "kind": "moonraker", "base_url": f"http://127.0.0.1:{port}"},
        )
        assert r_klip.status_code == 200
        klip_id = r_klip.json()["printer"]["id"]

        # Query live status from both
        st_octo = client.get(f"/api/printers/{octo_id}/status").json()
        assert st_octo["online"] is True
        assert st_octo["telemetry"]["state"]["text"] == "Operational"

        st_klip = client.get(f"/api/printers/{klip_id}/status").json()
        assert st_klip["online"] is True
        assert st_klip["telemetry"]["result"]["status"]["print_stats"]["state"] == "standby"

        # Upload real generated G-code to OctoPrint via HTTP API & to Moonraker via MCP tool
        up_octo = client.post(f"/api/printers/{octo_id}/print", json={"start_print": True, "layer_height_mm": 0.2}).json()
        assert up_octo["uploaded"] is True
        assert up_octo["started"] is True
        assert up_octo["sliced"]["size_bytes"] > 200

        mcp = TvashterMCPHandler(proj)
        up_klip = mcp.execute_tool("tvashter_printer_send", {"printer_id": klip_id, "start_print": False})
        assert up_klip["uploaded"] is True

        assert len(received) == 2
        assert received[0]["path"] == "/api/files/local"
        assert received[0]["api_key"] == "OCTO-SECRET-99"
        assert received[0]["has_gcode"] is True
        assert received[1]["path"] == "/server/files/upload"
        assert received[1]["has_gcode"] is True
    finally:
        srv.shutdown()
        srv.server_close()


def test_live_distributors_fab_quotes_ui_mode_onboarding_and_voice(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "fab_proj"
    init_project(proj, name="Fab Ready Unit", template="smart-enclosure", empty_workspace=False)

    class MockSupplierFabServer(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            if self.path.startswith("/lcsc"):
                self.wfile.write(json.dumps({"mpn": "ESP32-S3-WROOM-1", "lcsc": "C2913202", "stock_qty": 77000, "lead_time_days": 2}).encode())
            else:
                self.wfile.write(json.dumps({"ManufacturerProductNumber": "SCD41-D-R2", "QuantityAvailable": 4200, "UnitPrice": 18.9}).encode())

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            if self.path.startswith("/mouser"):
                self.wfile.write(json.dumps({"mpn": "TP4056", "stock_qty": 95000, "lead_time_days": 3}).encode())
            else:
                self.wfile.write(
                    json.dumps(
                        {
                            "quote_id": "LIVE-JLC-9001",
                            "unit_price_usd": 6.45,
                            "total_price_usd": round(6.45 * body["qty"], 2),
                            "lead_time_days": 4,
                            "received_artifacts": len(body.get("artifacts", [])),
                        }
                    ).encode()
                )

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockSupplierFabServer)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    try:
        lc = query_lcsc_part("C2913202", endpoint_url=f"http://127.0.0.1:{port}/lcsc")
        assert lc is not None and lc["source"] == "lcsc_live" and lc["stock_qty"] == 77000

        dk = query_digikey_part("SCD41", endpoint_url=f"http://127.0.0.1:{port}/digikey", token="dk_tok")
        assert dk is not None and dk["source"] == "digikey_live" and dk["stock_qty"] == 4200

        ms = query_mouser_part("TP4056", endpoint_url=f"http://127.0.0.1:{port}/mouser", api_key="ms_key")
        assert ms is not None and ms["source"] == "mouser_live" and ms["stock_qty"] == 95000

        # Live HTTP fab quote upload
        live_q = submit_fab_quote(proj, vendor="jlcpcb", process="pcba", qty=25, endpoint_url=f"http://127.0.0.1:{port}/quote")
        assert live_q["source"] == "jlcpcb_live_api"
        assert live_q["quote"]["quote_id"] == "LIVE-JLC-9001"
        assert live_q["quote"]["received_artifacts"] >= 2
    finally:
        srv.shutdown()
        srv.server_close()

    # Offline DFM estimator + REST + MCP + UI mode/onboarding + Voice endpoint
    client = TestClient(create_app(proj))
    rq = client.post("/api/suppliers/fab-quote", json={"vendor": "xometry", "process": "cnc", "qty": 5})
    assert rq.status_code == 200
    assert rq.json()["quote"]["total_price_usd"] > 0
    assert len(rq.json()["artifacts"]) >= 1

    ap = client.post("/api/appearance", json={"ui_mode": "beginner", "onboarding_completed": True})
    assert ap.status_code == 200
    assert ap.json()["ui_mode"] == "beginner"
    assert ap.json()["onboarding_completed"] is True

    # Voice upload endpoint returns structured response without crashing even with minimal audio payload
    rv = client.post("/api/voice/transcribe", files={"file": ("note.wav", b"RIFF0000WAVEfmt ", "audio/wav")})
    assert rv.status_code == 200
    assert "engine" in rv.json() or "transcript" in rv.json()
