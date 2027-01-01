"""Read normal-mode reactions for the dormant independent grant coordinator.

Use with submit_event/recover_event only after authenticating the sealed
event. A raw callback cannot supply the event or the binding generation.
Verify and exclusive modes require different lifetimes or sibling plans.
No routing, event storage, activation or role writer is installed here.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

import discord

from services.role_grant_events import EventRead, GrantEvent, _evidence
from services.role_grant_policy import HOLDER, Action, Delta, Evidence, Kind


@dataclass(frozen=True)
class ReactionBinding:
    """Independent live observation for a durable event ID.

    The reader must compare the original membership, enrollment, binding
    generation and configuration revision against current state. Authorization
    includes the feature switch, hierarchy, role eligibility and actor. Never
    substitute a lookup by emoji name or a legacy binding without generation.
    """

    original: GrantEvent
    channel_id: int
    mode: str
    authorized: bool
    held: bool


def _matches(reaction: discord.Reaction, key: str) -> bool:
    emoji = reaction.emoji
    if isinstance(emoji, str):
        return not key.startswith("custom/") and key == emoji
    return type(emoji.id) is int and key == f"custom/{emoji.id}"


async def _present(reaction: discord.Reaction, member: int) -> bool | None:
    """Check both Discord reaction types without walking the whole member list.

    Discord orders users by snowflake. Ask for the first ID strictly after
    the immediate predecessor, never assume that the first reactor is ours.
    A burst can retain access after a normal reaction disappears and vice versa.
    """
    for kind in (discord.ReactionType.normal, discord.ReactionType.burst):
        users = reaction.users(after=discord.Object(id=member - 1), limit=1, type=kind)
        async for user in users:
            if type(user.id) is not int or not member <= user.id < 2**63:
                return None
            if user.id == member:
                return True
    return False


@dataclass(frozen=True)
class ReactionPort:
    """Supply fresh evidence to the shared coordinator, never dispatch on read.

    fetch must retrieve the message over HTTP by channel and message ID.
    send is the terminal authorized writer, called only by the coordinator
    after the last pending check. It must not queue or retry the operation.
    """

    original: GrantEvent
    channel_id: int
    load: Callable[[UUID], Awaitable[ReactionBinding | None]]
    fetch: Callable[[int, int], Awaitable[discord.Message]]
    send: Callable[[Evidence, Delta], Awaitable[bool]]

    def _valid(self, current: ReactionBinding | None) -> bool:
        return (
            type(current) is ReactionBinding
            and type(current.channel_id) is int
            and current.channel_id == self.channel_id
            and current.mode == "normal"
            and current.authorized is True
            and type(current.held) is bool
            and _evidence(current.original) == _evidence(self.original)
        )

    async def read(self, event: UUID) -> EventRead | None:
        original = self.original
        if (
            _evidence(original) is None
            or original.kind is not Kind.REACTION
            or event != original.event
            or original.message_id is None
            or original.emoji is None
            or type(self.channel_id) is not int
            or not 0 < self.channel_id < 2**63
        ):
            return None
        before = await self.load(event)
        if before is None or not self._valid(before):
            return None
        target = original.target
        try:
            message = await self.fetch(self.channel_id, original.message_id)
            if (
                message.guild is None
                or message.guild.id != target.guild_id
                or message.channel.id != self.channel_id
                or message.id != original.message_id
            ):
                return None
            matches = [r for r in message.reactions if _matches(r, original.emoji)]
            # A missing seeded emoji could mean staff cleared all reactions.
            # It is never proof of a member's decision to give up access.
            if len(matches) != 1 or matches[0].message is not message:
                return None
            present = await _present(matches[0], target.member_id)
        except (discord.HTTPException, OSError):
            return None
        if present is not (original.action is Action.GRANT):
            return None
        after = await self.load(event)
        if not self._valid(after) or after != before:
            return None
        return EventRead(original, HOLDER, True, True, before.held, present)

    async def apply(self, original: Evidence, delta: Delta) -> bool:
        action = self.original.action
        if (
            self.original.kind is not Kind.REACTION
            or _evidence(self.original) != original
            or delta is not (Delta.ADD if action is Action.GRANT else Delta.REMOVE)
        ):
            return False
        return await self.send(original, delta) is True
