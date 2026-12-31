"""Channel enable / disable / mutate helpers for CountingCog (panel-driven).

The counting cog grew to the S4.6 warn-tier when these methods were added
directly to counting_cog.py, so they live here following the established
``cogs/<sub>/_helpers.py`` decomposition pattern.

All functions receive the cog instance so they share its lock, count_data,
game_logic dependency, and tasks.spawn path — none of the concurrency
contracts change.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

import discord

from cogs.counting import game_logic, handler
from cogs.counting._state import ensure_loaded
from core.runtime import resources, scope_locks, tasks

# No-argument modes panel can enable directly. ``multiples`` (factor)
# and ``custom`` (sequence) need extra input, so they stay on !start_match.
NO_ARG_MODES: frozenset[str] = frozenset(
    {
        "normal",
        "reverse",
        "skip",
        "random",
        "prime",
        "fibonacci",
        "squares",
        "cubes",
        "factorials",
    },
)


def _scope_id(channel_id: str) -> str:
    return f"counting:channel:{channel_id}"


def default_channel_config(
    mode: str,
    *,
    skip_step: int = 5,
    multiple: int | None = None,
    custom_sequence: list[int] | None = None,
) -> dict:
    """Build a fresh per-channel counting config (panel and ``!start_match``)."""
    starting_count = game_logic.starting_count(mode)
    rand_target = rand_lo = rand_hi = None
    if mode == "random":
        rand_target, rand_lo, rand_hi = game_logic.start_random_round(starting_count)
    config: dict = {
        "current_count": starting_count,
        "last_user": None,
        "taking_turns": False,
        "leaderboard": {},
        "mode": mode,
        "step": skip_step if mode in ("skip", "multiples") else 1,
        "multiple": multiple if mode == "multiples" else None,
        "custom_sequence": custom_sequence if mode == "custom" else None,
        "sequence_index": 0,
        "last_count_time": datetime.now(tz=timezone.utc).timestamp(),
        "reset_on_wrong_count": False,
        "next_expected": rand_target,
        "range_lo": rand_lo,
        "range_hi": rand_hi,
    }
    if mode == "prime":
        config["prime_numbers"] = []
    return config


async def enable_channel(cog, guild_id: str, channel_id: str, mode: str) -> bool:
    """Register an EXISTING channel as an active counting channel.

    No Discord channel is created (unlike ``!start_match``). Returns
    ``False`` if the channel is already active or ``mode`` needs arguments.
    """
    if mode not in NO_ARG_MODES:
        return False
    await ensure_loaded(cog, guild_id)
    async with cog.lock:
        cog.count_data.setdefault(guild_id, {}).setdefault("channels", {})
        if channel_id in cog.count_data[guild_id]["channels"]:
            return False
        cog.count_data[guild_id]["channels"][channel_id] = default_channel_config(mode)
        tasks.spawn(f"counting:save:{guild_id}", cog._save_guild(guild_id))
    return True


async def disable_channel(cog, guild_id: str, channel_id: str) -> bool:
    """Remove a channel from the active counting set WITHOUT deleting the
    Discord channel (distinct from ``!end_match``). Returns ``False`` if it
    wasn't active.
    """
    async with cog.lock:
        channels = cog.count_data.get(guild_id, {}).get("channels", {})
        if channel_id not in channels:
            return False
        del channels[channel_id]
        scope_locks.forget(_scope_id(channel_id))
        tasks.spawn(f"counting:save:{guild_id}", cog._save_guild(guild_id))
    return True


async def toggle_channel_flag(cog, guild_id: str, channel_id: str, flag: str) -> bool:
    """Flip a per-channel boolean (``taking_turns`` / ``reset_on_wrong_count``)."""
    async with cog.lock:
        ch_data = cog.count_data.get(guild_id, {}).get("channels", {}).get(channel_id)
        if ch_data is None:
            return False
        ch_data[flag] = not ch_data.get(flag, False)
        tasks.spawn(f"counting:save:{guild_id}", cog._save_guild(guild_id))
    return True


def _reset_state(ch_data: dict) -> None:
    """Put one channel back at its starting count (config kept)."""
    mode = ch_data.get("mode", "normal")
    ch_data["current_count"] = game_logic.starting_count(mode)
    ch_data["sequence_index"] = 0
    ch_data["last_user"] = None
    ch_data["last_message_id"] = None
    ch_data["leaderboard"] = {}
    ch_data["last_count_time"] = datetime.now(tz=timezone.utc).timestamp()
    if mode == "random":
        target, lo, hi = game_logic.start_random_round(ch_data["current_count"])
        ch_data["next_expected"] = target
        ch_data["range_lo"], ch_data["range_hi"] = lo, hi


async def reset_channel_count(cog, guild_id: str, channel_id: str) -> bool:
    """Reset a counting channel to its starting state."""
    async with cog.lock:
        ch_data = cog.count_data.get(guild_id, {}).get("channels", {}).get(channel_id)
        if ch_data is None:
            return False
        _reset_state(ch_data)
        tasks.spawn(f"counting:save:{guild_id}", cog._save_guild(guild_id))
    return True


async def handle_count_tamper(
    cog,
    guild_id,
    channel_id,
    message_id,
    kind: str,
    new_content: str | None = None,
) -> None:
    """Announce an edit/delete of the last accepted count (see handler)."""
    if guild_id is None:
        return
    guild_key, channel_key = str(guild_id), str(channel_id)
    channel_data = (
        cog.count_data.get(guild_key, {}).get("channels", {}).get(channel_key)
    )
    if channel_data is None:
        return
    async with scope_locks.lock_for(_scope_id(channel_key)):
        notice = handler.tamper_notice(
            channel_data,
            message_id=str(message_id),
            kind=kind,
            new_content=new_content,
        )
        if notice is None:
            return
        tasks.spawn(f"counting:save:{guild_key}", cog._save_guild(guild_key))
    guild = cog.bot.get_guild(int(guild_id))
    channel = (
        resources.resolve_channel(guild, channel_id=channel_key) if guild else None
    )
    if channel is None:
        return
    try:
        await channel.send(
            notice,
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException:
        pass


# Channel names this cog generates, old (``skip-counting-20260515040000``)
# and new (``skip-counting-by-5``, ``countdown-from-1000`` …) — only these are
# ever renamed; a channel staff named by hand keeps its name.
_MODES_RE = (
    "normal|reverse|skip|random|multiples|prime|fibonacci|squares|cubes|"
    "factorials|custom"
)
BOT_NAMED = re.compile(
    rf"^(?:(?:{_MODES_RE})-counting-\d+"
    r"|skip-counting-by-\d+|countdown-from-\d+|guess-the-number|counting"
    r"|(?:prime|fibonacci|square|cube|factorial|custom)-counting)(?:-\d+)?$",
)

# A legacy skip match with a jump below this is plain counting in disguise
# (pre-2026-05-29 channels were stored with step=1); refresh moves it to 5.
LEGACY_SKIP_DEFAULT = 5


def proper_name(ch_data: dict) -> str:
    """The name ``!start_match`` would give a channel with this config."""
    mode = ch_data.get("mode", "normal")
    jump = game_logic.jump_size(ch_data) if mode in ("skip", "multiples") else None
    return game_logic.channel_name_for(mode, jump=jump)


async def rename_counting_channel(
    channel,
    *,
    new_name: str | None,
    description: str,
    actor_id: int,
) -> bool:
    """Set a counting channel's topic (and name, when given), audited.

    Returns ``False`` if Discord refused the edit.
    """
    from uuid import uuid4

    from services.audit_events import emit_audit_action

    old_name = channel.name
    kwargs: dict = {"topic": f"🔢 {description}"}
    if new_name and new_name != old_name:
        kwargs["name"] = new_name
    try:
        await channel.edit(**kwargs)
    except discord.HTTPException:
        return False
    try:
        await emit_audit_action(
            mutation_id=str(uuid4()),
            subsystem="counting",
            mutation_type="counting_channel_rename",
            target=f"channel:{channel.id}",
            scope="guild",
            guild_id=channel.guild.id if channel.guild else None,
            prev_value=old_name,
            new_value=kwargs.get("name", old_name),
            actor_id=actor_id,
            actor_type="user",
            occurred_at=datetime.now(tz=timezone.utc),
        )
    except Exception:  # noqa: BLE001 — audit is best-effort; the edit stands
        pass
    return True


def _kickoff_text(ch_data: dict) -> str:
    """The "start here" line for a freshly reset channel, from its live state."""
    description = game_logic.describe_mode(ch_data)
    if ch_data.get("mode") == "random":
        kickoff = (
            f"Guess the secret number — it's between "
            f"**{ch_data['range_lo']}–{ch_data['range_hi']}**."
        )
    else:
        first = game_logic.calculate_expected_count(
            ch_data,
            ch_data["current_count"],
            ch_data.get("mode", "normal"),
        )
        kickoff = f"Start with **{first}**."
    return f"🔄 Count reset. 🔢 **{description}**\n{kickoff}"


def _migrate_and_reset(ch_data: dict) -> None:
    mode = ch_data.get("mode", "normal")
    if mode in ("skip", "multiples") and game_logic.jump_size(ch_data) < 2:
        ch_data["step"] = LEGACY_SKIP_DEFAULT
        if mode == "multiples":
            ch_data["multiple"] = LEGACY_SKIP_DEFAULT
    _reset_state(ch_data)


async def refresh_all_channels(cog, guild, actor_id: int) -> list[str]:
    """Reset every active counting channel in *guild* and give it its proper name.

    Per channel, one at a time: legacy skip/multiples matches with a jump of
    1 move to jump 5; the count restarts under the channel's own scope lock
    (the one the message handler takes), and the kickoff is built from that
    live state and posted right away — so counts landing during a long
    refresh can't run ahead of their announcement.  Then a bot-named channel
    is renamed to the name ``!start_match`` would give it today (hand-named
    ones keep their name) and the topic is set.  Returns one report line per
    channel.
    """
    guild_id = str(guild.id)
    async with cog.lock:
        channel_ids = list(cog.count_data.get(guild_id, {}).get("channels", {}))

    lines: list[str] = []
    taken = {c.name for c in guild.text_channels}
    for channel_id in channel_ids:
        ch_data = cog.count_data.get(guild_id, {}).get("channels", {}).get(channel_id)
        if ch_data is None:  # disabled mid-refresh
            continue
        async with scope_locks.lock_for(_scope_id(channel_id)):
            _migrate_and_reset(ch_data)
            kickoff = _kickoff_text(ch_data)
            snapshot = dict(ch_data)
        tasks.spawn(f"counting:save:{guild_id}", cog._save_guild(guild_id))

        channel = resources.resolve_channel(guild, channel_id=channel_id)
        if channel is None:
            lines.append(f"• `{channel_id}` — channel not found, state reset only")
            continue
        try:
            await channel.send(kickoff)
        except discord.HTTPException:
            pass

        description = game_logic.describe_mode(snapshot)
        new_name = None
        if BOT_NAMED.match(channel.name):
            base = proper_name(snapshot)
            new_name, n = base, 2
            while new_name != channel.name and new_name in taken:
                new_name, n = f"{base}-{n}", n + 1
            taken.add(new_name)
        old_name = channel.name
        ok = await rename_counting_channel(
            channel,
            new_name=new_name,
            description=description,
            actor_id=actor_id,
        )
        if not ok:
            note = " (couldn't rename — missing Manage Channels?)"
        elif new_name and new_name != old_name:
            note = f" → renamed `{new_name}`"
        else:
            note = ""
        lines.append(f"• {channel.mention} — {description}{note}")
    return lines
