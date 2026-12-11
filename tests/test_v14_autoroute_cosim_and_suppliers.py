"""Tests for Tvashter v1.4 2-Layer PCB Autorouter, 3D Mechanical Co-Sim, FlateDecode PDF & Suppliers."""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
import zlib
from pathlib import Path

import uvicorn

from tvashter.bom import generate_bom
from tvashter.ecad import (
    autoroute_project_pcb,
    build_kicad_and_fab_pack,
    index_datasheets,
    run_pcb_mechanical_cosim,
    search_datasheets,
)
from tvashter.engine import build_assembly
from tvashter.mcp_server import TvashterMCPHandler
from tvashter.server import create_app
from tvashter.suppliers import lookup_supplier_part, quote_bom_suppliers
from tvashter.workspace import init_project, update_params


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_two_layer_astar_autorouter_kicad_vias_ground_pour_and_gerbers(tmp_path: Path) -> None:
    proj = tmp_path / "pcb-routed"
    init_project(proj, name="Autorouted Air Monitor", template="smart-enclosure", empty_workspace=False)

    routed = autoroute_project_pcb(proj, grid_mm=0.5)
    assert routed["drc_passed"] is True
    assert routed["unrouted_count"] == 0
    assert routed["routed_count"] >= 4
    assert routed["segment_count"] >= routed["routed_count"]
    assert routed["total_trace_length_mm"] > 20.0
    assert routed["ground_pour"]["layer"] == "B.Cu"

    # Build KiCad + JLCPCB Fab Pack and confirm autorouted segments + B.Cu GND zone + Gerbers
    pack = build_kicad_and_fab_pack(proj)
    assert pack["autoroute"]["drc_passed"] is True
    pcb_txt = (proj / pack["kicad_pcb"]).read_text(encoding="utf-8")
    assert "(segment " in pcb_txt
    assert '(zone (net ' in pcb_txt
    assert '(net_name "GND")' in pcb_txt

    gerbers = proj / pack["fab_pack"]["gerbers_dir"]
    fcu_txt = (gerbers / "main-F_Cu.gtl").read_text(encoding="utf-8")
    bcu_txt = (gerbers / "main-B_Cu.gbl").read_text(encoding="utf-8")
    drl_txt = (gerbers / "main-PTH.drl").read_text(encoding="utf-8")
    assert "D01*" in fcu_txt
    assert "G36*" in bcu_txt and "G37*" in bcu_txt
    assert "T2C0.300" in drl_txt


def test_3d_pcb_mechanical_cosim_catches_lid_clash_and_exports_step(tmp_path: Path) -> None:
    proj = tmp_path / "cosim-box"
    init_project(proj, name="CoSim Box", template="smart-enclosure", empty_workspace=False)

    # 1. Default 24mm height has generous lid clearance over all PCB components -> PASS
    res_ok = run_pcb_mechanical_cosim(proj, use_kicad_cli=False)
    assert res_ok["passed"] is True
    assert res_ok["interference_count"] == 0
    assert res_ok["min_lid_clearance_mm"] >= 2.0
    step_path = proj / res_ok["pcb_step_path"]
    assert step_path.exists()
    assert "ISO-10303-21;" in step_path.read_text(encoding="utf-8")

    # 2. Shrink enclosure height down to 14mm (min bound) so tall 6.5mm CO2 sensor collides with top lid (13.3mm > 11.8mm) -> FAIL
    update_params(proj, {"case_height_mm": 14.0}, actor="human")
    res_fail = run_pcb_mechanical_cosim(proj, use_kicad_cli=False)
    assert res_fail["passed"] is False
    assert res_fail["interference_count"] >= 1


def test_flatedecode_pdf_extraction_and_supplier_quotes_mcp_http(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "pdf-sup"
    init_project(proj, name="Supplier Test Device", template="smart-enclosure", empty_workspace=False)

    # 1. Craft a real zlib FlateDecode compressed PDF datasheet in elec/datasheets/
    ds_dir = proj / "elec" / "datasheets"
    ds_dir.mkdir(parents=True, exist_ok=True)
    stream_payload = b"BT /F1 12 Tf 72 720 Td (INA219BIDCNR Zero-Drift Bidirectional Current Monitor I2C Addr 0x40 Max 26V) Tj ET"
    compressed = zlib.compress(stream_payload)
    pdf_bytes = (
        b"%PDF-1.4\n1 0 obj\n<< /Length "
        + str(len(compressed)).encode("ascii")
        + b" /Filter /FlateDecode >>\nstream\n"
        + compressed
        + b"\nendstream\nendobj\n%%EOF\n"
    )
    (ds_dir / "ina219_compressed.pdf").write_bytes(pdf_bytes)

    idx_info = index_datasheets(proj)
    assert idx_info["local_count"] == 1
    hits = search_datasheets(proj, query="INA219BIDCNR 0x40")
    assert len(hits) >= 1
    assert "INA219" in hits[0]["part_number"] or "INA219BIDCNR" in hits[0]["summary"]

    # 2. Distributor pricing & stock quote engine
    q_esp = lookup_supplier_part("ESP32-S3-WROOM-1", use_live_api=False)
    assert q_esp["lcsc"] == "C2913202"
    assert q_esp["stock_qty"] > 1000
    assert q_esp["breaks_usd"]["1000"] < q_esp["breaks_usd"]["1"]

    asm = build_assembly(proj)
    bom = generate_bom(asm, proj)
    quote = quote_bom_suppliers(bom, use_live_api=False)
    assert quote["line_count"] == bom["item_count"]
    assert quote["all_in_stock"] is True
    assert quote["total_qty1000_usd"] < quote["total_qty1_usd"]

    # 3. MCP tools
    handler = TvashterMCPHandler(proj)
    assert handler.execute_tool("tvashter_ecad_autoroute", {})["drc_passed"] is True
    assert handler.execute_tool("tvashter_ecad_cosim", {})["passed"] is True
    assert handler.execute_tool("tvashter_supplier_quote", {})["all_in_stock"] is True

    # 4. Live HTTP endpoints
    port = _free_port()
    app = create_app(proj)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{base}/api/ecad/cosim", timeout=2) as r:
                    cosim = json.loads(r.read().decode("utf-8"))
                    assert cosim["passed"] is True
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise AssertionError("Server did not start in time")

        req = urllib.request.Request(
            f"{base}/api/ecad/autoroute",
            data=json.dumps({"grid_mm": 0.5}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            ar = json.loads(r.read().decode("utf-8"))
        assert ar["drc_passed"] is True

        with urllib.request.urlopen(f"{base}/api/suppliers/quote?live=false", timeout=10) as r:
            sq = json.loads(r.read().decode("utf-8"))
        assert sq["all_in_stock"] is True
    finally:
        server.should_exit = True
        t.join(timeout=5)
