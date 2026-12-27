"""The start for new members: choose a character, get a role, see the server.

The one writer of ``adventurer_start``, ``adventurer_start_channels`` and
``adventurers``, and of the channel permissions behind them. Off until staff set it
up and confirm a preview (:mod:`services.adventurer_start_plan`).

Three rules keep people from being locked out:

* **Nothing unseen is written.** The preview is worked out again right before
  writing; when the server changed in between, nothing happens.
* **Let in before letting out.** Members get the role first, then the start message
  goes up, then the channels change, the role before @everyone in each.
* **No copy, no change.** A channel's permissions are saved before the first write
  and forgotten only after they are back.

Design: ``docs/planning/superbot-server-plan-2026-12-25.md``.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any

import discord

from core.runtime import resources
from services import (
    adventurer_start_plan as planning,
)
from services import (
    character_service,
    proof_session,
    role_automation,
)
from services.adventurer_start_plan import ChannelChange, Preview, Saved, Start
from services.audit_events import emit_audit_action
from utils import role_feasibility
from utils.characters import CHARACTERS
from utils.db import adventurer_start as db

logger = logging.getLogger("bot.services.adventurer_start")

ROLE_REASON = "Chose a character at the start"
HERE_REASON = "Was here before the start for new members"
_AUDIT_REASON = "Start for new members"

# A role that everybody can get with one press must not carry any of these.
_STAFF_RIGHTS = (
    "administrator",
    "manage_guild",
    "manage_roles",
    "manage_channels",
    "manage_messages",
    "manage_webhooks",
    "manage_threads",
    "manage_nicknames",
    "manage_events",
    "kick_members",
    "ban_members",
    "moderate_members",
    "mention_everyone",
    "view_audit_log",
    "mute_members",
    "deafen_members",
    "move_members",
)

Post = Callable[[discord.TextChannel], Awaitable[discord.Message]]
Progress = Callable[[str], Awaitable[None]]

_locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


# ------------------------------------------------------------------ what is chosen


async def load(guild_id: int) -> Start:
    row = await db.get(guild_id)
    if row is None:
        return Start(guild_id)
    return Start(
        **{
            **row,
            "visible_ids": tuple(row["visible_ids"]),
            "open_ids": tuple(row["open_ids"]),
        },
    )


async def _saved(guild_id: int) -> list[Saved]:
    return [
        Saved(
            channel_id=row["channel_id"],
            overwrites=tuple(row["overwrites"]),
            written={int(k): bool(v) for k, v in row["written"].items()},
            done=row["done"],
        )
        for row in await db.saved_channels(guild_id)
    ]


async def changed_count(guild_id: int) -> int:
    """How many channels hold permissions written by the start."""
    return len(await db.saved_channels(guild_id))


async def choose_start_channel(guild_id: int, channel_id: int) -> None:
    await db.save_choice(guild_id, "start_channel_id", channel_id)


async def choose_role(guild_id: int, role_id: int) -> str | None:
    """Store the role, or say why it can't change now."""
    async with _locks[guild_id]:
        start = await load(guild_id)
        if start.role_id != role_id and (
            start.is_on or await db.saved_channels(guild_id)
        ):
            return "The start uses its role now. Undo it first, then choose another."
        await db.save_choice(guild_id, "role_id", role_id)
    return None


async def choose_visible(guild_id: int, ids: list[int]) -> None:
    await db.save_choice(guild_id, "visible_ids", ids)


async def choose_open(guild_id: int, ids: list[int]) -> None:
    await db.save_choice(guild_id, "open_ids", ids)


async def choose_everything_else(guild: discord.Guild) -> int:
    """Open after choosing: all that newcomers see now, except what stays."""
    start = await load(guild.id)
    # What the start closed already belongs to it, though newcomers don't see it now.
    closed = [s.channel_id for s in await _saved(guild.id)]
    seen = planning.all_newcomers_see(start, guild, await guild.fetch_channels())
    ids = list(dict.fromkeys([*closed, *seen]))
    await choose_open(guild.id, ids)
    return len(ids)


