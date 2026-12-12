# Tvashter v2.0 — REST, WebSocket & MCP API Reference

Base URL (local Studio daemon): `http://127.0.0.1:7421`

---

## 1. Observability & Health

| Method & Path | Description |
|---|---|
| `GET /healthz` | JSON liveness & readiness status (`version`, `uptime_seconds`, `active_project`, `ws_event_clients`, `collab_peers`, `native_solvers`). |
| `GET /metrics` | Prometheus exposition format (`text/plain; version=0.0.4`) exposing request counts, errors, `/mcp` volume, collab peers, open review comments, and uptime. |

---

## 2. Core Workspace, CAD, Feature Tree & Undo/Redo

| Method & Path | Description |
|---|---|
| `GET /api/status` | Full workspace snapshot (assembly metadata, verification checks, parameters, pins, comments, feature tree, history, collab presence, printers). |
| `POST /api/params` | Update `specs/params.yaml` (enforcing Human Locks when `actor="agent"`), rebuild & re-verify. |
| `POST /api/locks` | Lock or unlock a human-owned parameter. |
| `POST /api/history/undo` / `/redo` | Atomic 50-deep Undo / Redo across CAD, ECAD, and specs. |
| `GET/POST /api/features`, `PATCH/DELETE /api/features/{id}`, `POST /api/features/rollback` | Manage parametric CSG feature tree (`sketch_extrude`, `revolve`, `loft`, `chamfer_box`, `boolean_cut`). |
| `GET/POST /api/sketches`, `POST /api/sketches/solve` | 2D parametric sketch geometric constraint solver. |
| `GET /api/export/{glb,stl,3mf,step}` | Download compiled 3D artifacts. |

---

## 3. Physics Solvers, ECAD & Autonomous AI Loop

| Method & Path | Description |
|---|---|
| `POST /api/sim/industrial` | Run real CalculiX FEA + Gmsh, SciPy 3D FVM Thermal, and MuJoCo dynamics. |
| `GET /api/sim/benchmarks` | Execute analytical physics benchmarks (CalculiX cantilever, 3D FVM energy balance, MuJoCo pendulum). |
| `GET /api/sim/fields` | Fetch solved nodal `fea_field.json` and `thermal_field.json` for 3D WebGL2 GPU visualization. |
| `GET /api/ecad/drc` | Run pin-level 2-layer A* autorouting and spatial geometry DRC. |
| `GET /api/ecad/impedance` | Calculate single-ended microstrip & 90 Ω USB differential pair geometry. |
| `POST /api/ecad/roundtrip` | Import manual `.kicad_pcb` component/outline edits back into YAML specs. |
| `POST /api/agents/plan` | Plan structured CAD/ECAD/simulation spec from free-form NL brief. |
| `POST /api/agents/design-loop` | Execute full closed-loop autonomous Design → Simulate → Diagnose → Repair → Re-Verify cycle. |

---

## 4. Collaboration, 3D Comments, Voice, Suppliers & 3D Printers

| Method & Path | Description |
|---|---|
| `WS /ws/events` | Real-time workspace change broadcast stream. |
| `WS /ws/collab?user=<name>` | Multi-user presence, 3D cursor sync, selection sync, and optimistic revision locking. |
| `GET /api/collab/presence`, `POST /api/collab/check-rev` | Inspect active peers and validate optimistic revision (`409` on conflict). |
| `GET/POST /api/comments`, `POST /api/comments/{id}/reply`, `POST /api/comments/{id}/status`, `GET /api/comments/summary` | Threaded 3D pinned review comments and release sign-off workflow. |
| `POST /api/voice/transcribe` | Multipart audio upload (WAV/WebM) for local Whisper STT transcription. |
| `POST /api/suppliers/fab-quote` | Package real Gerbers/BOM/STEP and obtain JLCPCB / PCBWay / Xometry instant quote. |
| `GET/POST /api/printers`, `DELETE /api/printers/{id}`, `GET /api/printers/{id}/status`, `POST /api/printers/{id}/print` | Register and send sliced G-code directly to OctoPrint, Klipper Moonraker, or Bambu LAN. |

---

## 5. Multi-Tenant Streamable HTTP MCP (`/mcp`) & Org Governance

Authenticate with `Authorization: Bearer tva_<scope>_...` (hashed via PBKDF2-HMAC-SHA256 in SQLite `auth.db`). Pass optional `project_id` in tool arguments or `X-Tvashter-Project` header for concurrent isolated workspaces.

### Token Scopes & Enforcement
- **`read_only`**: `tvashter_status`, `tvashter_verify`, `tvashter_measure`, `tvashter_get_pins`, `tvashter_library_search`, `tvashter_dfm_check`, `tvashter_ecad_verify`, `tvashter_ecad_cosim`, `tvashter_ecad_drc`, `tvashter_datasheet_search`, `tvashter_power_budget`, `tvashter_simulate`, `tvashter_simulate_industrial`, `tvashter_run_benchmarks`, `tvashter_bom`, `tvashter_supplier_quote`, `tvashter_fab_quote`, `tvashter_comments_list`, `tvashter_deliver`, `tvashter_org_job_status`.
- **`builder`**: All `read_only` tools plus `tvashter_build`, `tvashter_render`, `tvashter_render_studio`, `tvashter_update_params`, `tvashter_resolve_pin`, `tvashter_emboss`, `tvashter_brep_feature`, `tvashter_sketch_solve`, `tvashter_feature_tree`, `tvashter_undo`, `tvashter_redo`, `tvashter_export_step`, `tvashter_export_3mf`, `tvashter_slice`, `tvashter_ecad_autoroute`, `tvashter_ecad_build`, `tvashter_ecad_roundtrip`, `tvashter_autonomous_design`, `tvashter_comment_add`, `tvashter_printer_send`, `tvashter_generate_firmware`, `tvashter_calibrate`, `tvashter_org_create_project`, `tvashter_org_job_start`.
- **`admin`**: All `builder` tools plus `tvashter_org_job_approve` and `tvashter_admin_set_lock`.
- **Tenant Isolation**: Tokens configured with `allowed_projects` receive HTTP `403` and emit an immutable `mcp_tenant_denied` audit log event on any cross-tenant workspace attempt.
