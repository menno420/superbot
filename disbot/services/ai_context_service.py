"""Assemble the per-request :class:`AIRequestContext` payload.

A thin helper so the natural-language stage doesn't have to know
where each piece of metadata comes from. Reads from the discord
:class:`Message` plus the policy snapshot the resolver returned.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.runtime.ai.contracts import AIRequestContext, AIScope, AITask


@dataclass(frozen=True)
class BuiltContext:
    request_context: AIRequestContext
    correlation_id: str


def build(
    *,
    task: AITask,
    guild_id: int,
    actor_id: int,
    channel_id: int,
    correlation_id: str,
    scope: AIScope = AIScope.USER,
    source: str = "natural_language_stage",
) -> BuiltContext:
    ctx = AIRequestContext(
        task=task,
        scope=scope,
        guild_id=guild_id,
        actor_id=actor_id,
        channel_id=channel_id,
        correlation_id=correlation_id,
        source=source,
    )
    return BuiltContext(request_context=ctx, correlation_id=correlation_id)


def member_scope(author: Any, guild: Any) -> AIScope:
    """Use one Discord scope for tool access and private answer level eligibility."""
    # Platform owner — the single configured operator, recognized by verified
    # Discord user id (never message text, so it cannot be spoofed). Checked
    # FIRST so the owner outranks even guild ownership; this is what makes the
    # owner-gated diagnostics_health_snapshot tool reachable (D1). Mirrors the
    # id-gated owner seams in ai_tools.get_user_standing / bot_knowledge_service;
    # the deterministic !platform health surface uses bot.is_owner separately.
    from config import is_platform_owner

    author_id = getattr(author, "id", None)
    if is_platform_owner(author_id):
        return AIScope.PLATFORM_OWNER
    if (
        guild is not None
        and author is not None
        and getattr(guild, "owner_id", None) == getattr(author, "id", None)
    ):
        return AIScope.SERVER_OWNER
    perms = getattr(author, "guild_permissions", None)
    if perms is None:
        return AIScope.USER
    if getattr(perms, "administrator", False) or getattr(perms, "manage_guild", False):
        return AIScope.ADMIN
    if (
        getattr(perms, "manage_messages", False)
        or getattr(perms, "kick_members", False)
        or getattr(perms, "ban_members", False)
        or getattr(perms, "moderate_members", False)
    ):
        return AIScope.MODERATOR
    return AIScope.USER


__all__ = ["BuiltContext", "build", "member_scope"]
