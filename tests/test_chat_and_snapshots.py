"""Tests for single-thread project chat history, visual snapshots, restore, and 3D compare."""

from pathlib import Path

from tvashter.chat_store import (
    append_chat_message,
    compare_snapshots,
    create_snapshot,
    list_snapshots,
    load_chat,
    restore_snapshot,
)
from tvashter.cli import main as cli_main
from tvashter.workspace import init_project, update_params


def test_chat_history_and_visual_snapshot_restore_compare(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TVASHTER_HOME", str(tmp_path / "studio_home"))
    proj = tmp_path / "desk-lamp"
    init_project(proj, name="Smart Desk Lamp")

    # Initial snapshot (height = 24 mm)
    snap1 = create_snapshot(proj, label="Initial 24mm design", provider="claude")
    assert snap1["id"] == "snap_001"
    assert snap1["passed"] is True
    assert (proj / ".tvashter" / "snapshots" / "snap_001" / "cutaway.png").exists()

    append_chat_message(
        proj,
        role="assistant",
        provider="claude",
        text="Created initial 24mm enclosure.",
        steps=[{"title": "Built 3D assembly", "status": "done"}],
        snapshot_id=snap1["id"],
    )

    # Modify height to 30 mm and create snapshot #2
    update_params(proj, {"case_height_mm": 30.0}, actor="agent")
    snap2 = create_snapshot(proj, label="Taller 30mm design", provider="codex")
    assert snap2["id"] == "snap_002"
    assert len(list_snapshots(proj)) == 2

    # Compare snap_001 vs current live (30mm)
    diff = compare_snapshots(proj, "snap_001")
    assert diff["delta"]["height_z_mm"] == 6.0
    assert diff["delta"]["mass_g"] > 0.0

    # Restore snap_001 and verify height goes cleanly back to 24mm
    restored = restore_snapshot(proj, "snap_001")
    assert restored["restored_snapshot"] == "snap_001"
    assert restored["assembly"]["outer_envelope_mm"]["height_z"] == 24.0
    assert restored["verification"]["passed"] is True

    # Verify chat persisted cleanly and CLI snapshot commands work
    msgs = load_chat(proj)
    assert len(msgs) == 1
    assert msgs[0]["snapshot_id"] == "snap_001"
    assert cli_main(["snapshot", "list", "--root", str(proj)]) == 0
    assert cli_main(["snapshot", "compare", "snap_001", "--root", str(proj)]) == 0