# ------------------------------------------------------------------ looking ahead


async def preview(guild: discord.Guild, actor: Any | None = None) -> Preview:
    """What would change now, and everything that is wrong."""
    if not guild.chunked:
        await guild.chunk()
    from services import welcome_config

    channels = await guild.fetch_channels()  # Discord's own answer, not the cache
    start = await load(guild.id)
    welcome = await welcome_config.load_policy(guild.id)
    entry_role = (
        resources.resolve_role(guild, role_id=welcome.entry_role_id)
        if welcome.assigns_entry_role and welcome.entry_role_id
        else None
    )
    found = planning.plan(
        guild,
        channels,
        start,
        await _saved(guild.id),
        entry_role=entry_role,
        welcome_channel_id=welcome.channel_id if welcome.greet_on_join else None,
    )
    problems = [
        *await _role_problems(guild, start, entry_role, actor),
        *_start_channel_problems(guild, channels, start, found),
        *_channel_problems(guild, channels, found),
    ]
    return replace(found, problems=tuple(problems))


async def _role_problems(
    guild: discord.Guild,
    start: Start,
    entry_role: discord.Role | None,
    actor: Any | None,
) -> list[str]:
    if start.role_id is None:
        return ["Choose the role that adventurers get."]
    role = resources.resolve_role(guild, role_id=start.role_id)
    if role is None:
        return ["The chosen role no longer exists. Choose another one."]
    problems = []
    verdict = role_feasibility.evaluate_role(role, bot_member=guild.me, actor=actor)
    if not verdict.ok:
        problems.append(
            f"I can't use {role.mention}: {verdict.reason}. "
            f"{role_feasibility.remedy_for(verdict.code)}",
        )
    rights = [name for name in _STAFF_RIGHTS if getattr(role.permissions, name)]
    if rights:
        names = ", ".join(r.replace("_", " ") for r in rights)
        problems.append(
            f"{role.mention} gives staff rights ({names}), and every newcomer would "
            "get it. Choose a role without them.",
        )
    if entry_role is not None and entry_role.id == role.id:
        problems.append(
            f"{role.mention} is also the entry role of the welcome messages, so "
            "everybody would have it before choosing. Use two roles.",
        )
    if await role_automation.stored_threshold(guild.id, role):
        problems.append(
            f"{role.mention} is also a role for time or level, which may take it "
            "away again. Choose another role.",
        )
    return problems


def _start_channel_problems(
    guild: discord.Guild,
    channels: Any,
    start: Start,
    found: Preview,
) -> list[str]:
    channel = next((c for c in channels if c.id == start.start_channel_id), None)
    if start.start_channel_id is None:
        return ["Choose the channel for the start message."]
    if channel is None:
        return ["The start channel no longer exists. Choose another one."]
    problems = []
    mine = channel.permissions_for(guild.me)
    if missing := [
        label
        for name, label in (
            ("view_channel", "View Channel"),
            ("send_messages", "Send Messages"),
            ("embed_links", "Embed Links"),
        )
        if not getattr(mine, name)
    ]:
        problems.append(f"I need {' and '.join(missing)} in {channel.mention}.")
    if found.role_id and channel.id not in found.newcomer_sees:
        problems.append(f"Newcomers can't see {channel.mention}. Open it to everyone.")
    elif not channel.permissions_for(guild.default_role).read_message_history:
        problems.append(
            f"Newcomers can't read earlier messages in {channel.mention}, so they "
            "would not see the button. Allow Read Message History there.",
        )
    return problems


def _channel_problems(
    guild: discord.Guild,
    channels: Any,
    found: Preview,
) -> list[str]:
    changing = {c.channel_id for c in found.changes if c.views}
    locked = []
    for channel in channels:
        if channel.id in changing:
            mine = channel.permissions_for(guild.me)
            if not (mine.view_channel and mine.manage_roles):
                locked.append(channel.mention)
    if not locked:
        return []
    return [
        "I may not change permissions in "
        + " ".join(locked)
        + ". Give me View Channel and Manage Permissions there, or take them off the "
        "list.",
    ]


