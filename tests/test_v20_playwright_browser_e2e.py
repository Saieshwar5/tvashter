"""End-to-end live Chromium browser verification of Tvashter v2.0 Studio UI via Playwright."""

from __future__ import annotations

import os
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import uvicorn

from tvashter.engine import build_assembly
from tvashter.sim import run_industrial_sim_suite
from tvashter.server import create_app
from tvashter.workspace import init_project


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.1)
    raise TimeoutError(f"Server did not become ready at {url}")


def _find_chromium_executable() -> str | None:
    candidates = [
        "/opt/ms-playwright/chromium-1255/chrome-linux64/chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def test_full_studio_ui_live_chromium_e2e(tmp_path: Path, monkeypatch) -> None:
    playwright = pytest.importorskip("playwright.sync_api")

    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "home"))
    proj = tmp_path / "browser_e2e_sensor"
    init_project(proj, name="Chromium E2E Sensor", template="smart-enclosure", empty_workspace=False)

    # Pre-run real CalculiX FEA + 3D FVM Thermal so 3D Field overlays display authentic solver fields
    asm = build_assembly(proj)
    run_industrial_sim_suite(asm, proj, load_n=25.0, power_w=1.8)

    app = create_app(proj)
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    _wait_ready(f"{base}/healthz")

    console_errors: list[str] = []
    page_errors: list[str] = []

    try:
        with playwright.sync_playwright() as p:
            exe = _find_chromium_executable()
            launch_kwargs = {
                "headless": True,
                "args": ["--no-sandbox", "--disable-dev-shm-usage", "--use-gl=angle", "--use-angle=swiftshader"],
            }
            if exe:
                launch_kwargs["executable_path"] = exe
            browser = p.chromium.launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(base, wait_until="domcontentloaded")
            page.wait_for_function("() => document.getElementById('topProjectName').textContent.includes('Chromium E2E Sensor')", timeout=10000)

            # 1. Verify live /ws/collab presence pill & non-blank 3D canvas rendering
            page.wait_for_function("() => document.getElementById('collabPresenceText').textContent.includes('online')", timeout=5000)
            canvas_len = page.evaluate("() => document.getElementById('canvas3d').toDataURL('image/png').length")
            assert canvas_len > 2500, f"Expected rendered 3D viewport pixels, got PNG len={canvas_len}"

            # 2. Parts & Feature Tree drawer + Persp/Ortho toggle + Section Plane + 3D FEA/Thermal Field
            page.click("#togglePartsBtn")
            assert page.locator("#partsDrawer").is_visible()
            assert page.locator("#partsList .part-row").count() >= 5

            page.click("#projToggleBtn")
            assert "Ortho" in page.locator("#projToggleBtn").inner_text()

            page.select_option("#sectionAxisSelect", "x")
            assert page.locator("#sectionPosSlider").is_visible()
            page.select_option("#sectionAxisSelect", "none")

            page.click("#heatmapToggleBtn")
            page.wait_for_function("() => document.getElementById('fieldLegendHud').textContent.includes('MPa')", timeout=6000)
            assert page.locator("#fieldLegendHud").is_visible()

            page.click("#heatmapToggleBtn")
            page.wait_for_function("() => document.getElementById('fieldLegendHud').textContent.includes('°C')", timeout=6000)
            assert "°C" in page.locator("#fieldLegendHud").inner_text()

            # 3. 3D Review Comments drawer -> post comment -> approve sign-off
            page.click("#toggleCommentsBtn")
            assert page.locator("#commentsDrawer").is_visible()
            page.fill("#newCommentInput", "Check lid snap tolerance before CNC run")
            page.click("#addCommentBtn")
            page.wait_for_function("() => document.getElementById('commentsList').textContent.includes('Check lid snap tolerance')", timeout=5000)
            page.locator("#commentsList [data-cmt-status$=':approved']").first.click()
            page.wait_for_function("() => document.getElementById('commentsSignoffBadge').textContent.includes('approved')", timeout=5000)

            # 4. Beginner vs Pro Mode Toggle + Onboarding Tour Modal
            page.click("#uiModeToggleBtn")
            page.wait_for_function("() => document.documentElement.getAttribute('data-ui-mode') === 'beginner'", timeout=4000)
            assert not page.locator("#sectionAxisSelect").is_visible()
            page.click("#uiModeToggleBtn")
            page.wait_for_function("() => document.documentElement.getAttribute('data-ui-mode') === 'pro'", timeout=4000)
            assert page.locator("#sectionAxisSelect").is_visible()

            page.click("#openOnboardingBtn")
            assert page.locator("#onboardingModal").is_visible()
            page.click("#completeOnboardingBtn")
            assert not page.locator("#onboardingModal").is_visible()

            # 5. Circuit, Parts & Cost (Instant Fab Quote), Checks, and Org & Ops Admin Dashboard
            page.click("[data-tab='circuit']")
            assert page.locator("#tab-circuit").is_visible()

            page.click("[data-tab='bom']")
            assert page.locator("#tab-bom").is_visible()
            page.click("#requestFabQuoteBtn")
            page.wait_for_function("() => document.getElementById('fabQuoteOut').textContent.includes('JLCPCB')", timeout=8000)

            page.click("[data-tab='checks']")
            assert page.locator("#tab-checks").is_visible()
            assert page.locator("#checksGrid .info-card").count() >= 4

            page.click("[data-tab='org']")
            assert page.locator("#tab-org").is_visible()
            page.wait_for_function("() => document.getElementById('orgHealthBadge').textContent.includes('v2.0.0')", timeout=5000)
            page.fill("#orgTokNameInput", "Playwright-CI-Agent")
            page.fill("#orgTokTenantInput", "qa-tenant")
            page.fill("#orgTokProjectsInput", "browser_e2e_sensor")
            page.click("#orgCreateTokenBtn")
            page.wait_for_function("() => document.getElementById('orgNewTokenSecret').textContent.includes('tva_')", timeout=5000)
            assert "Playwright-CI-Agent" in page.locator("#orgTokensList").inner_text()
            assert "qa-tenant" in page.locator("#orgAuditTableBody").inner_text()

            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=3.0)

    assert not page_errors, f"Uncaught JS page errors in Studio UI: {page_errors}"
    assert not console_errors, f"Browser console.error messages in Studio UI: {console_errors}"
