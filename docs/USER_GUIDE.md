# Tvashter v2.0 User Guide — Beginner & Pro Workflows

Tvashter adapts to both first-time hardware makers and professional mechanical/electrical engineers. Switch anytime using the **Mode: Beginner / Mode: Pro** button in the top bar (or via the **? Tour** onboarding modal).

---

## 1. Beginner Mode — Plain English to Real Product

1. **Create a Workspace**: Click **+ New** in the Projects rail (or run `tvashter init my-gadget`).
2. **Describe Your Product in Chat (or Click 🎙 Voice)**:
   - Example: *"Build a wall-mounted outdoor PETG plant soil moisture sensor with an 18650 battery, cooling vents, M3 heat-set screw boss, rotary knob, and embossed 'FLORA'."*
   - Tvashter automatically compiles watertight 3D parts, verifies internal clearances, lays out a synchronized KiCad PCB, and runs physics checks.
3. **Visual Guidance Tools (Bottom Dock)**:
   - **Select**: Click any 3D part to adjust key sliders, material swatches, or emboss text.
   - **Pin / Pencil / Area / Move**: Drop numbered pins or draw directly over the 3D viewport — every visual annotation attaches cleanly to your next chat message so your AI agent sees exact geometry and camera angle.
   - **Ruler**: Click any two 3D surfaces to measure exact millimeter surface-to-surface clearance.
4. **Lock What Matters**: Click the lock icon beside any dimension (e.g. `case_height_mm = 20 mm`). AI agents cannot override Human Locks; instead they pause and present a **Trade-Off Card** so you choose the compromise.
5. **Print or Order**: Open **Parts & Cost** to get an instant JLCPCB/Xometry quote or send G-code straight to your OctoPrint / Klipper Moonraker 3D printer.

---

## 2. Pro CAD & Engineering Mode

Switch to **Mode: Pro** to unlock full deterministic engineering controls:

- **WebGL2 PBR & Cross-Section Inspection**:
  - Toggle **Persp / Ortho** for zero-distortion orthographic CAD views.
  - Select **Slice X / Y / Z** and drag the section slider to inspect wall thicknesses, battery pockets, and PCB standoffs in real time.
  - Cycle **3D Field: Off → FEA Stress → Thermal °C** to view real interpolated CalculiX Von Mises MPa and SciPy 3D FVM temperature gradients directly on the 3D mesh with a calibrated colorbar HUD.
- **Parametric Feature Tree, Sketches & 50-Step Undo/Redo**:
  - Open **Parts ▾** to suppress/enable or roll back individual CSG features (`sketch_extrude`, `revolve`, `loft`, `chamfer_box`, `boolean_cut`) and press `Ctrl+Z` / `Ctrl+Y` for instant atomic Undo/Redo.
- **Pin-Level ECAD & Bidirectional KiCad Round-Trip**:
  - Open the **Circuit** tab and click **Build KiCad + JLCPCB** to generate IPC-footprint `.kicad_sch`, `.kicad_pcb`, pin-to-pin autorouted copper traces, 90 Ω USB differential pair geometry, spatial DRC checks, and native `kicad-cli` Gerbers/Drill files.
  - Edit placements manually in KiCad and invoke `POST /api/ecad/roundtrip` (or MCP `tvashter_ecad_roundtrip`) to sync manual moves back into `elec/block_diagram.yaml` and `specs/interfaces.yaml`.
- **Physics Benchmarks & Autonomous Repair**:
  - Open **Checks** to run real CalculiX FEA, SciPy 3D FVM Thermal, MuJoCo dynamics, Blender Cycles studio renders, and verify against classical analytical benchmarks (`GET /api/sim/benchmarks`).
  - Use `POST /api/agents/design-loop` (or MCP `tvashter_autonomous_design`) to run multi-iteration closed-loop repair across collision, FEA stress, thermal overheating, and mass budgets.
- **Real-Time Collaboration & 3D Review Sign-Offs**:
  - Click **💬 Review** in the 3D HUD to post threaded comments pinned to parts, reply, and click **✓ Approve** for release sign-off.
  - Collaborators sharing the same Studio daemon see live presence counts and optimistic revision numbers (`r1`, `r2`, ...), preventing accidental overwrites.
- **Org & Ops Admin Dashboard**:
  - Open **Org & Ops** to issue tenant-isolated PBKDF2-hashed API tokens (`read_only`, `builder`, `admin`), approve paused AI Organization milestone gates in 1 click, register HMAC-SHA256 webhooks, and inspect the immutable security audit log + `/healthz` + `/metrics`.