async def preview_undo(guild: discord.Guild) -> Preview:
    """What :func:`undo` would put back, and what it leaves alone."""
    channels = await guild.fetch_channels()
    found = planning.plan_undo(guild, channels, await _saved(guild.id))
    return replace(found, problems=tuple(_channel_problems(guild, channels, found)))


# ------------------------------------------------------------------ changing


@dataclass(frozen=True)
class Outcome:
    """What a confirm did. ``again`` asks staff to look at a new preview first."""

    ok: bool
    message: str
    again: bool = False


_CHANGED = Outcome(
    False,
    "Something on the server changed since this preview, so I did nothing. "
    "Look at it again.",
    again=True,
)


async def apply(
    guild: discord.Guild,
    actor: Any,
    seen: Preview,
    *,
    give_role: bool,
    post: Post,
    progress: Progress | None = None,
) -> Outcome:
    """Do what the preview *seen* showed. *post* puts the start message up."""
    async with _locks[guild.id]:
        now = await preview(guild, actor)
        if not now.same_changes(seen) or (
            not give_role and not now.losing <= seen.losing
        ):
            return _CHANGED
        if now.problems:
            return Outcome(False, "\n".join(now.problems), again=True)
        start = await load(guild.id)
        role = resources.resolve_role(guild, role_id=start.role_id)
        if role is None or start.start_channel_id is None:
            return _CHANGED
        given = 0
        if give_role and now.losing:
            given, wrong = await _give_everybody(
                guild, role, now.losing, actor, progress
            )
            if wrong:
                return Outcome(
                    False,
                    f"{wrong} No channel was changed. {given} members have the role "
                    "already; try again and I go on with the rest.",
                )
        try:
            message = await _post_message(guild, start, post)
        except discord.HTTPException as exc:
            logger.warning("adventurer start: could not post in %s: %s", guild.id, exc)
            return Outcome(
                False,
                f"I could not post in <#{start.start_channel_id}>, so no channel was "
                "changed. Check my permissions there and try again.",
            )
        await db.set_on(guild.id, True, (message.channel.id, message.id))
        failed = await _write_all(guild, now.changes, progress)
        for channel_id in (*now.by_hand, *now.gone):
            await db.forget_channel(guild.id, channel_id)
        await _audit(guild, actor, "start_on", len(now.changes) - len(failed))
        text = f"✅ The start is on. The button is here: {message.jump_url}"
        if given:
            text += f"\n{given} members got {role.mention}."
        if failed:
            text = (
                f"⚠️ The start is on, but Discord refused {_mentions(failed)}. The "
                "other channels are done. Try again, or undo everything."
            )
        return Outcome(not failed, text)


async def undo(
    guild: discord.Guild,
    actor: Any,
    seen: Preview,
    *,
    progress: Progress | None = None,
) -> Outcome:
    """Put the channels back, take the start message away and switch the start off."""
    async with _locks[guild.id]:
        now = await preview_undo(guild)
        if (now.changes, now.by_hand) != (seen.changes, seen.by_hand):
            return _CHANGED
        failed = await _write_all(guild, now.changes, progress)
        for channel_id in (*now.by_hand, *now.gone):
            await db.forget_channel(guild.id, channel_id)
        await _audit(guild, actor, "start_undone", len(now.changes) - len(failed))
        if failed:
            return Outcome(
                False,
                f"⚠️ Discord refused {_mentions(failed)}. The other channels are back "
                "as they were. The start stays on so that newcomers still get in; "
                "check my permissions there and undo again.",
            )
        start = await load(guild.id)
        await _remove_message(guild, start)
        await db.set_on(guild.id, False, None)
        return Outcome(
            True,
            "✅ Undone. The channels are back as they were and the start is off. "
            "Members keep the role; it opens nothing now.",
        )


