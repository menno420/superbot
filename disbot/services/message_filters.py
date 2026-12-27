"""The automatic filters: which ones there are, and where each of them works.

One answer for the bot, the website and the panels in Discord. A filter has a switch for
the whole server, kept where it always was. A channel or a category can have a choice of
its own. The nearest one wins, and a thread follows its channel:

    channel → "channels the filters skip" → category → server

The choices for one place are rows in :mod:`services.command_routing` under
``FILTER_PREFIX``. They are made one by one, on purpose: a ready-made channel type can not
touch them, because ``command_routing.is_protection`` is true for every filter.

The list of skipped channels is older than the choices and keeps working. As soon as
somebody chooses something for a channel on it, :func:`choose` writes down what the list
did there and takes the channel off, so that one system is left.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import discord

from services import command_routing
from services.command_routing import FILTER_PREFIX, RoutingRules

if TYPE_CHECKING:
    from services.automod_config import AutomodPolicy
    from services.image_moderation_config import ImageModerationPolicy

logger = logging.getLogger("bot.services.message_filters")

Source = Literal["channel", "skipped", "category", "server"]


@dataclass(frozen=True)
class Filter:
    """One filter. ``feature`` and ``setting`` are its switch for the whole server."""

    key: str
    feature: str
    setting: str
    #: Looks at more than one message, so an edit does not count for it.
    counts: bool = False


FILTERS: tuple[Filter, ...] = (
    Filter("invites", "automod", "invites_enabled"),
    Filter("spam", "automod", "spam_enabled", counts=True),
    Filter("duplicate", "automod", "duplicate_enabled", counts=True),
    Filter("cross_channel", "automod", "cross_channel_spam_enabled", counts=True),
    Filter("mentions", "automod", "mentions_enabled"),
    Filter("caps", "automod", "caps_enabled"),
    Filter("words", "cleanup", "words_enabled"),
    Filter("pictures", "image_moderation", "enabled"),
)
BY_KEY: Mapping[str, Filter] = {f.key: f for f in FILTERS}
_AUTOMOD = tuple(f for f in FILTERS if f.feature == "automod")


@dataclass(frozen=True)
class Decision:
    """Whether a filter works in a place, and whose choice that is."""

    on: bool
    source: Source


def decide(
    key: str,
    *,
    server_on: bool,
    rules: RoutingRules,
    channel_id: int | None,
    category_id: int | None,
    skipped: Collection[int] = (),
) -> Decision:
    """Whether filter *key* works in one place. The nearest choice wins."""
    name = [FILTER_PREFIX + key]
    if channel_id is not None:
        own = command_routing.nearest(
            rules, name, channel_id=channel_id, category_id=None
        )
        if own is not None:
            return Decision(own is True, "channel")
        if channel_id in skipped:
            return Decision(False, "skipped")
    above = command_routing.nearest(
        rules, name, channel_id=None, category_id=category_id
    )
    if above is None:
        return Decision(server_on, "server")
    return Decision(above is True, "category")


def _in(
    channel: Any, key: str, server_on: bool, rules: RoutingRules, skipped: Any = ()
) -> bool:
    channel_id, category_id = command_routing.place_of(channel)
    # A thread can be on the list by its own id: it was typed in there.
    if getattr(channel, "id", None) in skipped and channel_id != channel.id:
        return False
    return decide(
        key,
        server_on=server_on,
        rules=rules,
        channel_id=channel_id,
        category_id=category_id,
        skipped=skipped,
    ).on


async def automod_in(
    guild_id: int, channel: Any, policy: AutomodPolicy
) -> AutomodPolicy:
    """*policy* with only the filters that work in *channel*.

    Raises when the choices can not be read; the caller then leaves the message alone.
    """
    rules = await command_routing.get_filter_rules(guild_id)
    return dataclasses.replace(
        policy,
        **{
            f.setting: _in(
                channel,
                f.key,
                getattr(policy, f.setting),
                rules,
                policy.exempt_channel_ids,
            )
            for f in _AUTOMOD
        },
    )


def without_counting(policy: AutomodPolicy) -> AutomodPolicy:
    """*policy* for an edited message: it was already counted when it was sent."""
    return dataclasses.replace(
        policy, **{f.setting: False for f in _AUTOMOD if f.counts}
    )


async def pictures_work_in(
    guild_id: int, channel: Any, policy: ImageModerationPolicy
) -> bool:
    """Whether pictures in *channel* are checked. Raises when that can't be read."""
    rules = await command_routing.get_filter_rules(guild_id)
    return _in(channel, "pictures", policy.enabled, rules, policy.exempt_channel_ids)


