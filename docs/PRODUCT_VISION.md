# 01 — Tvashter: First-Principles Product Manifesto & Vision

**Project:** Tvashter (`https://github.com/Saieshwar5/tvashter`)  
**Inspiration:** Named after **Tvashtar**, the ancient Vedic divine smith and shaper of physical forms (*"to carve, fashion, and engineer"*).  
**One-Line Identity:** *The AI-first Linux studio where humans and AI agents design, verify, and engineer real physical products together — built from first principles for both beginners and professionals.*

---

## 1. The First-Principles Paradigm Shift

### How Software Changed After AI
Before AI coding agents, software engineering happened inside tools built strictly for manual human typing and menu navigation (**VS Code, Vim, IntelliJ**).  
After AI agents became strong at reasoning, planning, writing, and debugging engineering code, a new generation of **AI-first coding studios** emerged (**Cursor, Claude Code, Codex, Antigravity, T3 Code**). They succeeded because they were simple, calm, and redesigned from the ground up around **humans + AI agents working together**—equally loved by newcomers building their first app and veteran engineers shipping production systems.

### Why Physical Product Design Is Still Stuck in the Pre-AI Era
Today's physical engineering tools (**SolidWorks, Fusion, FreeCAD, KiCad, Altium, Ansys, Blender**) were designed decades ago for **pre-AI human mouse-clicking**:
- Designs are trapped inside opaque binary blobs and 500-button toolbars.
- Mechanical cases, circuit boards, physics solvers, 3D print slicers, and parts lists live in completely disconnected worlds.
- Simply bolting a chatbot onto legacy CAD fails because an AI guessing 3D coordinates blindly—without eyes, without exact measurements, and without physical verification—produces broken, unmanufacturable geometry.

### What Tvashter Does Differently
**Tvashter is the AI-first studio for physical products.**  
It does not throw away decades of proven open-source math engines (OpenCascade, FreeCAD, KiCad, OrcaSlicer, CalculiX, Blender). Instead, it reimagines the **human interface, the shared data representation, and the closed-loop verification harness** around how humans and AI agents actually excel together:

| What Humans Do Best | What AI Agents Do Best |
|---|---|
| Creative vision, aesthetics, taste & proportions | Millimeter math, parametric constraints & fastener alignment |
| Spatial pointing, rough curves, feeling ergonomics | Reading 80-page chip datasheets & wiring exact circuits |
| Deciding physical trade-offs (size vs. battery vs. cost) | Running 100 collision, clearance, strength & thermal checks |
| Real-world prototyping & judging look/feel in hand | Repeating tedious patterns (vent grids, screw bosses, BOMs) |

---

## 2. Six First Principles of Tvashter

### Principle 1: Plain-Text Parametric Truth Underneath, Calm Visual Studio on Top
Every physical product lives in a normal local **Git repository** made of clean, readable files (`params.yaml`, `requirements.yaml`, `interfaces.yaml`, parametric 3D Python recipes, text-based KiCad/circuit files).  
- **For creative thinkers & beginners:** The messy code stays completely out of the way—you work visually in a calm 3-panel studio.
- **For professional engineers & AI agents:** The underlying representation is 100% deterministic, exact B-rep engineering geometry (`.STEP`), version-controlled in Git, diffable, testable, and inspectable down to `0.01 mm`.

### Principle 2: Closed-Loop Physical Verification ("Eyes + Rulers")
An AI agent should never guess whether a physical object actually works. Every change in Tvashter passes through two deterministic feedback loops:
1. **The Rulers (Hardware CI):** Real Linux geometry, slicer, electrical, and physics engines automatically measure collisions (`mm³` overlap), internal clearances, wall strength, envelope size, mass, print overhangs, and circuit rules (ERC/DRC).
2. **The Eyes (Visual Self-Inspection):** Every geometry build renders crisp multi-angle and cutaway PNGs (`iso`, `cutaway`, `front`, `top`, plus any custom zoom the agent requests) so vision-capable AI agents literally *look* at what they built to catch awkward proportions, floating parts, or blocked openings.

