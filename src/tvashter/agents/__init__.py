"""Multi-CLI agent synchronization and isolated Git worktree management."""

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

__all__ = [
    "build_cli_invocation",
    "build_handoff_brief",
    "create_variant_worktree",
    "inspect_provider",
    "list_providers",
    "list_variant_worktrees",
    "remove_variant_worktree",
    "run_second_opinion_audit",
    "set_provider_override",
    "sync_agent_configs",
]
