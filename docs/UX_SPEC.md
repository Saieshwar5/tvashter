# 02 — Tvashter: Complete Product & UX Design Specification

This specification synthesizes every UX, visual, and workflow decision from our 62-question product discovery session into one clean, radically simple, AI-first product design.

---

## 1. Visual Identity & Studio Themes

Tvashter ships with two signature dark studio aesthetics (selectable in `Settings → Appearance`):
1. **Obsidian Forge (Default):** Warm dark charcoal surfaces, crisp thin borders, glowing ember-amber accents (honoring Tvashtar's forge—sleek like Linear & Teenage Engineering).
2. **Neutral Matte Studio:** Pure color-neutral graphite surfaces with zero UI color distraction so your 3D product's own true colors, plastics, metals, and finishes read with 100% accuracy (like Blender).

### 3D Stage Default Look
- **Clean Product-Studio Rendering by default:** Soft ground shadow, studio key/rim lighting, and realistic PBR materials (matte plastic, brushed metal, clear acrylic, soft rubber, wood, green FR4 PCB).
- **1-click Technical Overlays:** Quick **`[Wireframe]`** and **`[X-Ray]`** toggles whenever inspecting internal wall thickness or nested parts.
- **Units:** Always **metric (`mm`, `g`, `°C`) internally** for zero unit bugs, with a clean UI toggle to display/enter inches whenever desired.

---

## 2. Screen Flow & The Clean 3-Panel Studio

### Screen 1: Visual Studio Home Gallery
Opening Tvashter displays a calm project gallery:
- 3D thumbnail cards of all existing product projects with their latest Hardware CI pass/fail badge.
- A prominent **`+ New Project`** button and a clean browsable **Templates** shelf.

### Screen 2: The 3-Panel Product Studio (Cursor / T3 Code for Hardware)
Clicking **`+ New Project`** opens a **completely calm, empty right-hand workspace**—zero bloated 4-step wizards or 200-button toolbars:

```text
+--------------------+-------------------------+------------------------------------+
|  LEFT SIDEBAR      |  MIDDLE: CLEAN CHAT     |  RIGHT: LIVE 3D PRODUCT WORKSPACE  |
|  (Collapsible)     |  (Swappable Left/Right) |  [3D] [Circuit] [Parts] [Checks]   |
|                    |                         |                                    |
|  [+ New Project]   |  Agent: [Claude|Codex|  |  [Parts ▾]              [ViewCube] |
|                    |          Antigravity]   |                                    |
|  Projects:         |  Effort:[Fast|Bal|Deep] |       Live Rotatable 3D Model      |
|  ● Smart Lamp      |                         |       + Numbered cm/mm Grid        |
|    Air Monitor     |  1 continuous clean     |       + Optional Scale Ref Prop    |
|    Mini Drone      |  chat per project       |                                    |
|                    |  - Step checklists      |  [Context Sliders ONLY on click]   |
|  Settings ⚙        |  - Snapshot Restore /   |                                    |
|  - Providers       |    Compare 3D cards     |  Floating Minimal 6-Tool Bar:      |
|  - Design Rules    |                         |  [Select][Pencil][Pin][Zone]       |
|  - Access Tokens   |  [Chips: #1 #2 Sketch]  |  [Move][Measure/Peek/Explode][Lock]|
|                    |  [Mic] [Type...] [Send] |  [+ Add Part]  [Open in...] [Export]|
+--------------------+-------------------------+------------------------------------+
```

### Key Simplicity Decisions
- **Collapsible Left Projects Sidebar:** Collapse with 1 click for maximum 3D design room.
- **Swappable Chat Position:** Put Chat either to the Left (`Projects | Chat | 3D`) or Right (`Projects | 3D | Chat`) of the 3D canvas.
- **1 Clean Continuous Chat per Project:** No cluttered sub-thread tree; switch freely between **Claude**, **Codex**, and **Antigravity** inside the exact same chat (Tvashter silently passes an **Automatic Handoff Brief** so the new CLI picks up seamlessly).
- **Contextual Right-Workspace Pills:** **`[3D]` `[Circuit]` `[Parts & Cost]` `[Checks]`** — showing ONLY the tabs relevant to the active project (a pure 3D print doesn't clutter the bar with an empty Circuit tab).
- **Context-Only Dimension Sliders:** Clicking a part opens a compact floating card with just 2–4 relevant sliders (`Width`, `Height`, `Wall`, `Corner Roundness`) and a visual **Material Swatch picker**; stays completely hidden when nothing is selected.

---

## 3. The 6 Visual Human Guidance Tools (Directing AI in 2 Seconds)

Every tool in the minimal bottom toolbar exists for one purpose: **letting a human visually guide an AI engineer without typing walls of math.**

1. **Smart Select (`Part` / `Face` / `Edge`)** — Single-click selects a whole part; double-click or hover-click selects a specific flat surface or sharp edge (*"round just this top edge"*).
2. **Freehand Pencil / Rough Diagram Tool** — Draw curves, arrows, cutout shapes, or ergonomic outlines directly on top of the 3D view. Tvashter attaches the annotated image + exact 3D camera matrix straight into chat.
3. **Numbered Multi-Angle Pins (`#1`, `#2`, `#3`)** — Rotate to multiple sides, drop numbered pins and Pencil sketches across different camera angles—each attaches as a clean thumbnail chip in your chat bar so you write one crisp message referencing `#1`, `#2`, `#3` and hit Send once.
4. **Area / Zone Highlighter** — Highlight a patch on a surface (*"add vent slots inside this area"* or *"keep this patch flat for a logo"*).
5. **Rough Move Handle ("Move Ghost")** — Drag a button, port, or component visually to a new spot; Tvashter shows a glowing **Move Ghost** at the destination and sends exact coordinates to chat so the AI safely patches old holes, cuts new cutouts, and shifts internal PCB parts together.
6. **Ruler, Peek Inside (Cutaway) & Explode View** — Measure exact mm gaps, drag a Cutaway cross-section plane, or slide an **Explode / Assemble** slider so every part floats apart smoothly along its assembly axis.

### Additional Clean Human Controls (Zero Clutter)
- **3D ViewCube** (top-right corner) for crisp 1-click Front / Top / Left / Iso snapping.
- **Collapsible Floating `Parts` List** (top-left corner) with Hide/Show eye & Lock icons.
- **Real-World Scale Reference** — Numbered cm/mm cutting-mat grid underneath + 1-click **`Scale Ref`** toggle (ghosted **Human Hand**, **Smartphone**, **Coffee Mug**, or **Person**) so you feel true physical size before ordering prototypes online.
- **Shared Verified `+ Add Part` Library & Drag-Drop Import** — Drop standard screws, batteries, screens, switches, or drag-and-drop any external `.STEP`, `.STL`, or `.GLB` file directly onto the canvas as a locked reference model.
- **Surface Emboss / Deboss** — Drop text, button icons, or `.SVG` logos onto any selected surface with depth control.
- **Push-to-Talk Voice Mic** right in the chat bar (local Whisper STT or browser speech API) so you can point with your mouse and speak naturally.
- **1-Click `Open in...` Escape Hatch** — Jump out to **FreeCAD**, **Blender**, or **KiCad** anytime and save right back into Tvashter.

---

## 4. Safety, Feedback, Snapshots & Review UX

- **Live Progress Checklist:** While an agent works, chat displays a calm step-by-step status checklist (`Editing enclosure → Building 3D → Checking collisions → Inspecting cutaway PNG`) with an expandable `Details` toggle for logs/code.
- **Visual Problem Alerts:** Colliding or weak areas glow **red directly on the 3D model**, paired with a single calm top status pill (`1 Issue — Click to Inspect`) opening a plain-English card with a **"Fix with AI"** button.
- **Hard Human Locks + Smart Trade-Off Cards:** Locking a part or dimension hard-blocks silent agent edits. If a request is physically impossible without changing a locked dimension, the agent explains the exact trade-off in chat with 1-click choices (`Temporarily Unlock Height +5 mm` vs. `Use Slimmer Battery`).
- **Automatic Visual Snapshots in Chat:** Every agent edit saves a Git snapshot card right inside the chat message with 1-click **`Restore This Version`** and **`Compare in 3D`** (**Side-by-Side Synced 3D**: Old on Left, New on Right, rotating together in lockstep).
- **1-Click `Second Opinion` Review:** Ask a *different* AI CLI to critically inspect your renders, clearances, and manufacturability before spending money at an online fab.

---

## 5. T3-Code-Style `Settings → Providers` & Personal Rules

- **`Settings → Providers`** displays clean status cards for **Claude Code (`claude`)**, **OpenAI Codex (`codex`)**, and **Antigravity (`agy`)**:
  - Live auto-detection (`Installed & Signed In`, `Not Installed`, `Needs Login`).
  - **1-Click Install CLI** (safe official Linux install with live progress).
  - **1-Click Sign In** (triggers each CLI's official OAuth/login flow cleanly through the UI).
  - Optional custom API key / base URL / binary path override for power users.
- **Effort Selector in Chat:** Clean **`[Fast | Balanced | Deep]`** pill mapped to each CLI's native model/effort settings.
- **Default Permission Mode:** **Safe Auto-Work inside the active product folder** (free edits/builds/tests inside the project; always asks before deleting files, installing tools, or touching anything outside).
- **`Settings → My Design Rules`:** Plain-English Global + Per-Project design standards (e.g., *"Prefer USB-C"*, *"Rounded 3 mm corners"*, *"M3 brass inserts"*) auto-synced to all 3 CLIs.

---

## 6. Electronics & Circuit Experience (Beginner-Friendly + Pro-Capable)

- **Plain-English First:** Starts with a simple visual **Block Map** (`[Battery] → [USB-C Charger] → [ESP32] → [Sensor + Screen]`) you approve before generating complex schematics.
- **Two Modes With Clean Upgrade Path:**
  - **Fast Prototype Mode:** Arrange cheap off-the-shelf hobby modules inside the 3D shell with an automated wiring guide.
  - **Custom PCB Mode:** Compile compact factory-ready **KiCad** boards exported as real 3D `pcb.step` directly into your mechanical collision tests, with 1-click **"Open in KiCad"** for deep pro routing.
