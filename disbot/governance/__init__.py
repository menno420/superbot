"""Governance package — public API.

All public names are re-exported here so callers can import from either:
  - ``governance`` (new code)
  - ``services.governance_service`` (legacy, backward-compatible thin wrapper)

Layer order (no circular imports):
  models → events → cache → dependency → resolver → cleanup → execution
         → snapshot → health → writes
"""

from __future__ import annotations

from governance.cache import (  # noqa: F401
    GovernanceCacheBackend,
    forget_guild,
    invalidate_guild_cache,
    register_failed_subsystems,
)
from governance.cleanup import resolve_cleanup_policy  # noqa: F401
from governance.events import (  # noqa: F401
    EVT_CACHE_INVALIDATED,
    EVT_CLEANUP_CHANGED,
    EVT_EXECUTION_ALLOWED,
    EVT_EXECUTION_DENIED,
    EVT_VISIBILITY_CHANGED,
)
from governance.execution import resolve_execution  # noqa: F401
from governance.health import run_governance_healthcheck  # noqa: F401
from governance.models import (  # noqa: F401
    SCOPE_PARENT,
    SCOPE_PRIORITY,
    CleanupPolicy,
    CommandPolicy,
    ExecutionResult,
    ExecutionTrace,
    GovernanceContext,
    GovernanceDiff,
    GovernanceHealthReport,
    GovernanceSnapshot,
    PolicySource,
    ResolutionTrace,
    SubsystemEffectiveState,
    SubsystemState,
    VisibilityResult,
)
from governance.resolver import (  # noqa: F401
    _resolve_member_tier,
    action_in_scope,
    get_visible_subsystems,
    resolve_member_tier,
    resolve_visibility,
)
from governance.snapshot import (  # noqa: F401
    build_governance_snapshot,
    diff_governance_snapshots,
)
from governance.templates import (  # noqa: F401
    GovernanceTemplate,
    apply_template,
    export_template,
    load_template,
    save_template,
)
from governance.writes import (  # noqa: F401
    GovernanceMutationPipeline,
    check_governance_version,
    remove_cleanup_policy_for_scope,
    set_cleanup_policy_for_scope,
    set_subsystem_visibility,
)
from utils.governance_exceptions import (  # noqa: F401
    GovernanceError,
    UnauthorizedGovernanceWriteError,
)
from utils.subsystem_registry import (
    CAPABILITY_TO_SUBSYSTEM,
    SUBSYSTEMS,
    get_subsystem_for_command,
)
from utils.visibility_rules import is_tier_sufficient

# ---------------------------------------------------------------------------
# Composite public functions that span multiple layers
# (kept here rather than in any single submodule to avoid circular imports)
# ---------------------------------------------------------------------------


async def resolve_command_policy(
    ctx: GovernanceContext,
    command_name: str,
) -> CommandPolicy:
    """Full policy resolution for a message command invocation attempt.

    Returns allowed=True for unknown commands (not a governance concern).
    """
    found = get_subsystem_for_command(command_name)
    if found is None:
        # Unknown command — not a governance concern
        return CommandPolicy(
            allowed=True,
            cleanup=CleanupPolicy(
                delete_message=False,
                delete_after_seconds=0,
                send_feedback=False,
                resolved_from=PolicySource.REGISTRY_DEFAULT,
            ),
            feedback=None,
            redirect_channel_mention=None,
        )

    subsystem_name, subsystem_meta = found
    visible = await get_visible_subsystems(ctx)

    # The role hub already permits this single action for Manage Roles.
    # Keep the tier audience unchanged and recheck overrides on every use.
    if subsystem_name in visible or (
        subsystem_name == "role"
        and command_name == "rolemenu"
        and await action_in_scope(ctx, "role", "manage_roles")
    ):
        return CommandPolicy(
            allowed=True,
            cleanup=CleanupPolicy(
                delete_message=False,
                delete_after_seconds=0,
                send_feedback=False,
                resolved_from=PolicySource.REGISTRY_DEFAULT,
            ),
            feedback=None,
            redirect_channel_mention=None,
        )

    # Blocked — build cleanup + feedback
    cleanup = await resolve_cleanup_policy(ctx)
    # The response owner checks destinations only for an actual, visible refusal.

    feedback = None
    if cleanup.send_feedback:
        needed = subsystem_meta.get("visibility_tier", "user")
        if is_tier_sufficient(await _resolve_member_tier(ctx), needed):
            feedback = _build_feedback(subsystem_meta)
        else:
            feedback = f"❌ **{subsystem_meta['display_name']}** is for staff."

    return CommandPolicy(
        allowed=False,
        cleanup=cleanup,
        feedback=feedback,
        redirect_channel_mention=None,
    )