### Principle 3: Built for BOTH Beginners AND Professionals (Progressive Depth)
Tvashter refuses the false choice between "toy beginner app" and "intimidating pro CAD":
- **Default surface:** Clean 3-panel creative workspace, plain-English explanations, smart visual presets, and real-world scale cues.
- **One click deeper:** Exact millimeter tolerances, full parametric code, `Details` logs, real `.STEP` / KiCad / CalculiX / Blender engines, and 1-click **"Open in FreeCAD / Blender / KiCad"** escape hatches for deep manual pro work.

### Principle 4: Visual Spatial Direction Beats Wall-of-Text Prompting
Humans should never have to describe 3D shapes in 500-word essays. Tvashter equips the right-hand 3D canvas with **6 natural visual guidance gestures** (Smart Select Part/Face/Edge, Freehand Pencil Diagrams over 3D, Multi-Angle Numbered Pins, Area Highlighting, Move Ghost Handles, and Ruler/Cutaway/Explode) plus Voice Push-to-Talk—letting any user direct an AI engineer in seconds.

### Principle 5: Bring Your Own Frontier AI CLI ("T3 Code for Physical Products")
Tvashter never locks users into weak local laptop LLMs or resells tokens. Inspired by **T3 Code**, Tvashter is a minimalist control plane over the world's strongest frontier CLI agents:
- **Claude Code CLI (`claude`)**
- **OpenAI Codex CLI (`codex`)**
- **Antigravity CLI (`agy`)**
Users configure, install (1-click), and sign in to these CLIs directly through Tvashter's UI (`Settings → Providers`), switch CLIs seamlessly inside a single clean project chat (with automatic context handoffs), and even ask a second CLI for an independent **"Second Opinion"** engineering audit before spending money on manufacturing.

### Principle 6: Engine-First — Desktop Studio Today, AI Organization Foundry Tomorrow
Tvashter is architected **Engine-First** so the desktop UI is simply one client of the core Tvashter engine (`tvashterd`):
- **Stage 1 (Personal & Open-Source Studio):** A fast local Linux studio where 1 human + AI CLI agents build real physical products across all 5 domains (Smart IoT/Electronics, 3D-Printed Mechanical, Robotics/Machines, Consumer Industrial Design, and Precision CNC Metal).
- **Stage 2–3 (Autonomous AI Organization Service):** Expose the exact same Tvashter engine over **Streamable HTTP MCP** with scoped access tokens (`Read-Only`, `Builder`, `Admin`), 3 switchable autonomy levels (`Co-Pilot`, `Milestone Gates`, `Full Auto`), and composable delivery manifests. In a future AI-native organization:
  - A **Market Research / PM Agent** sends a product brief to Tvashter over HTTPS MCP.
  - **Tvashter** designs, simulates, verifies, and renders the physical product (pausing at human approval gates when configured).
  - A **Supply Chain Agent** pulls only the verified `.STEP`, Gerbers, and costed BOM.
  - A **Marketing Agent** pulls only the photoreal Blender renders, exploded views, and product specs.

---

## 3. Target Physical Product Domains (Modular Core)

Tvashter's universal engine supports **all 5 physical product domains** through modular project templates and domain workers:
1. **Smart Electronic / IoT Products** (enclosures + custom PCBs or hobby modules + batteries + buttons + firmware)
2. **3D-Printed Mechanical Parts, Cases, Mounts & Tools** (fast online or desk printing with snap-fits & brass inserts)
3. **Robotics, Drones & Moving Motorized Machines** (joints, gears, motors, center-of-gravity & motion checks)
4. **Consumer & Industrial Design Products** (ergonomics, organic curves, materials/finishes, photoreal studio visuals)
5. **Precision CNC Metal & Industrial Machined Parts** (tight tolerances, tool-radius checks, `.STEP` & 2D drawings)
