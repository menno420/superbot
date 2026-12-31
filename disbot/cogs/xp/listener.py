"""XP on_message handler (S4.2 extraction).

The pre-decomposition listener body was ~95 LOC inside
``cogs/xp_cog.py``.  Extracted here per the F-3 convention so the
cog file stays focused on commands and the handler is unit-testable
without spinning up the full XpCog instance.

Two entry points:

  handle_message(bot, message)        — drives the full cooldown +
                                         award + announce + role-grant
                                         flow.  Called from
                                         XpCog.on_message.
  announce_level_up(bot, message,     — extracted level-up bookkeeping
                    new_xp, new_level)  (one announcement + role
                                         assignment).
"""

from __future__ import annotations

import logging
import random
import time

import discord
from discord.ext import commands

from core.runtime import resources
from core.runtime.message_pipeline import chat_xp_decided, is_bot_command
from services import xp_service
from utils import db
from utils.cooldowns import check_cooldown
from utils.db import role_grants
from utils.discord_retry import DISCORD_ERRORS
from utils.guild_config_accessors import XpConfig, get_xp_config, get_xp_threshold_roles
from utils.member_turns import one_at_a_time
from utils.ui_constants import ECONOMY_COLOR

logger = logging.getLogger("bot.cogs.xp.listener")


async def _xp_participation_allowed(user_id: int, guild_id: int) -> bool:
    """Return True when the XP award should proceed for this user/guild.

    Phase 2c PR-9 gate.  Centralised here so any future XP entry path
    can call the same helper; the rule is NOT duplicated across XP
    commands.

    Resolution:

    * If ``participation.enabled`` is OFF (declared default), return
      True unconditionally — pre-PR-9 behavior is preserved exactly.
    * If ON, consult the typed ``get_participation`` accessor.  Only
      :class:`ParticipationState.OPTED_OUT` blocks the award; OPTED_IN
      and NOT_SET both allow it.
    * Any exception from the flag evaluator or the accessor is logged
      and the gate falls open (returns True).  XP is never blocked
      because of a transient runtime fault; the operator can flip the
      flag off if the gate misbehaves.
    """
    # Local imports — keep the cog/listener module light at import time
    # and out of any module-load cycles.
    from core.runtime import feature_flags
    from utils.user_config_accessors import ParticipationState, get_participation

    try:
        flag_on = await feature_flags.is_enabled(
            "participation.enabled",
            guild_id,
        )
    except Exception as exc:  # noqa: BLE001 — gate must fall open on flag error
        logger.warning(
            "xp.listener: is_enabled(participation.enabled) raised for "
            "guild=%d (%r); fall open",
            guild_id,
            exc,
        )
        return True
    if not flag_on:
        return True

    try:
        state = await get_participation(user_id, guild_id, "xp")
    except Exception as exc:  # noqa: BLE001 — gate must fall open on accessor error
        logger.warning(
            "xp.listener: get_participation raised for user=%d guild=%d (%r); "
            "fall open",
            user_id,
            guild_id,
            exc,
        )
        return True
    return state is not ParticipationState.OPTED_OUT


async def handle_message(bot: commands.Bot, message: discord.Message) -> None:
    """The XP on_message hot path.  Bot/no-guild messages are dropped early.

    Hits the F-1 cached config (S2.2) on the common cooldown-skipped
    path so most messages run with zero DB-config reads.
    """
    if message.author.bot or not message.guild:
        return

    user_id = message.author.id
    guild_id = message.guild.id
    cfg = await get_xp_config(guild_id)
    result = await _award_message(user_id, guild_id, cfg, bot, message)
    chat_xp_decided(message)
    if result is None:
        return
    # A subscriber can await another task that needs the same member turn.
    await xp_service.emit_award_events(guild_id, user_id, result)
    if result.leveled_up:
        await announce_level_up(
            bot,
            message,
            new_xp=result.new_xp,
            new_level=result.new_level,
            announce_channel=cfg.announce_channel,
        )


@one_at_a_time
async def _award_message(
    user_id: int,
    guild_id: int,
    cfg: XpConfig,
    bot: commands.Bot,
    message: discord.Message,
) -> xp_service.XpAward | None:
    """Serialize the cooldown read and grant, leaving Discord delivery outside."""
    now = int(time.time())

    row = await db.get_xp(user_id, guild_id)
    on_cd, _ = check_cooldown(row["last_xp"], cfg.cooldown, now=now)
    if on_cd:
        return None

    # Phase 2c PR-9 participation gate.  When ``participation.enabled``
    # is OFF (the declared default), behavior is identical to pre-PR-9
    # — every non-cooldown'd message awards XP.  When the flag is ON,
    # a user who has opted out of the ``"xp"`` subsystem skips the
    # award path entirely.  Opted-in / NOT_SET continue normally.
    #
    # Local imports preserve cycle-safety: ``core.runtime.feature_flags``
    # and ``utils.user_config_accessors`` are only touched when this
    # listener actually runs.
    if not await _xp_participation_allowed(user_id, guild_id):
        return None

    amount = random.randint(cfg.xp_min, cfg.xp_max)
    return await xp_service.award_message(
        guild_id=guild_id,
        user_id=user_id,
        amount=amount,
        cooldown=cfg.cooldown,
        # A command earns XP like any message, but is not a chat message.
        source="command" if is_bot_command(bot, message.content) else "chat",
        now=now,
    )