async def resolve_all_subsystem_visibility(
    ctx: GovernanceContext,
) -> dict[str, bool]:
    """All subsystems with resolved enabled state."""
    result = await resolve_visibility(ctx)
    return {name: (name in result.visible_subsystems) for name in SUBSYSTEMS}


async def resolve_all_capabilities(ctx: GovernanceContext) -> dict[str, bool]:
    """All capabilities with resolved allowed state."""
    visible = await get_visible_subsystems(ctx)
    return {
        cap: (subsystem in visible)
        for cap, subsystem in CAPABILITY_TO_SUBSYSTEM.items()
    }


async def resolve_subsystem_state(
    ctx: GovernanceContext,
    subsystem_name: str,
) -> SubsystemEffectiveState:
    """Complete resolved state for one subsystem. Powers /why, admin diagnostics."""
    vis = await resolve_visibility(ctx)
    cleanup = await resolve_cleanup_policy(ctx)

    state = (
        SubsystemState.ENABLED
        if subsystem_name in vis.visible_subsystems
        else SubsystemState.DISABLED
    )
    trace = vis.traces.get(
        subsystem_name,
        ResolutionTrace(
            subsystem=subsystem_name,
            checked_scopes=[],
            matched_scope=None,
            dependency_blocks=[],
            final_state=state,
        ),
    )
    source = vis.resolved_from.get(subsystem_name, PolicySource.REGISTRY_DEFAULT)

    return SubsystemEffectiveState(
        name=subsystem_name,
        state=trace.final_state,
        visibility_source=source,
        execution_allowed=subsystem_name in vis.visible_subsystems,
        execution_source=source,
        dependency_blocks=trace.dependency_blocks,
        cleanup_policy=cleanup,
        trace=trace,
    )


# ---------------------------------------------------------------------------
# Internal helpers (re-used by resolve_command_policy)
# ---------------------------------------------------------------------------


def _build_feedback(subsystem_meta: dict) -> str:
    name = subsystem_meta.get("display_name", "This")
    emoji = subsystem_meta.get("emoji", "❌")
    return f"{emoji} **{name}** commands are disabled in this channel."


__all__ = [
    # models
    "SCOPE_PARENT",
    "SCOPE_PRIORITY",
    "CleanupPolicy",
    "CommandPolicy",
    "ExecutionResult",
    "ExecutionTrace",
    "GovernanceContext",
    "GovernanceDiff",
    "GovernanceError",
    "GovernanceHealthReport",
    "GovernanceSnapshot",
    "PolicySource",
    "ResolutionTrace",
    "SubsystemEffectiveState",
    "SubsystemState",
    "VisibilityResult",
    # events
    "EVT_CACHE_INVALIDATED",
    "EVT_CLEANUP_CHANGED",
    "EVT_EXECUTION_ALLOWED",
    "EVT_EXECUTION_DENIED",
    "EVT_VISIBILITY_CHANGED",
    # cache
    "GovernanceCacheBackend",
    "forget_guild",
    "invalidate_guild_cache",
    "register_failed_subsystems",
    # resolver
    "get_visible_subsystems",
    "action_in_scope",
    "resolve_visibility",
    # cleanup
    "resolve_cleanup_policy",
    # execution
    "resolve_execution",
    # snapshot
    "build_governance_snapshot",
    "diff_governance_snapshots",
    # health
    "run_governance_healthcheck",
    # writes
    "GovernanceMutationPipeline",
    "UnauthorizedGovernanceWriteError",
    "check_governance_version",
    "remove_cleanup_policy_for_scope",
    "set_cleanup_policy_for_scope",
    "set_subsystem_visibility",
    # templates
    "GovernanceTemplate",
    "apply_template",
    "export_template",
    "load_template",
    "save_template",
    # composite
    "resolve_all_capabilities",
    "resolve_all_subsystem_visibility",
    "resolve_command_policy",
    "resolve_subsystem_state",
]
