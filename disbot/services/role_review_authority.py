"""Fresh Discord authority for decisions affecting member access."""

from __future__ import annotations

import discord


def may_review_access(
    guild: discord.Guild, actor: discord.Member, actor_id: int
) -> bool:
    """Use a freshly fetched actor. Bot configuration authority alone cannot grant access."""
    return (
        actor.id == actor_id
        and actor.guild is guild
        and actor.guild_permissions.administrator
        and actor.joined_at is not None
        and not actor.is_timed_out()
    )
