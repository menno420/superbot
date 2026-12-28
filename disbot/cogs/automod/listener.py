"""Automod message-pipeline stage body (delete + warn orchestration).

Kept out of the cog (the F-3 thin-cog convention) so the orchestration is
unit-testable without spinning up the full cog: :func:`process_message` takes a
message + the bot and returns a :class:`StageResult`. What happens to a caught
message is up to :mod:`services.filter_actions`, for every filter alike.

Fail-open discipline (family-plan §3 rule 4): any fault in the config read or
the detector lets the message through — automod never blocks legitimate
activity because of a transient error.
"""

from __future__ import annotations

import dataclasses
import logging

import discord

from core.runtime.message_pipeline import StageResult
from services import (
    automod_config,
    automod_service,
    filter_actions,
    message_filters,
    own_invites,
)
from utils.message_text import all_text

logger = logging.getLogger("bot.cogs.automod.listener")

EVT_AUTOMOD_RULE_TRIGGERED = "automod.rule_triggered"


async def process_message(
    bot: object,
    message: discord.Message,
    *,
    edited: bool = False,
) -> StageResult:
    """Evaluate one message against the automod policy of its channel and act.

    An *edited* message is not one more message: the filters that count leave it alone.

    Returns ``StageResult(deleted=True, short_circuit=True)`` when the message was
    removed (so downstream reward/conversational stages skip it), or an empty
    ``StageResult()`` when it is still there.
    """
    guild = getattr(message, "guild", None)
    if guild is None:
        # The pipeline pre-filters DMs; defensive for direct test calls.
        return StageResult()

    try:
        policy = await automod_config.load_policy(guild.id)
    except Exception:  # noqa: BLE001 — fail open on any config-read fault
        logger.exception("automod: load_policy failed for guild=%s", guild.id)
        return StageResult()

    if not policy.enabled:
        return StageResult()

    try:
        policy = await message_filters.automod_in(guild.id, message.channel, policy)
        if edited:
            policy = message_filters.without_counting(policy)
        if (
            policy.invites_enabled
            and not policy.own_invites_enabled
            and await own_invites.only_to_this_server(bot, guild.id, all_text(message))
        ):
            policy = dataclasses.replace(policy, invites_enabled=False)
        if not policy.any_rule_enabled:
            return StageResult()
        # A filter that only tells staff must not keep one that removes from working.
        verdict = None
        for some in message_filters.removing_first(policy):
            verdict = verdict or automod_service.evaluate(message, some)
    except Exception:  # noqa: BLE001 — fail open on a detector fault
        logger.exception("automod: evaluate failed for message=%s", message.id)
        return StageResult()

    if verdict is None or await message_filters.skips_staff(guild.id, message.author):
        return StageResult()

    action = message_filters.action_of(policy, verdict.rule)
    removed = await filter_actions.act(
        message, rule=verdict.rule, reason=verdict.reason, action=action
    )
    await _emit(message, verdict)
    if not removed:
        return StageResult()
    return StageResult(deleted=True, short_circuit=True)


async def _emit(
    message: discord.Message,
    verdict: automod_service.AutomodVerdict,
) -> None:
    """Emit the advisory ``automod.rule_triggered`` event (best-effort)."""
    from core.events import bus

    member = getattr(message, "author", None)
    guild = getattr(message, "guild", None)
    channel = getattr(message, "channel", None)
    try:
        await bus.emit(
            EVT_AUTOMOD_RULE_TRIGGERED,
            guild_id=getattr(guild, "id", None),
            user_id=getattr(member, "id", None),
            rule=verdict.rule,
            channel_id=getattr(channel, "id", None),
        )
    except Exception:  # noqa: BLE001 — advisory event; never fail the stage
        logger.exception("automod: rule_triggered emit failed")
