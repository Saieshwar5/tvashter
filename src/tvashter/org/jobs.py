"""SQLite-Backed Async Job & 3-Mode Autonomy Gate Engine (`co_pilot`, `milestone_gates`, `full_auto`)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..agents.cofounder import _attempt_autofix
from ..bom import generate_bom
from ..ecad import build_kicad_and_fab_pack, generate_firmware
from ..engine import build_assembly, export_assembly, render_views, run_dfm_analysis, verify_assembly
from ..sim import render_studio_showcase, run_kinematics_sim, run_structural_sim, run_thermal_sim
from ..workspace import update_params

AUTONOMY_MODES = ("co_pilot", "milestone_gates", "full_auto")
MILESTONE_ORDER = ("concept", "fit_verified", "export_ready")
MAX_AUTOFIX_RETRIES = 3


def _db_path(project_root: Path) -> Path:
    d = project_root / ".tvashter"
    d.mkdir(parents=True, exist_ok=True)
    return d / "org_jobs.sqlite3"


def _connect(project_root: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(_db_path(project_root)))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS org_jobs (
            id TEXT PRIMARY KEY,
            goal TEXT NOT NULL,
            autonomy_mode TEXT NOT NULL,
            status TEXT NOT NULL,
            stage TEXT NOT NULL,
            retries INTEGER NOT NULL DEFAULT 0,
            approved_stages TEXT NOT NULL DEFAULT '[]',
            events TEXT NOT NULL DEFAULT '[]',
            result_summary TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "goal": row["goal"],
        "autonomy_mode": row["autonomy_mode"],
        "status": row["status"],
        "stage": row["stage"],
        "retries": row["retries"],
        "approved_stages": json.loads(row["approved_stages"]),
        "events": json.loads(row["events"]),
        "result_summary": json.loads(row["result_summary"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_jobs(project_root: Path) -> list[dict[str, Any]]:
    conn = _connect(project_root)
    try:
        rows = conn.execute("SELECT * FROM org_jobs ORDER BY created_at DESC").fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        conn.close()


def get_job(project_root: Path, job_id: str) -> dict[str, Any]:
    conn = _connect(project_root)
    try:
        row = conn.execute("SELECT * FROM org_jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise FileNotFoundError(f"Job {job_id!r} not found.")
        return _row_to_dict(row)
    finally:
        conn.close()


def _save_job(project_root: Path, job: dict[str, Any]) -> dict[str, Any]:
    job["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = _connect(project_root)
    try:
        conn.execute(
            """
            UPDATE org_jobs
            SET status = ?, stage = ?, retries = ?, approved_stages = ?, events = ?, result_summary = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                job["status"],
                job["stage"],
                int(job["retries"]),
                json.dumps(job["approved_stages"]),
                json.dumps(job["events"]),
                json.dumps(job["result_summary"]),
                job["updated_at"],
                job["id"],
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return job


def _log(job: dict[str, Any], stage: str, message: str) -> None:
    job["events"].append(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "stage": stage,
            "message": message,
        }
    )


