"""Commands that a switched-off channel does not stop (owner, 2026-12-25).

An owner keeps commands out of a channel so that it stays readable. Two kinds do not
spoil that and therefore work in every channel:

* **staff commands**, for members who may use them: a warning is given where the trouble is;
* **private answers**: slash commands whose answer only the member sees.

What is switched off for the *whole server* stays off for both. Every command keeps its
own permission checks; this module only answers "does the place matter?".

A private menu can still start something everybody sees, such as a challenge. The few
places that do so ask :func:`public_refusal` first.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Literal

import discord

from core.runtime import command_access
from core.runtime.command_descriptions import permissions_asked, tier_of_command
from core.runtime.permission_checks import member_has_perms_or_owner
from governance import (
    GovernanceContext,
    get_visible_subsystems,
    resolve_member_tier,
)
from services import command_routing
from utils.subsystem_registry import SUBSYSTEMS
from utils.visibility_rules import is_tier_sufficient

Reach = Literal["staff", "private"]

#: Slash commands that always answer privately.
PRIVATE = frozenset(
    {
        "adventure",
        "btd6menu",
        "economy",
        "games",
        "guide",
        "help",
        "karma",
        "myprofile",
        "pm",
        "posts",
        "quiz",
        "whatsnew",
    },
)

#: Slash commands that answer for everybody, and privately where commands are off.
PRIVATE_WHERE_OFF = frozenset({"leaderboard", "profile", "roll"})


async def _may_as_staff(command: Any, member: Any) -> bool:
    """Whether this is a staff command and *member* is staff enough for it."""
    guild = getattr(member, "guild", None)
    if guild is None:
        return False
    feature = command_routing.feature_of_command(command)
    meta = SUBSYSTEMS.get(feature or "") or {}
    tier = str(meta.get("visibility_tier", "user"))
    if not is_tier_sufficient(tier_of_command(command, tier), "staff"):
        return False
    asked, needed = permissions_asked(command)
    if not all(member_has_perms_or_owner(member, **perms) for perms in asked):
        return False
    needed = needed if is_tier_sufficient(needed, tier) else tier
    if needed == "user":
        return True
    context = GovernanceContext(
        guild_id=guild.id,
        member=member,
        role_ids={role.id for role in getattr(member, "roles", ())},
    )
    return is_tier_sufficient(await resolve_member_tier(context), needed)


async def reach_of(command: Any, member: Any, *, slash: bool) -> Reach | None:
    """Why *command* works in every channel for *member*; ``None`` when it does not."""
    if command is None:
        return None
    if slash:
        name = str(getattr(command, "qualified_name", ""))
        if name in PRIVATE or name in PRIVATE_WHERE_OFF:
            return "private"
    return "staff" if await _may_as_staff(command, member) else None


def answers_privately(interaction: Any) -> bool:
    """Whether a command that is normally public must answer only this member."""
    extras = getattr(interaction, "extras", None)
    return isinstance(extras, dict) and extras.get("answer_privately") is True


async def _hidden_here(feature: str, guild: Any, channel: Any, member: Any) -> bool:
    """Whether the older channel panel (governance visibility) switched *feature* off."""
    if feature not in SUBSYSTEMS:
        return False
    where = GovernanceContext.from_ctx(
        SimpleNamespace(guild=guild, channel=channel, author=member),
    )
    return feature not in await get_visible_subsystems(where)


async def public_refusal(feature: str, channel: Any, member: Any) -> str | None:
    """Why *feature* may not post for everybody in *channel*, in words."""
    guild = getattr(channel, "guild", None)
    if not isinstance(guild, discord.Guild):
        return None
    decision = await command_access.resolve_command_access(
        command_access.CommandAccessContext(
            guild_id=guild.id,
            channel_id=channel.id,
            user_id=getattr(member, "id", None),
            command_name=None,
            invocation_type="slash",
            is_guild_operator=False,
            is_bot_owner=False,
            is_dm=False,
        ),
    )
    refusal = (
        await command_routing.feature_refusal(feature, channel, member)
        if decision.allowed
        else decision.feedback
    )
    if refusal is None and await _hidden_here(feature, guild, channel, member):
        refusal = "This is switched off in this channel."
    if refusal is None:
        return None
    return f"Everybody would see this. {refusal}"


__all__ = [
    "PRIVATE",
    "PRIVATE_WHERE_OFF",
    "Reach",
    "answers_privately",
    "public_refusal",
    "reach_of",
]
