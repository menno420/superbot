"""Automation executor — Phase 9g / Track 6 PR 17.

Per-action-kind dispatch from a single :func:`execute_rule` entry
point. Owns:

* The :class:`AutomationRunResult` shape consumed by the scheduler
  (Track 6 PR 18).
* The dispatch table that maps each documented ``action_kind`` to
  its async handler.
* The dry-run invariant: when ``dry_run=True`` no Discord-side
  side effect happens; the only DB write is the
  ``automation_runs`` row maintained by the caller (scheduler) via
  :func:`utils.db.automation.claim_run` / ``mark_running`` /
  ``finish_run``.

Per-action handlers are intentionally minimal in this PR:

* ``send_message`` — the message of :func:`services.scheduled_posts.prepare`.
* ``assign_role`` / ``remove_role`` — :meth:`member.add_roles` /
  :meth:`member.remove_roles`.
* ``post_readiness_summary`` — builds the existing readiness embed
  and sends it.
* ``post_leaderboard_summary`` — not built yet, so it fails.
* ``bind_channel`` / ``create_channel`` — owner-only; route through
  the existing :mod:`services.binding_mutation` and
  :mod:`services.resource_provisioning` pipelines.
* ``notify_owner`` — DM the guild owner.

Failure isolation: every handler call is wrapped in a try/except.
The exception goes back in ``AutomationRunResult.exc``: only the scheduler
decides whether it means refused, unknown or not sent. A handler that did
nothing (``skipped``) is a failure too, never a success.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import discord

from services import scheduled_posts
from services.automation_registry import (
    KNOWN_ACTION_KINDS,
    get_action,
    validate_action_config,
)
from utils.member_turns import one_at_a_time

logger = logging.getLogger("bot.services.automation_executor")


@dataclass(frozen=True)
class AutomationRunResult:
    """Outcome of one ``execute_rule`` call."""

    rule_id: int
    guild_id: int
    action_kind: str
    status: str  # "success" | "failure" | "skipped"
    dry_run: bool
    result_summary: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    exc: Exception | None = None

    @property
    def succeeded(self) -> bool:
        return self.status == "success"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def execute_rule(
    rule: dict[str, Any],
    *,
    dry_run: bool = False,
    bot: Any | None = None,
    guild: discord.Guild | None = None,
    actor_id: int | None = None,
    prepared: scheduled_posts.Prepared | None = None,
    nonce: str | None = None,
    scheduled_for: datetime | None = None,
) -> AutomationRunResult:
    """Dispatch ``rule`` to its action handler.

    ``rule`` is the dict returned by :func:`utils.db.automation.get_rule`.
    The scheduler hands one row in per ``execute_rule`` call.

    ``bot`` and ``guild`` are passed through to handlers that need
    Discord-side context. ``actor_id`` is the operator id recorded
    on the rule (``rule['created_by']``) and is used for owner-gated
    actions.

    ``prepared`` is a ``send_message`` that was checked already, and ``nonce``
    lets Discord drop a second copy of the same message.
    """
    rule_id = int(rule["id"])
    guild_id = int(rule["guild_id"])
    action_kind = str(rule.get("action_kind"))
    action_config = dict(rule.get("action_config") or {})

    if action_kind not in KNOWN_ACTION_KINDS:
        return AutomationRunResult(
            rule_id=rule_id,
            guild_id=guild_id,
            action_kind=action_kind,
            status="failure",
            dry_run=dry_run,
            error=f"unknown action_kind {action_kind!r}",
        )

    config_errors = validate_action_config(action_kind, action_config)
    if config_errors:
        return AutomationRunResult(
            rule_id=rule_id,
            guild_id=guild_id,
            action_kind=action_kind,
            status="failure",
            dry_run=dry_run,
            error="; ".join(config_errors),
        )

    handler = _HANDLERS.get(action_kind)
    if handler is None:
        return AutomationRunResult(
            rule_id=rule_id,
            guild_id=guild_id,
            action_kind=action_kind,
            status="failure",
            dry_run=dry_run,
            error=f"no executor handler for {action_kind!r}",
        )

    spec = get_action(action_kind)
    if spec is not None and spec.requires_owner and not dry_run:
        # We do not have the owner context here; gate via
        # actor_id present.  Track 8 wires the proper
        # ``setup_access.can_apply_setup`` resolution.
        if actor_id is None:
            return AutomationRunResult(
                rule_id=rule_id,
                guild_id=guild_id,
                action_kind=action_kind,
                status="failure",
                dry_run=dry_run,
                error=(
                    f"action {action_kind!r} requires owner authority but "
                    "no actor_id supplied to executor"
                ),
            )

    if guild is None and not dry_run:
        return AutomationRunResult(
            rule_id=rule_id,
            guild_id=guild_id,
            action_kind=action_kind,
            status="failure",
            dry_run=dry_run,
            error="the server is not available",
        )

    ready: dict[str, Any] = (
        {"prepared": prepared, "nonce": nonce} if action_kind == "send_message" else {}
    )
    if action_kind in {"assign_role", "remove_role"}:
        ready["scheduled_for"] = scheduled_for
    try:
        summary = await handler(
            rule=rule,
            config=action_config,
            dry_run=dry_run,
            bot=bot,
            guild=guild,
            actor_id=actor_id,
            **ready,
        )
    except Exception as exc:  # noqa: BLE001 — handler boundary
        logger.exception(
            "automation_executor: handler raised for rule_id=%d (action=%s)",
            rule_id,
            action_kind,
        )
        return AutomationRunResult(
            rule_id=rule_id,
            guild_id=guild_id,
            action_kind=action_kind,
            status="failure",
            dry_run=dry_run,
            error=f"{type(exc).__name__}: {exc}",
            exc=exc,
        )

    if summary and summary.get("skipped"):
        return AutomationRunResult(
            rule_id=rule_id,
            guild_id=guild_id,
            action_kind=action_kind,
            status="failure",
            dry_run=dry_run,
            result_summary=summary,
            error=str(summary.get("reason") or "nothing was done"),
        )

    return AutomationRunResult(
        rule_id=rule_id,
        guild_id=guild_id,
        action_kind=action_kind,
        status="success",
        dry_run=dry_run,
        result_summary=summary or {},
    )


# ---------------------------------------------------------------------------
# Per-action handlers
# ---------------------------------------------------------------------------


async def _handle_send_message(
    *,
    rule: dict[str, Any],
    config: dict[str, Any],
    dry_run: bool,
    bot: Any | None,
    guild: discord.Guild | None,
    actor_id: int | None,
    prepared: scheduled_posts.Prepared | None,
    nonce: str | None,
) -> dict[str, Any]:
    del actor_id, bot
    if dry_run or guild is None:
        return {
            "would_send_to": int(config["channel_id"]),
            "rendered_length": len(str(config["template"])),
            "dry_run": dry_run,
        }
    ready = prepared or await scheduled_posts.prepare(rule, guild)
    message = await ready.channel.send(**ready.message, nonce=nonce)
    return {"sent_to": ready.channel.id, "message_id": message.id}


async def _handle_role(
    *,
    rule: dict[str, Any],
    config: dict[str, Any],
    dry_run: bool,
    bot: Any | None,
    guild: discord.Guild | None,
    actor_id: int | None,
    scheduled_for: datetime | None,
) -> dict[str, Any]:
    del actor_id
    from core.runtime.guild_resources import resolve_member

    role_id = int(config["role_id"])
    user_id = int(rule.get("trigger_config", {}).get("member_id", 0))
    action = str(rule["action_kind"])
    if dry_run or guild is None:
        return {
            f"would_{action}": role_id,
            ("to_member" if action == "assign_role" else "from_member"): user_id,
            "dry_run": dry_run,
        }
    # Bind before waiting, even if Discord mutates the cached object in place.
    original = resolve_member(guild, user_id)
    joined = original.joined_at if original is not None else None
    if (
        guild.unavailable
        or guild.id != rule["guild_id"]
        or original is None
        or original.id != user_id
        or original.guild is not guild
        or not isinstance(joined, datetime)
        or joined.utcoffset() is None
        or not isinstance(scheduled_for, datetime)
        or scheduled_for.utcoffset() is None
        or joined > scheduled_for
    ):
        return {"skipped": True, "reason": "Cannot verify the original membership."}
    return await _apply_rule_role(
        guild.id,
        user_id,
        guild,
        joined,
        role_id,
        action,
        int(rule["id"]),
        rule.get("updated_at"),
        bot,
    )


@one_at_a_time
async def _apply_rule_role(
    guild_id: int,
    user_id: int,
    guild: discord.Guild,
    joined: datetime,
    role_id: int,
    action: str,
    rule_id: int,
    revision: datetime | None,
    bot: Any | None,
) -> dict[str, Any]:
    """Serialize both directions with menus, timers and tier changes."""
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild_id):
        return {"skipped": True, "reason": PAUSED}

    from core.runtime.guild_resources import resolve_member, resolve_role
    from utils.db import automation

    fresh = await guild.fetch_member(user_id)
    current = await automation.get_rule(rule_id)
    if (
        current is None
        or not current["enabled"]
        or current["guild_id"] != guild_id
        or revision is None
        or current["updated_at"] != revision
        or current["action_kind"] != action
        or int(current["action_config"]["role_id"]) != role_id
        or int(current["trigger_config"].get("member_id", 0)) != user_id
    ):
        return {"skipped": True, "reason": "The role rule changed or was disabled."}
    cached = resolve_member(guild, user_id)
    role = resolve_role(guild, role_id=role_id)
    if (
        guild.unavailable
        or (bot is not None and bot.get_guild(guild_id) is not guild)
        or cached is None
        or role is None
        or role.id != role_id
        or role.guild is not guild
        or any(
            member.id != user_id
            or member.guild is not guild
            or member.joined_at != joined
            for member in (cached, fresh)
        )
    ):
        return {"skipped": True, "reason": "Cannot confirm the same member and role."}
    if action == "assign_role":
        await fresh.add_roles(role, reason="automation:assign_role")
        return {"assigned_role": role_id, "to_member": user_id}
    if action == "remove_role":
        await fresh.remove_roles(role, reason="automation:remove_role")
        return {"removed_role": role_id, "from_member": user_id}
    return {"skipped": True, "reason": "Unknown role action."}


async def _handle_post_readiness_summary(
    *,
    rule: dict[str, Any],
    config: dict[str, Any],
    dry_run: bool,
    bot: Any | None,
    guild: discord.Guild | None,
    actor_id: int | None,
) -> dict[str, Any]:
    del rule, bot, actor_id
    channel_id = int(config["channel_id"])
    if dry_run or guild is None:
        return {
            "would_post_readiness_to": channel_id,
            "dry_run": dry_run,
        }
    from cogs.diagnostic._platform_embeds import build_setup_readiness_embed

    embed = await build_setup_readiness_embed(guild.id, guild=guild)
    channel = guild.get_channel(channel_id)
    if channel is None:
        return {"skipped": True, "reason": "channel not in cache"}
    if not isinstance(
        channel,
        (discord.TextChannel, discord.VoiceChannel, discord.StageChannel),
    ):
        return {
            "skipped": True,
            "reason": "channel is not a sendable text/voice/stage channel",
        }
    await channel.send(embed=embed)
    return {"posted_readiness_to": channel_id}


async def _handle_post_leaderboard_summary(
    *,
    rule: dict[str, Any],
    config: dict[str, Any],
    dry_run: bool,
    bot: Any | None,
    guild: discord.Guild | None,
    actor_id: int | None,
) -> dict[str, Any]:
    """Nothing is built behind this action yet."""
    del rule, bot, actor_id, guild
    if not dry_run:
        return {"skipped": True, "reason": "not built yet"}
    return {
        "placeholder": True,
        "would_post_to": int(config["channel_id"]),
        "subsystem": str(config["subsystem"]),
        "dry_run": dry_run,
    }


async def _handle_bind_channel(
    *,
    rule: dict[str, Any],
    config: dict[str, Any],
    dry_run: bool,
    bot: Any | None,
    guild: discord.Guild | None,
    actor_id: int | None,
) -> dict[str, Any]:
    del rule, bot
    if dry_run or guild is None or actor_id is None:
        return {
            "would_bind": {
                "subsystem": config["subsystem"],
                "binding_name": config["binding_name"],
                "channel_id": config["channel_id"],
            },
            "dry_run": dry_run,
        }
    from core.runtime.subsystem_schema import BindingKind, get_schema
    from services.binding_mutation import BindingMutationPipeline

    schema = get_schema(str(config["subsystem"]))
    if schema is None:
        return {
            "skipped": True,
            "reason": f"subsystem {config['subsystem']!r} not registered",
        }
    from core.runtime.guild_resources import resolve_member

    actor = resolve_member(guild, actor_id)
    if actor is None:
        return {
            "skipped": True,
            "reason": f"actor {actor_id} not in guild cache",
        }
    result = await BindingMutationPipeline().set_binding(
        guild,
        str(config["subsystem"]),
        str(config["binding_name"]),
        BindingKind.CHANNEL,
        int(config["channel_id"]),
        actor,
    )
    return {
        "bound": True,
        "mutation_id": result.mutation_id,
        "target_id": int(config["channel_id"]),
    }


async def _handle_create_channel(
    *,
    rule: dict[str, Any],
    config: dict[str, Any],
    dry_run: bool,
    bot: Any | None,
    guild: discord.Guild | None,
    actor_id: int | None,
) -> dict[str, Any]:
    del rule, bot
    if dry_run or guild is None or actor_id is None:
        return {
            "would_create": {
                "subsystem": config["subsystem"],
                "binding_name": config["binding_name"],
                "name": config["name"],
            },
            "dry_run": dry_run,
        }
    from core.runtime.guild_resources import resolve_member
    from services.resource_provisioning import (
        ProvisioningRequest,
        ResourceProvisioningPipeline,
    )

    actor = resolve_member(guild, actor_id)
    if actor is None:
        return {
            "skipped": True,
            "reason": f"actor {actor_id} not in guild cache",
        }
    request = ProvisioningRequest(
        subsystem=str(config["subsystem"]),
        binding_name=str(config["binding_name"]),
        mode="create",
        custom_name=str(config["name"]),
    )
    result = await ResourceProvisioningPipeline().provision(
        guild,
        request,
        actor,
        confirmed=True,
    )
    return {
        "created": True,
        "mutation_id": result.mutation_id,
        "outcome": result.outcome,
    }


async def _handle_notify_owner(
    *,
    rule: dict[str, Any],
    config: dict[str, Any],
    dry_run: bool,
    bot: Any | None,
    guild: discord.Guild | None,
    actor_id: int | None,
) -> dict[str, Any]:
    del rule, bot, actor_id
    template = str(config["template"])
    if dry_run or guild is None:
        return {
            "would_dm_owner": True,
            "rendered_length": len(template),
            "dry_run": dry_run,
        }
    if guild.owner is None:
        return {"skipped": True, "reason": "the server's owner is not known"}
    try:
        await guild.owner.send(template)
    except Exception as exc:  # noqa: BLE001 — DM may be closed
        return {
            "skipped": True,
            "reason": f"{type(exc).__name__}: {exc}",
        }
    return {"dm_sent_to": guild.owner.id}


_HANDLERS: dict[str, Callable[..., Awaitable[dict[str, Any]]]] = {
    "send_message": _handle_send_message,
    "assign_role": _handle_role,
    "remove_role": _handle_role,
    "post_readiness_summary": _handle_post_readiness_summary,
    "post_leaderboard_summary": _handle_post_leaderboard_summary,
    "bind_channel": _handle_bind_channel,
    "create_channel": _handle_create_channel,
    "notify_owner": _handle_notify_owner,
}


__all__ = [
    "AutomationRunResult",
    "execute_rule",
]