async def _give_everybody(
    guild: discord.Guild,
    role: discord.Role,
    member_ids: frozenset[int],
    actor: Any,
    progress: Progress | None,
) -> tuple[int, str]:
    """Give *role* to these members; how many got it, and what went wrong."""
    members = [
        m
        for m in resources.resolve_members(guild, member_ids).values()
        if role not in m.roles
    ]
    given = 0
    for i in range(0, len(members), 10):
        result = await role_automation.apply(
            guild,
            [
                role_automation.plan_role(m, role, HERE_REASON)
                for m in members[i : i + 10]
            ],
            actor_id=actor.id,
            actor_type="user",
        )
        given += result.succeeded
        # Somebody who left in the meantime has nothing to lose here.
        away = (role_automation.MEMBER_NOT_CACHED, role_automation.NOT_FOUND)
        if real := [f for f in result.failures if f.code not in away]:
            why = role_automation.summarize_failures(
                role_automation.ApplyResult(failures=tuple(real)),
            )
            return given, f"Not everybody could get the role ({why})."
        if progress:
            await progress(f"⏳ Giving the role: {given} of {len(members)}")
    return given, ""


async def _post_message(
    guild: discord.Guild,
    start: Start,
    post: Post,
) -> discord.Message:
    """The start message: the one that is there, or a new one."""
    old = await _old_message(guild, start)
    if old is not None and old.channel.id == start.start_channel_id:
        return old
    channel = resources.resolve_channel(guild, channel_id=start.start_channel_id)
    message = await post(channel)
    if old is not None:
        await _remove_message(guild, start)
    return message


async def _old_message(guild: discord.Guild, start: Start) -> discord.Message | None:
    channel = (
        resources.resolve_channel(guild, channel_id=start.message_channel_id)
        if start.message_channel_id
        else None
    )
    if channel is None or start.message_id is None:
        return None
    try:
        return await channel.fetch_message(start.message_id)
    except discord.HTTPException:
        return None


async def _remove_message(guild: discord.Guild, start: Start) -> None:
    message = await _old_message(guild, start)
    if message is not None:
        try:
            await message.delete()
        except discord.HTTPException as exc:
            # Its button says that the start is closed, so it does no harm.
            logger.warning("adventurer start: message stays in %s: %s", guild.id, exc)


async def _write_all(
    guild: discord.Guild,
    changes: tuple[ChannelChange, ...],
    progress: Progress | None,
) -> list[int]:
    """Write every change; the ids of the channels that Discord refused."""
    fresh = {c.id: c for c in await guild.fetch_channels()}
    failed = []
    for number, change in enumerate(changes, 1):
        channel = fresh.get(change.channel_id)
        if channel is None:
            continue  # deleted a moment ago
        try:
            await _write(guild, channel, change)
        except discord.HTTPException as exc:
            logger.warning(
                "adventurer start: channel %s in %s refused: %s",
                change.channel_id,
                guild.id,
                exc,
            )
            failed.append(change.channel_id)
        if progress and number % 5 == 0:
            await progress(f"⏳ Channels: {number} of {len(changes)}")
    return failed


async def _write(guild: discord.Guild, channel: Any, change: ChannelChange) -> None:
    kept: Saved | None = None
    if change.restores:
        kept = next(
            (s for s in await _saved(guild.id) if s.channel_id == channel.id), None
        )
        # Half back is not a change by hand: a next try must see the difference.
        await db.set_done(guild.id, channel.id, False)
    else:
        await db.save_channel(
            guild.id,
            channel.id,
            list(proof_session.capture(channel).overwrites),
            {str(target): bool(view) for target, view in change.views},
        )
    for target_id, view in change.views:
        target = (
            guild.me
            if target_id == guild.me.id
            else resources.resolve_role(guild, role_id=target_id)
        )
        if target is None:
            continue  # the role was deleted a moment ago
        overwrite = channel.overwrites_for(target)
        overwrite.view_channel = view
        # An entry that says nothing goes, unless it was there before.
        empty = overwrite.is_empty() and not (kept and kept.had(target_id))
        await channel.set_permissions(
            target,
            overwrite=None if empty else overwrite,
            reason=_AUDIT_REASON,
        )
    if change.restores:
        await db.forget_channel(guild.id, channel.id)
    else:
        await db.set_done(guild.id, channel.id, True)


