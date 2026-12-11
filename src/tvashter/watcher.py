"""Real-time workspace filesystem watcher broadcasting external edits to Studio UI via WebSocket."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable

WATCHED_PATTERNS = (
    "tvashter.yaml",
    "specs/*.yaml",
    "mech/*.py",
    "mech/imports/*",
    "elec/*.yaml",
    "elec/kicad/*",
    "lab/*.yaml",
)


def compute_workspace_fingerprint(project_root: Path) -> dict[str, float]:
    """Return ``{relative_path: mtime_ns}`` for all watched engineering files."""
    fp: dict[str, float] = {}
    for pattern in WATCHED_PATTERNS:
        for path in project_root.glob(pattern):
            if path.is_file():
                try:
                    fp[str(path.relative_to(project_root))] = float(path.stat().st_mtime_ns)
                except OSError:
                    continue
    return fp


def detect_changed_files(prev: dict[str, float], curr: dict[str, float]) -> list[str]:
    """Compare two workspace fingerprints and return sorted list of added/modified/deleted files."""
    changed = [
        k for k in (set(prev.keys()) | set(curr.keys()))
        if prev.get(k) != curr.get(k)
    ]
    return sorted(changed)


class WorkspaceWatcher:
    """Async polling/watchfiles workspace monitor for live external-editor round-trips."""

    def __init__(
        self,
        get_root: Callable[[], Path],
        on_change: Callable[[list[str]], Any],
        interval_s: float = 0.75,
    ) -> None:
        self._get_root = get_root
        self._on_change = on_change
        self._interval_s = interval_s
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._last_root: Path | None = None
        self._last_fp: dict[str, float] = {}

    def poll_once(self) -> list[str]:
        """Synchronously check for external file edits (useful for tests & direct calls)."""
        root = self._get_root()
        fp = compute_workspace_fingerprint(root)
        if self._last_root != root:
            self._last_root = root
            self._last_fp = fp
            return []
        changed = detect_changed_files(self._last_fp, fp)
        self._last_fp = fp
        if changed:
            self._on_change(changed)
        return changed

    async def _loop(self) -> None:
        while self._running:
            try:
                self.poll_once()
            except Exception:
                pass
            await asyncio.sleep(self._interval_s)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._last_root = self._get_root()
        self._last_fp = compute_workspace_fingerprint(self._last_root)
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
