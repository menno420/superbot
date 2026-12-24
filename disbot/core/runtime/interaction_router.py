"""Central dispatcher for Discord component interactions.

All button presses, select-menu choices, and modal submissions that belong to
the runtime platform flow through this router.  Each handler is registered
under a *custom_id prefix*; the router strips the prefix and passes the
remainder as the ``action`` argument.

Custom ID convention (set by the panel/view that creates each component):

    <prefix>:<action>[:<opaque-data>]

    e.g.  "economy:daily_claim"
          "mining:mine:iron_ore"

Handlers are registered with:

    router.register("economy", economy_handler)

Where economy_handler has the signature:

    async def economy_handler(
        interaction: discord.Interaction,
        action: str,
        session: Session | None,
        request_id: str,
    ) -> None: ...

All registered handlers are called inside a governance authorization guard.
Handlers that need per-action capability checks should call
ui_permissions.can_execute() or ui_permissions.require_execution() themselves.

Public surface:
    register(prefix, handler)          → None
    dispatch(interaction)              → None
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable

import discord

from core.runtime import session_manager, usage
from services import metrics

logger = logging.getLogger("bot.runtime.router")

# Handler signature: (interaction, action, session, request_id) → Awaitable[None]
_Handler = Callable[
    [discord.Interaction, str, "session_manager.Session | None", str],
    Awaitable[None],
]

_handlers: dict[str, _Handler] = {}

# One-shot WARNING dedup for unhandled custom_id prefixes — the metric
# increments on every occurrence, the log fires once per process per
# prefix to avoid drowning the log file when a removed cog has buttons
# sitting in old Discord messages.
_WARNED_UNHANDLED: set[str] = set()

# discord.py gives every button without its own custom_id a random one. Those
# share one metric label: a label each would grow without end.
_RANDOM_ID = re.compile(r"[0-9a-f]{32}")
_RANDOM_LABEL = "random"

# RC-3 / ADR-004: subsystem prefixes whose interactions FAIL CLOSED when the
# governance gate itself throws (owner-scoped / mutating / admin surfaces).
# Every other prefix stays fail-open (availability over strictness).  Default
# posture is fail-open; this set is the deliberate opt-in.  Entries that don't
# correspond to a routed prefix are harmless no-ops.
_FAIL_CLOSED_PREFIXES: frozenset[str] = frozenset(
    {
        "settings",
        "setup",
        "provisioning",
        "admin",
        "governance",
        "bindings",
        "rollout",
        "moderation",
        "role",
        "ai",
        "logging",
        "cleanup",
        "diagnostic",
    },
)


def register(prefix: str, handler: _Handler) -> None:
    """Register *handler* to receive interactions whose custom_id starts with *prefix*."""
    if prefix in _handlers:
        logger.warning("Overwriting existing handler for prefix %r", prefix)
    _handlers[prefix] = handler
    logger.debug("Registered interaction handler for prefix %r", prefix)


async def dispatch(interaction: discord.Interaction) -> None:
    """Route an incoming interaction to the correct registered handler.

    Generates a unique request_id for traceability, resolves the user's
    session, and delegates to the matching handler.  Unknown prefixes are
    silently ignored (they belong to ephemeral or non-runtime views).
    """
    custom_id: str = getattr(interaction, "custom_id", None) or ""
    if not custom_id:
        # Modals and some select menus carry custom_id differently.
        # Try data attribute as fallback.
        data = getattr(interaction, "data", {}) or {}
        custom_id = data.get("custom_id", "")

    if not custom_id:
        return

    prefix, _, rest = custom_id.partition(":")
    handler = _handlers.get(prefix)
    if handler is None:
        # Not a runtime-managed interaction.  The metric increments on
        # every occurrence; the WARNING fires once per process per prefix,
        # and only when no view took the press either: a leftover button from
        # a removed cog, or a typo'd register() call.
        from core.runtime.expired_panels import answer_if_expired

        is_random = _RANDOM_ID.fullmatch(custom_id) is not None
        label = _RANDOM_LABEL if is_random else prefix
        metrics.interaction_unhandled_total.labels(prefix=label).inc()
        expired = await answer_if_expired(interaction, custom_id)
        if expired and not is_random and prefix not in _WARNED_UNHANDLED:
            _WARNED_UNHANDLED.add(prefix)
            logger.warning(
                "Unhandled interaction prefix %r — no handler registered "
                "via interaction_router.register(). Likely a typo in a "
                "cog's register() call or a leftover button from a "
                "removed cog.",
                prefix,
            )
        return

    scope = usage.discord_scope(getattr(interaction, "id", None), interaction.guild_id)
    category = (
        "modal"
        if getattr(interaction, "type", None) is discord.InteractionType.modal_submit
        else "component"
    )
    with (
        usage.bind(scope),
        usage.observe(
            "interaction", f"{prefix}.{category}", unique=True
        ) as observation,
    ):
        await _dispatch_registered(interaction, prefix, rest, handler, observation)


async def _dispatch_registered(
    interaction: discord.Interaction,
    prefix: str,
    rest: str,
    handler: _Handler,
    observation: usage.Observation,
) -> None:
    request_id = str(uuid.uuid4())
    logger.info(
        "INTERACTION | req=%s | prefix=%s | action=%s | user=%s | guild=%s",
        request_id,
        prefix,
        rest,
        getattr(interaction.user, "id", None),
        interaction.guild_id,
    )

    # Governance gate (Phase 1.3 — centralized enforcement).
    # Check subsystem visibility BEFORE resolving a session or calling the handler.
    # This ensures that disabling a subsystem blocks interactions (button presses,
    # modal submissions) just as it blocks command invocations.
    if interaction.guild_id:
        try:
            from governance import GovernanceContext, get_visible_subsystems

            gov_ctx = GovernanceContext.from_interaction(interaction)
            visible = await get_visible_subsystems(gov_ctx)
            if prefix not in visible:
                logger.debug(
                    "INTERACTION DENIED | req=%s | subsystem=%s | user=%s | "
                    "reason=subsystem_disabled",
                    request_id,
                    prefix,
                    getattr(interaction.user, "id", None),
                )
                observation.outcome = "denied"
                if not interaction.response.is_done():
                    await interaction.response.send_message(
                        "❌ This feature is currently disabled here.",
                        ephemeral=True,
                    )
                return
        except Exception as exc:
            # The governance gate itself threw.  The metric counts every such
            # gate failure (by subsystem) so operators see the spike regardless
            # of the posture taken below.
            metrics.governance_fail_open_total.labels(subsystem=prefix).inc()
            if prefix in _FAIL_CLOSED_PREFIXES:
                # RC-3 / ADR-004: owner / mutating / admin surfaces FAIL CLOSED —
                # deny an action we cannot authorize rather than allow it.
                logger.warning(
                    "Governance gate failed for req=%s | prefix=%s: %s — "
                    "DENYING (fail-closed surface, ADR-004)",
                    request_id,
                    prefix,
                    exc,
                )
                observation.outcome = "denied"
                if not interaction.response.is_done():
                    await interaction.response.send_message(
                        "❌ This action can't be verified right now. "
                        "Please try again shortly.",
                        ephemeral=True,
                    )
                return
            # Read-only / public surfaces stay fail-open (today's behavior):
            # prefer availability over strictness when governance is broken.
            logger.warning(
                "Governance gate failed for req=%s | prefix=%s: %s — "
                "allowing (fail-open fallback)",
                request_id,
                prefix,
                exc,
            )

    # Resolve the session for this user+channel+subsystem (subsystem = prefix).
    session: session_manager.Session | None = None
    if interaction.guild_id and interaction.channel_id:
        try:
            session = await session_manager.get_or_create(
                user_id=interaction.user.id,
                guild_id=interaction.guild_id,
                channel_id=interaction.channel_id,
                subsystem=prefix,
            )
        except Exception as exc:
            logger.warning("Session resolution failed for req=%s: %s", request_id, exc)

    # Phase S3.1 / O-2: observe handler latency.  The histogram observation
    # runs in the finally block so it covers success, PermissionError,
    # and unexpected exceptions equally.
    handler_started_at = time.monotonic()
    try:
        await handler(interaction, rest, session, request_id)
    except PermissionError:
        observation.outcome = "denied"
        # ui_permissions.require_execution() already sent the ephemeral reply.
        pass
    except Exception as exc:
        observation.outcome = "error"
        logger.error(
            "Handler error | req=%s | prefix=%s | action=%s: %s",
            request_id,
            prefix,
            rest,
            exc,
            exc_info=True,
        )
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "⚠️ An unexpected error occurred. Please try again.",
                ephemeral=True,
            )
    finally:
        elapsed = time.monotonic() - handler_started_at
        metrics.interaction_handler_seconds.labels(prefix=prefix).observe(elapsed)
        # Phase S3.2: record into the slow-path ring buffer if over
        # threshold.  Imported lazily to avoid pulling slow_path_log
        # at module load (kept the router's import surface compact).
        from core.runtime import slow_path_log

        slow_path_log.maybe_record("interaction", prefix, elapsed * 1000)
