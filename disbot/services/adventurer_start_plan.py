"""What the start for new members would change, worked out before anything happens.

Pure: it reads channels, roles and members and returns a :class:`Preview`. The
writer is :mod:`services.adventurer_start`, which works the preview out again right
before it writes and refuses when the two differ.

Only *View Channel* is ever planned, for three targets: @everyone, the chosen role
and the bot itself.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import discord

from core.runtime import resources

Views = dict[int, bool | None]  # target id -> View Channel: on, off or not set


@dataclass(frozen=True)
class Start:
    """What staff chose for one server, and whether it is on."""

    guild_id: int
    start_channel_id: int | None = None
    role_id: int | None = None
    visible_ids: tuple[int, ...] = ()
    open_ids: tuple[int, ...] = ()
    is_on: bool = False
    message_channel_id: int | None = None
    message_id: int | None = None


@dataclass(frozen=True)
class Saved:
    """A changed channel: its permissions from before, and what was written since."""

    channel_id: int
    overwrites: tuple[Mapping[str, Any], ...]
    written: Mapping[int, bool]
    done: bool

    def earlier(self, target_id: int) -> bool | None:
        """The target's View Channel before the first change."""
        view = discord.Permissions(view_channel=True).value
        for one in self.overwrites:
            if one["id"] == target_id:
                if one["allow"] & view:
                    return True
                return False if one["deny"] & view else None
        return None

    def had(self, target_id: int) -> bool:
        return any(one["id"] == target_id for one in self.overwrites)


@dataclass(frozen=True)
class ChannelChange:
    """One channel, and what View Channel becomes per target, in writing order."""

    channel_id: int
    name: str
    views: tuple[tuple[int, bool | None], ...]
    restores: bool = False


@dataclass(frozen=True)
class Preview:
    changes: tuple[ChannelChange, ...] = ()
    problems: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    newcomer_sees: tuple[int, ...] = ()
    losing: frozenset[int] = frozenset()  # members who would lose a channel
    losing_bots: int = 0
    gaining: int = 0
    by_hand: tuple[int, ...] = ()  # undo: changed by staff since, left alone
    gone: tuple[int, ...] = ()  # undo: the channel no longer exists
    role_id: int | None = None
    start_channel_id: int | None = None
    is_on: bool = field(default=False, compare=False)

    def same_changes(self, other: Preview) -> bool:
        return (self.changes, self.role_id, self.start_channel_id) == (
            other.changes,
            other.role_id,
            other.start_channel_id,
        )


def views_of(channel: Any) -> Views:
    return {target.id: ow.view_channel for target, ow in channel.overwrites.items()}


def sees(views: Views, roles: Iterable[Any], member_id: int, everyone_id: int) -> bool:
    """Whether somebody with *roles* sees a channel, by Discord's own order.

    @everyone first, then all their roles together (one yes wins), then themselves.
    """
    roles = list(roles)
    if any(r.permissions.administrator for r in roles):
        return True
    allowed = any(r.permissions.view_channel for r in roles)
    if (everyone := views.get(everyone_id)) is not None:
        allowed = everyone
    by_role = {views.get(r.id) for r in roles if r.id != everyone_id}
    if True in by_role:
        allowed = True
    elif False in by_role:
        allowed = False
    own = views.get(member_id)
    return allowed if own is None else own


def expand(ids: Iterable[int], channels: Sequence[Any]) -> set[int]:
    """The channels meant by *ids*: a category stands for the channels in it."""
    wanted = set(ids)
    return {
        c.id
        for c in channels
        if not isinstance(c, discord.CategoryChannel)
        and (c.id in wanted or c.category_id in wanted)
    }


def opens(start: Start, channels: Sequence[Any]) -> set[int]:
    """What opens after choosing: never the start or a channel that stays visible."""
    chosen = expand(start.open_ids, channels)
    return chosen - expand(start.visible_ids, channels) - {start.start_channel_id}


def all_newcomers_see(start: Start, guild: Any, channels: Sequence[Any]) -> list[int]:
    """Everything @everyone sees now, without the start and what stays visible."""
    keep = expand(start.visible_ids, channels) | {start.start_channel_id}
    everyone = guild.default_role
    return [
        c.id
        for c in channels
        if not isinstance(c, discord.CategoryChannel)
        and c.id not in keep
        and sees(views_of(c), [everyone], 0, everyone.id)
    ]


def _opening(channel: Any, guild: Any, role_id: int) -> ChannelChange | None:
    everyone_id, me = guild.default_role.id, guild.me
    now = views_of(channel)
    # Who is let in comes before who is let out: nobody is locked out in between.
    wanted: list[tuple[int, bool | None]] = [(role_id, True), (everyone_id, False)]
    after = now | dict(wanted)
    if not sees(after, me.roles, me.id, everyone_id):
        wanted.insert(0, (me.id, True))
    views = tuple((t, view) for t, view in wanted if now.get(t) is not view)
    return ChannelChange(channel.id, channel.name, views) if views else None


