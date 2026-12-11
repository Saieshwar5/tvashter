# Tvashter v2.0 — AI-First Physical Product Engineering Studio

**Tvashter** is a local-first, AI-native engineering studio and autonomous hardware compiler where **humans and frontier CLI AI agents (`claude`, `codex`, `agy`)** co-design, simulate, verify, and manufacture real physical products — plus a hardened multi-tenant **Streamable HTTP MCP (`/mcp`)** server for remote AI Organizations.

Built from first principles for the post-AI-agent era: **simple and approachable in Beginner Mode, deeply capable in Pro CAD Mode, 100% offline-ready (zero external CDNs), and backed by real open-source engineering solvers.**

---

## Verified Real Engineering Stack (v2.0)

| Subsystem | Real Engine / Implementation | Verified Live Capability |
|---|---|---|
| **3D CSG & B-Rep CAD** | `manifold3d` C++ kernel + `build123d` / OpenCascade (`OCP`) | Watertight boolean cut/union/intersect, 2D parametric constraint sketch solver, revolve, loft, chamfer, editable Feature Tree with rollback, 50-step Undo/Redo, ISO 10303-21 `.step`, `.stl`, `.3mf`, `.glb` |
| **Pro WebGL2 Viewport** | Zero-CDN native WebGL2 (`tvashter-webgl.js`) | Switchable Perspective/Orthographic camera, GGX Cook-Torrance PBR + softbox IBL, interactive X/Y/Z cross-section clipping planes, live per-vertex CalculiX FEA & 3D FVM Thermal heatmaps, exact Möller–Trumbore ray-triangle surface picking |
| **Pin-Level ECAD & KiCad** | IPC footprint library + 2-layer A* router + `kicad-cli` | Pin-level copper pads (`USB_C_16P`, `ESP32-S3`, `SCD4x`, `SOT-23`, `0603`), auto pull-downs/pull-ups/decoupling, 90 Ω USB diff-pair microstrip solver, spatial geometry DRC, KiCad 7/8/9 `.kicad_sch`/`.kicad_pcb`, live `kicad-cli` Gerber/Drill/Netlist export, bidirectional KiCad → YAML round-trip |
| **Structural FEA** | **CalculiX (`ccx`)** + **Gmsh (`gmsh`)** | Real 3D C3D20R finite element meshing & solving; **0.82% deflection error** & **0.07% midspan bending stress error** vs Euler-Bernoulli/Timoshenko analytical cantilever benchmark |
| **3D Thermal PDE** | **SciPy Sparse 3D Finite-Volume (`spsolve`)** | Steady-state 3D heat conduction with thin-wall + convective/radiative Robin BC; **0.002% First-Law energy conservation error** |
| **Multibody Dynamics** | **MuJoCo (`mujoco`)** | Real MJCF forward/inverse dynamics (`qfrc_bias`) & CoM tipping stability; **0.000% static torque error** vs $m g L$ analytical pendulum |
| **Photoreal Studio Renders** | **Blender Cycles (`blender -b`)** | Headless Cycles CPU raytraced studio shots with automatic bounding-box camera framing |
| **Autonomous AI Repair Loop** | `agents/designer.py` + `claude` / `codex` / `agy` | Free-form NL brief → CAD/ECAD → Real Solvers → auto-repairs collisions, FEA safety factor, thermal overheating, and mass budget while strictly obeying **Human Locks** with Trade-Off Cards |
| **Team Collab & Review** | WebSocket `/ws/collab` + `comments.py` | Live peer presence, 3D cursor & selection sync, optimistic revision locking (HTTP `409` on stale edits), threaded 3D pinned comments & release sign-offs |
| **Direct Manufacturing** | `printers.py` + `suppliers.py` | Direct G-code upload/start to **OctoPrint**, **Klipper Moonraker**, and **Bambu LAN**; live HTTP adapters for **LCSC / DigiKey / Mouser / InvenTree** and **JLCPCB / PCBWay / Xometry** instant quotes |
| **AI Org Security & Ops** | SQLite `auth.db` (`0o600`) + `/mcp` + `/healthz` + `/metrics` | Salted **PBKDF2-HMAC-SHA256** (200k rounds) scoped tokens (`read_only`/`builder`/`admin`), multi-tenant `allowed_projects` isolation (HTTP `403`), HMAC-SHA256 webhooks, immutable audit log, Prometheus metrics, and Studio **Org & Ops** Admin UI |

---

## Quick Start

### 1. Install Tvashter (Python 3.11+)
```bash
git clone https://github.com/Saieshwar5/tvashter.git
cd tvashter
python3 -m pip install -e ".[full,dev]"
```

### 2. Optional Native Linux Solvers (Ubuntu / Debian)
```bash
sudo apt-get update
sudo apt-get install -y calculix-ccx gmsh kicad blender poppler-utils python3-numpy
```
Verify your local environment and native solvers anytime:
```bash
tvashter doctor
```

### 3. Initialize a Product Workspace & Launch Studio
```bash
tvashter init my-sensor --template smart-enclosure
cd my-sensor
tvashter dev --port 7421
```
Open `http://127.0.0.1:7421` in your browser (or launch the native Linux desktop shell in `desktop/`).

### 4. Run Autonomous Closed-Loop Verification from CLI
```bash
tvashter build
tvashter verify
tvashter sim
tvashter ecad build
tvashter bom
```

---

## Remote AI Organization Deployment (Docker / Tailscale / Caddy)

Deploy Tvashter as an authenticated, multi-tenant **Streamable HTTP MCP** hardware engineering server for remote AI organizations:

```bash
# Issue a scoped, tenant-isolated token (stored PBKDF2-hashed in SQLite auth.db)
tvashter token create --name "Hardware-Org-Builder" --scope builder

# Start Studio + /mcp + /healthz + /metrics
docker compose -f deploy/docker-compose.yml up -d
```

- Streamable HTTP MCP: `POST /mcp` (`Authorization: Bearer tva_...`)
- Liveness / Readiness: `GET /healthz`
- Prometheus Telemetry: `GET /metrics`

---

## Linux Desktop & Packaging

- **Tauri v2 Native Desktop Shell:** `desktop/src-tauri/` (`Cargo.toml`, `tauri.conf.json`, `src/main.rs`)
- **Debian / Ubuntu `.deb`:** `bash packaging/deb/build-deb.sh`
- **Linux `AppImage`:** `bash packaging/appimage/build-appimage.sh`
- **Flatpak:** `packaging/flatpak/io.tvashter.Studio.yml`
- **Arch Linux AUR:** `packaging/arch/PKGBUILD`

---

## Documentation
- [User Guide (Beginner & Pro Workflows)](docs/USER_GUIDE.md)
- [HTTP API, WebSocket & MCP Reference](docs/API_AND_MCP_REFERENCE.md)

## License
Apache-2.0