def create_job(
    project_root: Path,
    goal: str,
    autonomy_mode: str = "milestone_gates",
    auto_advance: bool = True,
) -> dict[str, Any]:
    """Create a new product-engineering job and advance up to the first required gate."""
    mode = autonomy_mode.strip().lower()
    if mode not in AUTONOMY_MODES:
        raise ValueError(f"Invalid autonomy_mode {autonomy_mode!r}. Choose from {AUTONOMY_MODES}")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = _connect(project_root)
    try:
        count = conn.execute("SELECT COUNT(*) AS c FROM org_jobs").fetchone()["c"]
        job_id = f"job_{count + 1:03d}"
        events = [{"timestamp": now, "stage": "concept", "message": f"Created job ({mode}): {goal}"}]
        conn.execute(
            """
            INSERT INTO org_jobs (id, goal, autonomy_mode, status, stage, retries, approved_stages, events, result_summary, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (job_id, goal, mode, "running", "concept", 0, "[]", json.dumps(events), "{}", now, now),
        )
        conn.commit()
    finally:
        conn.close()

    if auto_advance:
        return run_job_step(project_root, job_id)
    return get_job(project_root, job_id)


def run_job_step(project_root: Path, job_id: str) -> dict[str, Any]:
    """Execute the current milestone stage (with strict 3-retry autofix cap) and pause if gating applies."""
    job = get_job(project_root, job_id)
    if job["status"] == "completed":
        return job

    mode = job["autonomy_mode"]
    stage = job["stage"]

    if stage == "concept":
        assembly = build_assembly(project_root)
        exports = export_assembly(assembly, project_root)
        report = verify_assembly(assembly, project_root)
        render_views(assembly, project_root, report=report)
        job["result_summary"]["concept"] = {
            "parts": len(assembly.parts),
            "mass_g": assembly.total_mass_g,
            "passed": report.passed,
            "exports": exports,
        }
        _log(job, "concept", f"Compiled concept geometry ({len(assembly.parts)} parts, {assembly.total_mass_g} g).")
        if mode in ("co_pilot", "milestone_gates") and "concept" not in job["approved_stages"]:
            job["status"] = "awaiting_approval"
            _log(job, "concept", "Paused at Milestone Gate: awaiting Admin/Human approval for 'concept'.")
            saved = _save_job(project_root, job)
            from .concurrency import dispatch_webhook_event

            dispatch_webhook_event("job.awaiting_approval", {"project": project_root.name, "job_id": saved["id"], "stage": "concept", "goal": saved["goal"]})
            return saved
        job["stage"] = "fit_verified"
        _save_job(project_root, job)
        return run_job_step(project_root, job_id)

    if stage == "fit_verified":
        # Enforce strict 3-retry autofix cap
        assembly = build_assembly(project_root)
        report = verify_assembly(assembly, project_root)
        while not report.passed and job["retries"] < MAX_AUTOFIX_RETRIES:
            fixes, notes = _attempt_autofix(project_root)
            if not fixes:
                break
            job["retries"] += 1
            try:
                update_params(project_root, fixes, actor="agent")
                _log(job, "fit_verified", f"Autofix retry #{job['retries']}: " + " ".join(notes))
            except PermissionError as exc:
                _log(job, "fit_verified", f"Autofix halted by Human Lock: {exc}")
                break
            assembly = build_assembly(project_root)
            report = verify_assembly(assembly, project_root)

        dfm = run_dfm_analysis(assembly, project_root, preset="DEFAULT_FDM")
        ecad = build_kicad_and_fab_pack(project_root)
        structural = run_structural_sim(assembly, project_root)
        thermal = run_thermal_sim(assembly, project_root)
        kinematics = run_kinematics_sim(assembly)
        all_ok = (
            report.passed
            and dfm["passed"]
            and ecad["verification"]["passed"]
            and structural["passed"]
            and thermal["passed"]
            and kinematics["passed"]
        )
        job["result_summary"]["fit_verified"] = {
            "hardware_ci_passed": report.passed,
            "dfm_passed": dfm["passed"],
            "ecad_passed": ecad["verification"]["passed"],
            "structural_sf": structural["min_safety_factor"],
            "thermal_shell_c": thermal["outer_shell_temp_c"],
            "tipping_deg": kinematics["tipping_angle_deg"],
            "all_passed": all_ok,
        }
        _log(job, "fit_verified", f"Verified Mechanical, DFM, ECAD, Structural, Thermal & Kinematics (all_passed={all_ok}).")

        if not all_ok:
            job["status"] = "failed"
            _log(job, "fit_verified", f"Stopped after {job['retries']}/{MAX_AUTOFIX_RETRIES} retries: engineering check still failing.")
            saved = _save_job(project_root, job)
            from .concurrency import dispatch_webhook_event

            dispatch_webhook_event("job.failed", {"project": project_root.name, "job_id": saved["id"], "stage": "fit_verified", "goal": saved["goal"]})
            return saved

        if mode in ("co_pilot", "milestone_gates") and "fit_verified" not in job["approved_stages"]:
            job["status"] = "awaiting_approval"
            _log(job, "fit_verified", "Paused at Milestone Gate: awaiting Admin/Human approval for 'fit_verified'.")
            saved = _save_job(project_root, job)
            from .concurrency import dispatch_webhook_event

            dispatch_webhook_event("job.awaiting_approval", {"project": project_root.name, "job_id": saved["id"], "stage": "fit_verified", "goal": saved["goal"]})
            return saved

        job["stage"] = "export_ready"
        _save_job(project_root, job)
        return run_job_step(project_root, job_id)

    # Final stage: export_ready (BOM, Firmware, Studio Hero Render, STEP/STL/GLB/3MF)
    assembly = build_assembly(project_root)
    exports = export_assembly(assembly, project_root)
    bom = generate_bom(assembly, project_root)
    fw = generate_firmware(project_root)
    hero = render_studio_showcase(assembly, project_root, use_blender=False)
    job["result_summary"]["export_ready"] = {
        "exports": exports,
        "bom_q1_usd": bom["tiers"]["qty_1_unit_usd"],
        "bom_q100_usd": bom["tiers"]["qty_100_unit_usd"],
        "firmware_pin_map": fw["pin_map_h"],
        "hero_png": hero["hero_png"],
    }
    job["status"] = "completed"
    _log(job, "export_ready", f"Completed full manufacturing pack (BOM Q1=${bom['tiers']['qty_1_unit_usd']}, Q100=${bom['tiers']['qty_100_unit_usd']}).")
    saved = _save_job(project_root, job)
    from .concurrency import dispatch_webhook_event

    dispatch_webhook_event("job.completed", {"project": project_root.name, "job_id": saved["id"], "stage": "export_ready", "goal": saved["goal"], "bom_q1_usd": bom["tiers"]["qty_1_unit_usd"]})
    return saved


def approve_milestone(project_root: Path, job_id: str, approver: str = "admin") -> dict[str, Any]:
    """Approve the currently gated milestone stage and advance the job cleanly."""
    job = get_job(project_root, job_id)
    stage = job["stage"]
    if stage not in job["approved_stages"]:
        job["approved_stages"].append(stage)
    job["status"] = "running"
    _log(job, stage, f"Milestone '{stage}' approved by {approver}.")
    # Advance to next stage after approval
    if stage == "concept":
        job["stage"] = "fit_verified"
    elif stage == "fit_verified":
        job["stage"] = "export_ready"
    _save_job(project_root, job)
    return run_job_step(project_root, job_id)