def _restoring(channel: Any, guild: Any, saved: Saved) -> ChannelChange | None:
    """How to put a channel back; ``None`` when staff changed it by hand since."""
    now = views_of(channel)
    everyone_id = guild.default_role.id
    there = [
        t
        for t in saved.written
        if t in (everyone_id, guild.me.id)
        or resources.resolve_role(guild, role_id=t) is not None
    ]
    ours = [t for t in there if now.get(t) is saved.written[t]]
    if saved.done and len(ours) < len(there):
        return None
    ours.sort(key=lambda t: t != everyone_id)  # @everyone back in first
    views = tuple((t, saved.earlier(t)) for t in ours)
    return ChannelChange(channel.id, channel.name, views, restores=True)


def plan_undo(guild: Any, channels: Sequence[Any], saved: Sequence[Saved]) -> Preview:
    """Everything back as it was, except what staff changed by hand since."""
    by_id = {c.id: c for c in channels}
    changes, by_hand, gone = [], [], []
    for one in saved:
        channel = by_id.get(one.channel_id)
        if channel is None:
            gone.append(one.channel_id)
        elif (change := _restoring(channel, guild, one)) is None:
            by_hand.append(one.channel_id)
        else:
            changes.append(change)
    return Preview(
        changes=tuple(changes),
        by_hand=tuple(by_hand),
        gone=tuple(gone),
    )


def plan(
    guild: Any,
    channels: Sequence[Any],
    start: Start,
    saved: Sequence[Saved],
    *,
    entry_role: Any | None = None,
    welcome_channel_id: int | None = None,
) -> Preview:
    """The change from how the server is now to what staff chose."""
    if start.role_id is None:
        return Preview(start_channel_id=start.start_channel_id, is_on=start.is_on)
    wanted = opens(start, channels)
    changes = [
        change
        for c in channels
        if c.id in wanted and (change := _opening(c, guild, start.role_id))
    ]
    back = plan_undo(guild, channels, [s for s in saved if s.channel_id not in wanted])
    every = tuple(changes) + back.changes
    after = {
        c.id: views_of(c)
        | dict(next((x.views for x in every if x.channel_id == c.id), ()))
        for c in channels
        if not isinstance(c, discord.CategoryChannel)
    }
    everyone = guild.default_role
    losing, gaining = _who_changes(guild, channels, after, changes, start.role_id)
    newcomer = [everyone] + ([entry_role] if entry_role is not None else [])
    visible = tuple(
        cid for cid, views in after.items() if sees(views, newcomer, 0, everyone.id)
    )
    return Preview(
        changes=every,
        notes=tuple(
            _notes(guild, start, channels, wanted, visible, welcome_channel_id)
        ),
        newcomer_sees=visible,
        losing=frozenset(m.id for m in losing),
        losing_bots=sum(1 for m in losing if m.bot),
        gaining=gaining,
        by_hand=back.by_hand,
        gone=back.gone,
        role_id=start.role_id,
        start_channel_id=start.start_channel_id,
        is_on=start.is_on,
    )


def _who_changes(
    guild: Any,
    channels: Sequence[Any],
    after: Mapping[int, Views],
    changes: Sequence[ChannelChange],
    role_id: int,
) -> tuple[list[Any], int]:
    """Members without the role who lose a channel, and how many gain one."""
    everyone_id = guild.default_role.id
    now = {c.id: views_of(c) for c in channels}
    changed = [c.channel_id for c in changes]
    losing, gaining = [], 0
    for member in guild.members:
        if member.id in (guild.owner_id, guild.me.id):
            continue
        saw = [sees(now[c], member.roles, member.id, everyone_id) for c in changed]
        will = [sees(after[c], member.roles, member.id, everyone_id) for c in changed]
        if any(a and not b for a, b in zip(saw, will, strict=True)):
            losing.append(member)
        gaining += any(b and not a for a, b in zip(saw, will, strict=True))
    return losing, gaining


def _mentions(ids: Iterable[int]) -> str:
    return " ".join(f"<#{i}>" for i in ids)


def _notes(
    guild: Any,
    start: Start,
    channels: Sequence[Any],
    wanted: set[int],
    visible: tuple[int, ...],
    welcome_channel_id: int | None,
) -> list[str]:
    """What is allowed but probably not meant."""
    notes = []
    everyone = guild.default_role
    stay = expand(start.visible_ids, channels)
    if hidden := sorted(stay - set(visible)):
        notes.append(
            f"Newcomers can't see {_mentions(hidden)} now, and I don't change that. "
            "Open it yourself if it should stay visible."
        )
    if still := sorted(wanted & set(visible)):
        notes.append(
            f"Newcomers would still see {_mentions(still)}, because the entry role "
            "of the welcome messages opens it."
        )
    private = [
        c.id
        for c in channels
        if c.id in wanted
        and not sees(views_of(c), [everyone], 0, everyone.id)
        and views_of(c).get(start.role_id or 0) is not True
    ]
    if private:
        notes.append(
            f"{_mentions(private)} is private now. Every adventurer would see it."
        )
    if welcome_channel_id in wanted - set(visible):
        notes.append(
            f"The welcome messages are posted in <#{welcome_channel_id}>, where a "
            "newcomer would not see them."
        )
    rules = getattr(guild, "rules_channel", None)
    if rules is not None and rules.id in wanted - set(visible):
        notes.append(f"{rules.mention} is this server's rules channel.")
    return notes


__all__ = [
    "ChannelChange",
    "Preview",
    "Saved",
    "Start",
    "all_newcomers_see",
    "expand",
    "opens",
    "plan",
    "plan_undo",
    "sees",
    "views_of",
]
