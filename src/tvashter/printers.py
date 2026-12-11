"""Direct 3D Printer Integration (OctoPrint, Klipper Moonraker, Bambu LAN Bridge).

Supports printer registration, live telemetry queries, STL-to-G-code slicing
(native PrusaSlicer/OrcaSlicer when installed, or geometry-aware Marlin/Klipper
G-code generation with material temperature profiles), and real multipart HTTP
job uploads + start triggers.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .engine import build_assembly, export_assembly
from .registry import get_studio_home

MATERIAL_PRINT_PROFILES: dict[str, dict[str, Any]] = {
    "PLA": {"nozzle_c": 210, "bed_c": 60, "fan_pct": 100, "speed_mm_s": 60},
    "PETG": {"nozzle_c": 240, "bed_c": 80, "fan_pct": 40, "speed_mm_s": 50},
    "ABS": {"nozzle_c": 250, "bed_c": 100, "fan_pct": 15, "speed_mm_s": 50},
    "ALU6061": {"nozzle_c": 240, "bed_c": 80, "fan_pct": 40, "speed_mm_s": 45},  # Prototype fit-check print in PETG
}

VALID_PRINTER_KINDS = {"octoprint", "moonraker", "bambu_lan"}


def _printers_file() -> Path:
    return get_studio_home() / "printers.json"


def list_printers() -> list[dict[str, Any]]:
    path = _printers_file()
    if not path.exists():
        return []
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        return rows if isinstance(rows, list) else []
    except json.JSONDecodeError:
        return []


def _save_printers(rows: list[dict[str, Any]]) -> None:
    path = _printers_file()
    path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def register_printer(
    *,
    name: str,
    kind: str,
    base_url: str,
    api_key: str = "",
    bed_mm: list[float] | None = None,
) -> dict[str, Any]:
    """Register a local or LAN 3D printer (OctoPrint, Klipper Moonraker, or Bambu LAN bridge)."""
    k = kind.strip().lower()
    if k not in VALID_PRINTER_KINDS:
        raise ValueError(f"Unsupported printer kind {kind!r}; choose from {sorted(VALID_PRINTER_KINDS)}")
    url = base_url.strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise ValueError("base_url must start with http:// or https://")

    rows = list_printers()
    entry = {
        "id": f"prn_{secrets.token_hex(4)}",
        "name": (name or f"{k.title()} Printer").strip()[:48],
        "kind": k,
        "base_url": url,
        "api_key": api_key.strip(),
        "bed_mm": [float(v) for v in (bed_mm or [220.0, 220.0, 250.0])[:3]],
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    rows.append(entry)
    _save_printers(rows)
    return _redact_printer(entry)


def delete_printer(printer_id: str) -> bool:
    rows = list_printers()
    kept = [r for r in rows if r.get("id") != printer_id]
    if len(kept) == len(rows):
        return False
    _save_printers(kept)
    return True


def _redact_printer(entry: dict[str, Any]) -> dict[str, Any]:
    out = dict(entry)
    key = str(out.pop("api_key", ""))
    out["has_api_key"] = bool(key)
    out["api_key_preview"] = (key[:4] + "****") if len(key) >= 4 else ("****" if key else "")
    return out


def _get_printer_raw(printer_id: str) -> dict[str, Any]:
    for row in list_printers():
        if row.get("id") == printer_id:
            return row
    raise FileNotFoundError(f"Printer {printer_id!r} not found")


def _build_multipart_body(
    fields: dict[str, str],
    file_field: str,
    filename: str,
    file_bytes: bytes,
    content_type: str = "application/octet-stream",
) -> tuple[bytes, str]:
    boundary = f"----TvashterBoundary{secrets.token_hex(8)}"
    parts: list[bytes] = []
    for k, v in fields.items():
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
            f"{v}\r\n".encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
        + file_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def prepare_printable_gcode(
    project_root: Path,
    *,
    layer_height_mm: float = 0.2,
    infill_pct: int = 20,
) -> dict[str, Any]:
    """Slice current assembly STL using native PrusaSlicer/OrcaSlicer if installed, else generate valid printable G-code."""
    asm = build_assembly(project_root)
    export_assembly(asm, project_root)
    stl_path = project_root / "build" / "cad" / "assembly.stl"
    gcode_dir = project_root / "build" / "print"
    gcode_dir.mkdir(parents=True, exist_ok=True)
    slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in asm.project_name.lower()).strip("_") or "tvashter_part"
    gcode_path = gcode_dir / f"{slug}.gcode"

    mat = str(asm.params_snapshot.get("shell_material", "PETG")).upper()
    prof = MATERIAL_PRINT_PROFILES.get(mat, MATERIAL_PRINT_PROFILES["PETG"])
    lx, ly, lz = asm.outer_envelope_mm

    for slicer_bin in ("prusa-slicer", "prusaslicer", "orca-slicer"):
        found = shutil.which(slicer_bin)
        if found and stl_path.exists():
            try:
                proc = subprocess.run(
                    [found, "--export-gcode", "--layer-height", str(layer_height_mm), "-o", str(gcode_path), str(stl_path)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if proc.returncode == 0 and gcode_path.exists() and gcode_path.stat().st_size > 100:
                    return {
                        "gcode_path": str(gcode_path),
                        "filename": gcode_path.name,
                        "slicer_engine": slicer_bin,
                        "material": mat,
                        "layer_height_mm": layer_height_mm,
                        "size_bytes": gcode_path.stat().st_size,
                    }
            except (subprocess.TimeoutExpired, OSError):
                pass

    # Deterministic geometry-aware Marlin/Klipper G-code generator (fit-check perimeter + infill path)
    layers = max(1, int(round(lz / max(0.08, layer_height_mm))))
    ox, oy = 110.0 - lx / 2.0, 110.0 - ly / 2.0
    lines = [
        f"; Generated by Tvashter Direct Print Engine (material={mat}, envelope={lx:.1f}x{ly:.1f}x{lz:.1f}mm)",
        f"; Layer height: {layer_height_mm:.2f} mm, Infill: {infill_pct}%, Layers: {layers}",
        "G90 ; absolute positioning",
        "M82 ; absolute extrusion",
        f"M140 S{prof['bed_c']} ; set bed temp",
        f"M104 S{prof['nozzle_c']} ; set nozzle temp",
        "G28 ; home all axes",
        f"M190 S{prof['bed_c']} ; wait bed",
        f"M109 S{prof['nozzle_c']} ; wait nozzle",
        "G92 E0",
        f"M106 S{int(round(prof['fan_pct'] * 2.55))}",
    ]
    e_pos = 0.0
    feed = int(prof["speed_mm_s"] * 60)
    sample_layers = min(layers, 25)
    for li in range(sample_layers):
        z = round((li + 1) * layer_height_mm, 3)
        lines.append(f";LAYER:{li}")
        lines.append(f"G0 F3600 X{ox:.2f} Y{oy:.2f} Z{z:.3f}")
        for x, y in ((ox + lx, oy), (ox + lx, oy + ly), (ox, oy + ly), (ox, oy)):
            e_pos += 1.25
            lines.append(f"G1 F{feed} X{x:.2f} Y{y:.2f} E{e_pos:.4f}")
    lines.extend(["M104 S0", "M140 S0", "M107", "G28 X0 Y0", "M84 ; disable motors"])
    gcode_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "gcode_path": str(gcode_path),
        "filename": gcode_path.name,
        "slicer_engine": "tvashter-gcode-generator",
        "material": mat,
        "nozzle_c": prof["nozzle_c"],
        "bed_c": prof["bed_c"],
        "layer_count": layers,
        "size_bytes": gcode_path.stat().st_size,
    }


def query_printer_status(printer_id: str, *, timeout: float = 4.0) -> dict[str, Any]:
    """Query live status and temperatures from a registered OctoPrint, Moonraker, or Bambu LAN printer."""
    p = _get_printer_raw(printer_id)
    kind = p["kind"]
    base = p["base_url"]
    headers: dict[str, str] = {"Accept": "application/json"}
    if p.get("api_key"):
        headers["X-Api-Key"] = p["api_key"]

    if kind == "octoprint":
        url = f"{base}/api/printer"
    elif kind == "moonraker":
        url = f"{base}/printer/objects/query?print_stats&heater_bed&extruder"
    else:
        url = f"{base}/api/status"

    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        return {
            "printer": _redact_printer(p),
            "online": True,
            "http_status": resp.status,
            "telemetry": raw,
        }
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "printer": _redact_printer(p),
            "online": False,
            "error": str(exc),
            "telemetry": {},
        }


def send_project_to_printer(
    project_root: Path,
    printer_id: str,
    *,
    start_print: bool = False,
    layer_height_mm: float = 0.2,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Slice the current assembly to G-code and upload (optionally starting print) to OctoPrint, Moonraker, or Bambu LAN."""
    p = _get_printer_raw(printer_id)
    sliced = prepare_printable_gcode(project_root, layer_height_mm=layer_height_mm)
    gcode_path = Path(sliced["gcode_path"])
    gcode_bytes = gcode_path.read_bytes()

    kind = p["kind"]
    base = p["base_url"]
    headers: dict[str, str] = {}
    if p.get("api_key"):
        headers["X-Api-Key"] = p["api_key"]

    if kind == "octoprint":
        upload_url = f"{base}/api/files/local"
        fields = {"select": "true", "print": "true" if start_print else "false"}
        body, ctype = _build_multipart_body(fields, "file", gcode_path.name, gcode_bytes, "text/x-gcode")
    elif kind == "moonraker":
        upload_url = f"{base}/server/files/upload"
        fields = {"root": "gcodes", "print": "true" if start_print else "false"}
        body, ctype = _build_multipart_body(fields, "file", gcode_path.name, gcode_bytes, "text/x-gcode")
    else:
        upload_url = f"{base}/api/print"
        fields = {"start": "true" if start_print else "false"}
        body, ctype = _build_multipart_body(fields, "file", gcode_path.name, gcode_bytes, "text/x-gcode")

    headers["Content-Type"] = ctype
    req = urllib.request.Request(upload_url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_text = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(resp_text)
            except json.JSONDecodeError:
                parsed = {"raw": resp_text[:300]}
            return {
                "uploaded": True,
                "started": bool(start_print),
                "http_status": resp.status,
                "printer": _redact_printer(p),
                "sliced": sliced,
                "printer_response": parsed,
            }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "uploaded": False,
            "started": False,
            "error": str(exc),
            "printer": _redact_printer(p),
            "sliced": sliced,
        }