async def _audit(guild: discord.Guild, actor: Any, what: str, channels: int) -> None:
    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="welcome",
        mutation_type=what,
        target="start for new members",
        scope="guild",
        guild_id=guild.id,
        prev_value=None,
        new_value=f"{channels} channels",
        actor_id=actor.id,
        actor_type="user",
        occurred_at=discord.utils.utcnow(),
    )


def _mentions(ids: list[int]) -> str:
    return " ".join(f"<#{i}>" for i in ids)


# ------------------------------------------------------------------ the newcomer


CLOSED = "The start isn't open in this server right now."
_NO_ROLE = (
    "Your choice is saved, but I could not give you the role that opens the server. "
    "Tell the staff; when it is fixed, press **Begin your adventure** again."
)


async def welcome_back(member: discord.Member) -> str | None:
    """For somebody who chose before: their role again, and who they are.

    ``None`` when they still have to choose.
    """
    if not await db.is_adventurer(member.guild.id, member.id):
        return None
    character = (await character_service.sheet(member.guild.id, member.id)).character
    text = f"You are the {character.emoji} **{character.label}** already."
    return await _open_server(member, text)


async def begin(
    member: discord.Member, key: str, *, seen: int
) -> character_service.Choice:
    """Choose *key* at the start and get the role; staying who you are is free."""
    guild_id = member.guild.id
    if not (await load(guild_id)).is_on:
        return character_service.Choice(False, CLOSED)
    if key != (await character_service.sheet(guild_id, member.id)).character.key:
        chosen = await character_service.choose(guild_id, member.id, key, seen=seen)
        if not chosen.ok:
            return chosen
    await db.add_adventurer(guild_id, member.id)
    character = CHARACTERS[key]
    text = (
        f"You are the {character.emoji} **{character.label}**. Your adventure begins!"
    )
    return character_service.Choice(True, await _open_server(member, text))


async def _open_server(member: discord.Member, text: str) -> str:
    if not await _give_role(member, ROLE_REASON):
        return f"{text}\n\n{_NO_ROLE}"
    opened = [
        c
        for row in await db.saved_channels(member.guild.id)
        if (c := resources.resolve_channel(member.guild, channel_id=row["channel_id"]))
        is not None
    ]
    if not opened:
        return text
    opened.sort(key=lambda c: c.position)
    more = " and more" if len(opened) > 8 else ""
    return f"{text}\n\nOpen to you now: {_mentions([c.id for c in opened[:8]])}{more}"


async def _give_role(member: discord.Member, reason: str) -> bool:
    role_id = (await load(member.guild.id)).role_id
    role = resources.resolve_role(member.guild, role_id=role_id) if role_id else None
    if role is None:
        return False
    if role in member.roles:
        return True
    result = await role_automation.give_role(member, role, reason)
    return result.succeeded == 1


async def handle_member_join(member: discord.Member) -> None:
    """Somebody who chose before and comes back gets the role again. Never raises."""
    try:
        if (await load(member.guild.id)).is_on and await db.is_adventurer(
            member.guild.id, member.id
        ):
            await _give_role(member, "Came back after choosing a character")
    except Exception:  # noqa: BLE001 - a fault here must not stop the join
        logger.exception("adventurer start: join failed in guild=%s", member.guild.id)


__all__ = [
    "CLOSED",
    "Outcome",
    "apply",
    "begin",
    "changed_count",
    "choose_everything_else",
    "choose_open",
    "choose_role",
    "choose_start_channel",
    "choose_visible",
    "handle_member_join",
    "load",
    "preview",
    "preview_undo",
    "undo",
    "welcome_back",
]
