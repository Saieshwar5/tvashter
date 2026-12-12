"""Multi-CLI agent synchronization and isolated Git worktree management."""

from __future__ import annotations

from typing import Any

from .providers import (
    build_cli_invocation,
    build_handoff_brief,
    inspect_provider,
    list_providers,
    run_second_opinion_audit,
    set_provider_override,
)
from .sync import sync_agent_configs
from .worktree import create_variant_worktree, list_variant_worktrees, remove_variant_worktree

_DESIGNER_EXPORTS = {
    "parse_freeform_product_brief",
    "plan_with_frontier_provider",
    "run_autonomous_design_loop",
}


def __getattr__(name: str) -> Any:
    if name in _DESIGNER_EXPORTS:
        from . import designer

        return getattr(designer, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "build_cli_invocation",
    "build_handoff_brief",
    "create_variant_worktree",
    "inspect_provider",
    "list_providers",
    "list_variant_worktrees",
    "parse_freeform_product_brief",
    "plan_with_frontier_provider",
    "remove_variant_worktree",
    "run_autonomous_design_loop",
    "run_second_opinion_audit",
    "set_provider_override",
    "sync_agent_configs",
]