async def words_work_in(guild_id: int, channel: Any) -> bool:
    """Whether blocked words are removed in *channel*.

    A choice that can not be read does not switch the word list off: before there were
    choices, it worked everywhere.
    """
    from services.settings_resolution import resolve_value

    try:
        server_on = await resolve_value(guild_id, "cleanup", "words_enabled", True)
        rules = await command_routing.get_filter_rules(guild_id)
    except Exception:  # noqa: BLE001 — see above
        logger.warning("filters: choices of guild %s unreadable", guild_id)
        return True
    return _in(channel, "words", server_on, rules)


async def skips_staff(guild_id: int, member: Any) -> bool:
    """Whether the filters leave *member* alone, because this server lets staff through.

    Staff is who the bot treats as staff everywhere else: moderators by their
    permissions, and members with the server's moderator role.
    """
    from governance import GovernanceContext, resolve_member_tier
    from services.settings_resolution import resolve_value
    from utils.visibility_rules import is_tier_sufficient

    if not isinstance(member, discord.Member):
        return False
    try:
        if await resolve_value(guild_id, "automod", "skip_staff", False) is not True:
            return False
        context = GovernanceContext(
            guild_id=guild_id,
            member=member,
            role_ids={role.id for role in member.roles},
        )
        return is_tier_sufficient(await resolve_member_tier(context), "staff")
    except Exception:  # noqa: BLE001 — unreadable: staff are filtered like everybody
        logger.warning("filters: staff choice of guild %s unreadable", guild_id)
        return False


async def choose(
    guild: Any,
    member: Any,
    *,
    scope_type: str,
    scope_id: int,
    choices: Mapping[str, bool | None],
) -> tuple[dict[str, bool | None], str]:
    """Save choices for one channel or category; ``None`` is "same as above".

    The caller has checked that *member* is an administrator. Returns what puts it back,
    and a warning when only part of it could be saved.
    """
    from services import automod_config, image_moderation_config
    from services.settings_mutation import SettingsMutationPipeline, save_warning

    unknown = choices.keys() - BY_KEY.keys()
    if unknown:
        raise ValueError(f"no such filter: {sorted(unknown)}")
    own = (await command_routing.get_filter_rules(guild.id)).get(
        (scope_type, scope_id), {}
    )
    write = dict(choices)
    before = {key: own.get(FILTER_PREFIX + key) for key in choices}
    leave: list[tuple[str, Collection[int]]] = []
    if scope_type == "channel":
        for feature, config in (
            ("automod", automod_config),
            ("image_moderation", image_moderation_config),
        ):
            keys = [f.key for f in FILTERS if f.feature == feature]
            skipped = (await config.load_policy(guild.id)).exempt_channel_ids
            if scope_id not in skipped or not choices.keys() & set(keys):
                continue
            for key in keys:
                if own.get(FILTER_PREFIX + key) is None:
                    write.setdefault(key, False)
                    if key in before:
                        before[key] = False
            leave.append((feature, skipped - {scope_id}))
    # First the choices: they win over the list, so there is no moment in between.
    await command_routing.set_place(
        guild_id=guild.id,
        scope_type=scope_type,
        scope_id=scope_id,
        choices={FILTER_PREFIX + key: on for key, on in write.items()},
        actor_id=member.id,
        what="filters",
    )
    warning = ""
    for feature, rest in leave:
        result = await SettingsMutationPipeline().set_value(
            guild,
            feature,
            "exempt_channels",
            ",".join(str(i) for i in sorted(rest)),
            member,
        )
        warning = warning or save_warning(result)
    return before, warning


__all__ = [
    "BY_KEY",
    "FILTERS",
    "Decision",
    "Filter",
    "automod_in",
    "choose",
    "decide",
    "pictures_work_in",
    "skips_staff",
    "without_counting",
    "words_work_in",
]
