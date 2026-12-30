"""The channels a feature posts in, for choosing them outside Discord.

Most settings are values. Where the log goes, or where level-ups are announced, is a
*binding* (:mod:`services.binding_mutation`). This module offers the ones a server
owner chooses to the control API: what is chosen now, and a checked way to change it.

The write goes through :class:`~services.binding_mutation.BindingMutationPipeline`,
which decides whether the person may do it and keeps the audit line. The channel is
checked first as the setup in Discord does it: a log only goes to a private channel.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import discord

if TYPE_CHECKING:
    from core.runtime.subsystem_schema import BindingSpec

#: The slots a server owner chooses, as (feature, slot). The others are for the people
#: who run the bot: the logs for errors and debugging, the AI's audit log and BTD6's own.
SLOTS: tuple[tuple[str, str], ...] = (
    ("economy", "log_channel"),
    ("leaderboard", "winners_channel"),
    ("logging", "mod_channel"),
    ("logging", "events_channel"),
    ("logging", "cleanup_channel"),
    ("logging", "message_channel"),
    ("logging", "member_channel"),
    ("logging", "role_channel"),
    ("proof_channel", "proof_channel"),
    ("utility", "news_channel"),
    ("xp", "announce_channel"),
)


#: Older settings the bot still reads when the slot itself is empty.
_OLDER_CHOICE = {
    ("economy", "log_channel"): "economy_log_channel",
    ("xp", "announce_channel"): "xp_announce_channel",
}


class ChannelSlotError(Exception):
    """The choice can not be saved; ``words`` are for the person choosing."""

    def __init__(self, words: str) -> None:
        super().__init__(words)
        self.words = words


def _spec(feature: str, slot: str) -> BindingSpec | None:
    from core.runtime.subsystem_schema import get_schema

    schema = get_schema(feature)
    if schema is None or (feature, slot) not in SLOTS:
        return None
    return next((b for b in schema.bindings if b.name == slot), None)


async def _chosen(guild_id: int, feature: str, slot: str) -> str:
    """The channel's id as the feature itself reads it, or "" when none is chosen.

    Older servers chose some of these before bindings existed. That choice still
    works, so it has to show.
    """
    from core.runtime import config_arbitration
    from core.runtime.bindings import get_binding
    from utils import db
    from utils.settings_keys import logging as log_keys

    if feature == "economy":
        found = (await config_arbitration.get_economy_log_channel(guild_id)).value
        return str(found or "")
    if feature == "xp":
        found = (await config_arbitration.get_xp_announce_channel(guild_id)).value
        return str(found or "")
    binding = await get_binding(guild_id, feature, slot)
    if binding.target_id is not None:
        return str(binding.target_id)
    legacy = {
        "mod_channel": log_keys.LOGGING_MOD_CHANNEL,
        "cleanup_channel": log_keys.LOGGING_CLEANUP_CHANNEL,
    }
    if (
        feature == "logging" and slot in legacy and binding.last_updated_at is None
    ):  # a cleared slot must not bring the old one back
        return str(await db.get_setting(guild_id, legacy[slot], "") or "")
    return ""


async def current(guild_id: int) -> dict[str, list[dict[str, Any]]]:
    """Every slot by feature, in the shape the control API gives a setting."""
    found: dict[str, list[dict[str, Any]]] = {}
    for feature, slot in SLOTS:
        spec = _spec(feature, slot)
        if spec is None:
            continue
        value = await _chosen(guild_id, feature, slot)
        found.setdefault(feature, []).append(
            {
                "name": slot,
                "slot": True,
                "value": value,
                "default": "",
                "provenance": "binding" if value else "default",
                "valid": True,
                "value_type": "str",
                "hint": spec.hint,
                "allowed_values": [],
                "input_hint": "channel",
                "capability_required": spec.capability_required,
            },
        )
    return found


async def choose(
    guild: discord.Guild,
    feature: str,
    slot: str,
    channel_id: int | None,
    member: discord.Member,
) -> None:
    """Choose *channel_id* for a slot, or none.

    Raises :class:`ChannelSlotError` for a channel that can not work, and the errors of
    the binding pipeline (not allowed, for instance) as they are.
    """
    from services import server_logging
    from services.binding_mutation import BindingMutationPipeline
    from services.resource_health import is_staff_log
    from services.setup_capabilities import Action, assess
    from utils import db

    spec = _spec(feature, slot)
    if spec is None:
        raise ChannelSlotError("this channel can not be chosen here")
    pipeline = BindingMutationPipeline()
    if channel_id is None:
        older = _OLDER_CHOICE.get((feature, slot))
        if older and await db.get_setting(guild.id, older, ""):
            # Emptying would bring the older choice back, in another channel perhaps.
            raise ChannelSlotError(
                "this one was chosen long ago and can only be replaced, not emptied",
            )
        await pipeline.clear_binding(guild, feature, slot, spec.kind, member)
        return
    channel = guild.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        raise ChannelSlotError("choose a text channel that is still there")
    private = is_staff_log(feature, slot)
    check = assess(
        Action.PRIVATE_LOG if private else Action.EMBED,
        guild,
        channel=channel,
        staff_roles=await server_logging.log_staff_roles(guild) if private else (),
    )
    if check.missing:
        raise ChannelSlotError(
            f"SuperBot can not post in #{channel.name}. Let it view the channel, "
            "send messages and embed links there.",
        )
    if not check.available:
        raise ChannelSlotError(
            f"everyone can read #{channel.name}, or it has a role that is not staff. "
            "Choose a channel only your staff can see."
            if private
            else "that channel can not be used right now",
        )
    await pipeline.set_binding(guild, feature, slot, spec.kind, channel.id, member)


__all__ = ["SLOTS", "ChannelSlotError", "choose", "current"]