async def _level_up_channel(
    message: discord.Message,
    announce_channel: str,
) -> discord.abc.Messageable:
    """Where the ONE level-up message goes.

    Owner, 2026-12-21: level-ups posted twice — the announcement went to the
    level-up channel (or the chat channel when unset) *and* a second copy went
    to the economy log. Now: the level-up channel when one is set, else the
    economy log channel, else (no log channel either) the chat channel.
    """
    if announce_channel:
        chosen = resources.resolve_channel(message.guild, channel_id=announce_channel)
        if chosen is not None:
            return chosen  # type: ignore[return-value]
    try:
        from core.runtime.config_arbitration import get_economy_log_channel

        log_id = (await get_economy_log_channel(message.guild.id)).value
    except Exception:  # noqa: BLE001 — fall back to the chat channel
        logger.debug("xp: economy log channel read failed", exc_info=True)
        log_id = None
    if log_id is not None:
        log_ch = resources.resolve_channel(message.guild, channel_id=str(log_id))
        if log_ch is not None:
            return log_ch  # type: ignore[return-value]
    return message.channel


async def announce_level_up(
    bot: commands.Bot,
    message: discord.Message,
    *,
    new_xp: int,
    new_level: int,
    announce_channel: str,
) -> None:
    """Post ONE level-up embed and apply XP threshold roles."""
    from services import member_menu, score_service

    try:
        hidden = message.author.id in await score_service.hidden_members(
            message.guild.id, "xp"
        )
        if not hidden:
            hidden = not await member_menu.announces_levels(
                message.author.id, message.guild.id
            )
    except Exception:
        logger.warning(
            "xp: skipped level announcement because visibility is unavailable"
        )
        hidden = True
    if hidden:
        await _apply_xp_threshold_roles(message, new_level)
        return
    target = await _level_up_channel(message, announce_channel)
    embed = discord.Embed(
        title="🎉 Level Up!",
        description=(
            f"{message.author.mention} reached **Level {new_level}**! "
            f"(Total XP: {new_xp})"
        ),
        color=ECONOMY_COLOR,
    )
    try:
        await target.send(embed=embed)
    except (*DISCORD_ERRORS, OSError):
        logger.debug("xp: level-up announcement send failed", exc_info=True)

    await _apply_xp_threshold_roles(message, new_level)


async def _apply_xp_threshold_roles(
    message: discord.Message,
    new_level: int,
) -> None:
    """Grant XP-threshold roles whose level_required <= new_level.

    Hits the F-1 cached threshold-roles list (S2.2) so the role list
    is at most one DB read per (TTL × guild) instead of per-level-up.

    Planning (stack / exempt / threshold resolution) is the shared
    :func:`services.xp_role_sync.plan_level_role_assignments` — the *same*
    planner the bot-to-bot migration uses, so an imported member is granted
    exactly the roles they would have earned live.  The grant itself routes
    through the audited ``role_automation`` seam (one source of truth for
    member-role mutation; fires ``audit.action_recorded`` and reuses the
    shared manage-roles / hierarchy preflight).
    """
    await _sync_level_roles(
        message.guild.id, message.author.id, message.guild, new_level
    )


@one_at_a_time
async def _sync_level_roles(
    guild_id: int,
    user_id: int,
    guild: discord.Guild,
    new_level: int,
) -> None:
    """Plan and apply inside the same turn as expiry and manual picks."""
    try:
        from services import role_automation, role_exemption_service, xp_role_sync
        from services.role_automation import summarize_failures

        xp_roles = await get_xp_threshold_roles(guild_id)
        if not any(row["level_required"] <= new_level for row in xp_roles):
            return
        exempt = await role_exemption_service.get_exempt_role_ids(guild_id)
        stack = await role_exemption_service.xp_roles_stack(guild_id)

        # A completed expiry can leave the role on message.author until
        # Discord delivers the gateway event. A delayed announcement can
        # also outlive an XP reset or another level-up.
        member = await guild.fetch_member(user_id)
        timed = await role_grants.timed_roles(guild_id, user_id)
        if (await db.get_xp(user_id, guild_id))["level"] != new_level:
            return

        assignments = xp_role_sync.plan_level_role_assignments(
            guild,
            member,
            new_level,
            stack=stack,
            exempt_xp_ids=exempt.xp,
            xp_roles=xp_roles,
            timed=timed,
            reason=f"XP level-up: reached level {new_level}",
        )
        if not assignments:
            return

        member_display = getattr(member, "display_name", str(member.id))
        result = await role_automation.apply(guild, assignments, actor_type="system")
        if result.succeeded:
            logger.info(
                "XP roles applied for %s (level %d): %d change(s)",
                member_display,
                new_level,
                result.succeeded,
            )
        if result.failed:
            logger.warning(
                "XP role application had %d failure(s) for %s: %s",
                result.failed,
                member_display,
                summarize_failures(result),
            )
    except Exception:
        logger.error(
            "XP role assignment check failed for guild %d",
            guild_id,
            exc_info=True,
        )
