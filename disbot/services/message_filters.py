"""The automatic filters: which ones there are, and where each of them works.

One answer for the bot, the website and the panels in Discord. A filter has a switch for
the whole server, kept where it always was. A channel or a category can have a choice of
its own. The nearest one wins, and a thread follows its channel:

    channel → "channels the filters skip" → category → server

The choices for one place are rows in :mod:`services.command_routing` under
``FILTER_PREFIX``. They are made one by one, on purpose: a ready-made channel type can not
touch them, because ``command_routing.is_protection`` is true for every filter.

A server's own word lists (:mod:`services.word_lists`) are filters too, with the key
``list:<id>``. :func:`filters_of` gives all filters of a server; :data:`FILTERS` are those
that every server has.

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

from services import command_routing, filter_places, ready_word_lists, word_lists
from services.command_routing import FILTER_PREFIX, RoutingRules

if TYPE_CHECKING:
    from services.automod_config import AutomodPolicy
    from services.image_moderation_config import ImageModerationPolicy

logger = logging.getLogger("bot.services.message_filters")

Source = Literal["channel", "skipped", "category", "server", "within"]


@dataclass(frozen=True)
class Filter:
    """One filter. ``feature`` and ``setting`` are its switch for the whole server."""

    key: str
    feature: str
    setting: str
    emoji: str
    name: str
    #: What it catches; the names in braces are settings of the same feature.
    about: str
    #: The rule in the moderation history.
    rule: str
    numbers: tuple[str, ...] = ()
    #: Looks at more than one message, so an edit does not count for it.
    counts: bool = False
    #: Looks at all channels together, so one place can not have its own number.
    across: bool = False
    #: A part of this other filter: it only works where that one does, and does the same.
    within: str = ""

    @property
    def action(self) -> str:
        """The setting that says what it does."""
        if self.within:
            return BY_KEY[self.within].action
        return self.setting.replace("_enabled", "_action")

    @property
    def text(self) -> str:
        """The setting with a server's own words for the member."""
        if self.within:
            return BY_KEY[self.within].text
        if self.key == "pictures":
            return "member_text"
        return self.setting.replace("_enabled", "_text")

    @property
    def place_settings(self) -> tuple[str, ...]:
        """The settings a channel or category can have of its own."""
        if self.within or self.key == "pictures":
            return ()
        return (self.action, *(() if self.across else self.numbers))


FILTERS: tuple[Filter, ...] = (
    Filter(
        "invites",
        "automod",
        "invites_enabled",
        "🔗",
        "Invite links",
        "Discord invite links to other servers.",
        "automod.invite_link",
    ),
    Filter(
        "own_invites",
        "automod",
        "own_invites_enabled",
        "🏠",
        "Links to this server",
        "An invite link to this server itself.",
        "automod.invite_link",
        within="invites",
    ),
    Filter(
        "spam",
        "automod",
        "spam_enabled",
        "💬",
        "Spam",
        "{spam_count} or more messages in {spam_window_seconds} seconds.",
        "automod.spam",
        ("spam_count", "spam_window_seconds"),
        counts=True,
    ),
    Filter(
        "duplicate",
        "automod",
        "duplicate_enabled",
        "🔁",
        "Repeated messages",
        "The same message {duplicate_count} times in {spam_window_seconds} seconds.",
        "automod.duplicate",
        ("duplicate_count",),
        counts=True,
        across=True,
    ),
    Filter(
        "cross_channel",
        "automod",
        "cross_channel_spam_enabled",
        "🌐",
        "Spam across channels",
        "{cross_channel_spam_count} or more messages in different channels in "
        "{spam_window_seconds} seconds.",
        "automod.cross_channel_spam",
        ("cross_channel_spam_count",),
        counts=True,
        across=True,
    ),
    Filter(
        "mentions",
        "automod",
        "mentions_enabled",
        "📣",
        "Mass pings",
        "{mentions_count} or more mentions in one message.",
        "automod.mass_mentions",
        ("mentions_count",),
    ),
    Filter(
        "caps",
        "automod",
        "caps_enabled",
        "🔠",
        "Caps",
        "{caps_percent}% or more of a message in CAPITALS. "
        "Messages with fewer than 10 letters never count.",
        "automod.caps",
        ("caps_percent",),
    ),
    Filter(
        "words",
        "cleanup",
        "words_enabled",
        "🚫",
        "Blocked words",
        "Messages with a word from your list.",
        "cleanup.prohibited_words",
    ),
    Filter(
        "pictures",
        "image_moderation",
        "enabled",
        "🖼️",
        "Pictures",
        "Pictures are sent to OpenAI to be checked.",
        "image_moderation",
    ),
)
BY_KEY: Mapping[str, Filter] = {f.key: f for f in FILTERS}


def of_list(one: word_lists.WordList) -> Filter:
    """A server's own word list as a filter."""
    count = "its 1 word" if len(one.words) == 1 else f"its {len(one.words)} words"
    return Filter(
        one.key,
        "word_list",
        f"{one.key}_enabled",
        "📃",
        one.name,
        f"Messages with one of {count}." if one.words else "It has no words yet.",
        "cleanup.word_list",
    )


async def filters_of(guild_id: int) -> tuple[Filter, ...]:
    """Every filter of a server: the ones all servers have, then its own word lists."""
    return (*FILTERS, *(of_list(one) for one in await word_lists.lists_of(guild_id)))


async def filters_named(guild_id: int, names: Collection[str]) -> tuple[Filter, ...]:
    """:func:`filters_of`, reading the lists only when one of *names* is about a list."""
    if any(name.startswith(word_lists.PREFIX) for name in names):
        return await filters_of(guild_id)
    return FILTERS


_AUTOMOD = tuple(f for f in FILTERS if f.feature == "automod")
#: The ones that can catch a message by themselves.
_RULES = tuple(f for f in _AUTOMOD if not f.within)
_ACTION_OF_RULE = {f.rule: f.action for f in _RULES}


@dataclass(frozen=True)
class Decision:
    """Whether a filter works in a place, and whose choice that is."""

    on: bool
    source: Source


def about(f: Filter, numbers: Any) -> str:
    """What *f* catches, in one sentence, with the numbers of a server's policy."""
    return f.about.format_map(vars(numbers))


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


def follow(whole: Decision, part: Decision) -> Decision:
    """The decision for a filter that is a part of another: nothing without that one."""
    if whole.on:
        return part
    return Decision(False, "skipped" if whole.source == "skipped" else "within")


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


def with_own_values(
    policy: AutomodPolicy, values: filter_places.PlaceValues, channel: Any
) -> AutomodPolicy:
    """*policy* with the actions and numbers that *channel* or its category has."""
    if not values:
        return policy
    channel_id, category_id = command_routing.place_of(channel)
    own = {}
    for name in (name for f in _RULES for name in f.place_settings):
        found = filter_places.nearest(
            values, name, channel_id=channel_id, category_id=category_id
        )
        if found is not None:
            own["spam_window_here" if name == "spam_window_seconds" else name] = found[
                0
            ]
    return dataclasses.replace(policy, **own) if own else policy


async def words_action_in(
    guild_id: int, channel: Any, server: str, name: str = "words_action"
) -> str:
    """What happens to a blocked word in *channel*, when the server's choice is *server*.

    *name* is the setting of another word list.
    """
    channel_id, category_id = command_routing.place_of(channel)
    found = filter_places.nearest(
        await filter_places.values_or_none(guild_id),
        name,
        channel_id=channel_id,
        category_id=category_id,
    )
    return server if found is None else str(found[0])


async def set_values(
    guild: Any,
    member: Any,
    *,
    scope_type: str,
    scope_id: int,
    values: Mapping[str, Any],
) -> dict[str, Any]:
    """Save a place's own actions and numbers; ``None`` is "same as above".

    The caller has checked that *member* is an administrator. Returns what puts it back.
    """
    filters = await filters_named(guild.id, values)
    allowed = {name for f in filters for name in f.place_settings}
    if values.keys() - allowed:
        raise filter_places.FilterValueError("that can not be different for one place")
    return dict(
        await filter_places.write(
            guild_id=guild.id,
            scope_type=scope_type,
            scope_id=scope_id,
            values=values,
            actor_id=member.id,
        )
    )


async def automod_in(
    guild_id: int, channel: Any, policy: AutomodPolicy
) -> AutomodPolicy:
    """*policy* with only the filters that work in *channel*.

    Raises when the choices can not be read; the caller then leaves the message alone.
    """
    rules = await command_routing.get_filter_rules(guild_id)
    policy = with_own_values(
        policy, await filter_places.values_or_none(guild_id), channel
    )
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


def action_of(policy: AutomodPolicy, rule: str) -> str:
    """What the filter behind *rule* does in this server."""
    return str(getattr(policy, _ACTION_OF_RULE.get(rule, ""), "warn"))


def removing_first(policy: AutomodPolicy) -> tuple[AutomodPolicy, ...]:
    """*policy* in two: the filters that remove, then those that only tell staff.

    No filter is in both, so nothing is counted twice.
    """
    told = {
        f.setting
        for f in _RULES
        if getattr(policy, f.action) == "staff" and getattr(policy, f.setting)
    }
    if not told:
        return (policy,)
    removes = dataclasses.replace(policy, **dict.fromkeys(told, False))
    tells = dataclasses.replace(
        policy, **{f.setting: False for f in _RULES if f.setting not in told}
    )
    return (removes, tells)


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


async def list_works_in(guild_id: int, channel: Any, one: word_lists.WordList) -> bool:
    """Whether the word list *one* counts in *channel*."""
    try:
        rules = await command_routing.get_filter_rules(guild_id)
    except Exception:  # noqa: BLE001 — a list may only work in chosen channels
        logger.warning("filters: choices of guild %s unreadable", guild_id)
        return False
    return _in(channel, one.key, one.enabled, rules)


async def words_to_sweep(guild_id: int, channel: Any) -> list[str]:
    """The words of the lists that remove messages in *channel*, for old messages.

    Without single letters: those would take nearly everything along.
    """
    found: set[str] = set()
    for one in await word_lists.for_messages(guild_id):
        if await list_works_in(guild_id, channel, one):
            name = of_list(one).action
            action = await words_action_in(guild_id, channel, one.action, name)
            if action != "staff":
                found.update(
                    word for word in one.words if not word_lists.is_broad(word)
                )
    return sorted(found)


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


async def start_without_staff(guild: Any, actor: Any, actor_type: str) -> None:
    """A server that starts with the filters now does not have its staff filtered.

    Called when the message filters are switched on for the first time ever. A server
    that already used blocked words or pictures keeps what it had. Never raises.
    """
    from services.settings_mutation import SettingsMutationPipeline
    from services.settings_resolution import resolve_setting
    from utils import db

    try:
        known = await resolve_setting(guild.id, "automod", "skip_staff")
        if known is None or known.provenance != "default":
            return
        if await db.get_prohibited_words(guild.id):
            return
        if await word_lists.lists_of(guild.id):
            return
        pictures = await resolve_setting(guild.id, "image_moderation", "enabled")
        if pictures is not None and pictures.provenance != "default":
            return
        await SettingsMutationPipeline().set_value(
            guild, "automod", "skip_staff", True, actor, actor_type=actor_type
        )
    except Exception:  # noqa: BLE001 — the switch itself is saved already
        logger.exception("filters: staff default not saved for guild %s", guild.id)


async def idle_channels(guild: Any, policy: AutomodPolicy) -> frozenset[int]:
    """The text channels where no message filter works."""
    found = set()
    for channel in guild.text_channels:
        if not (await automod_in(guild.id, channel, policy)).any_rule_enabled:
            found.add(channel.id)
    return frozenset(found)


async def server_state(guild: Any) -> dict[str, Any]:
    """Everything the website and the panel in Discord show about the filters.

    Ids are text: a browser rounds numbers this large.
    """
    from services import (
        automod_config,
        filter_actions,
        image_moderation_config,
        server_logging,
    )
    from services.settings_resolution import resolve_value
    from utils import db

    policy = await automod_config.load_policy(guild.id)
    pictures = await image_moderation_config.load_policy(guild.id)
    rules = await command_routing.get_filter_rules(guild.id)
    values = await filter_places.values_of(guild.id)
    words_on = await resolve_value(guild.id, "cleanup", "words_enabled", True)
    words_do = await resolve_value(guild.id, "cleanup", "words_action", "remove")
    on = {"words": words_on, "pictures": pictures.enabled}
    does = {"words": words_do, "pictures": "warn"}
    texts = {
        f.key: await resolve_value(guild.id, f.feature, f.text, "") for f in FILTERS
    }
    lists = {one.key: one for one in await word_lists.lists_of(guild.id)}
    for key, one in lists.items():
        on[key], does[key], texts[key] = one.enabled, one.action, one.member_text
    filters = (*FILTERS, *(of_list(one) for one in lists.values()))
    known = {f.key for f in filters}
    settings = {name for f in filters for name in f.place_settings}
    staff_log = await server_logging.is_enabled(guild.id) and (
        await server_logging.resolve_log_channel(guild, "mod") is not None
    )
    return {
        "main": policy.enabled,
        "filters": [
            {
                "key": f.key,
                "feature": f.feature,
                "setting": f.setting,
                "emoji": f.emoji,
                "name": f.name,
                "about": f.about,
                "on": bool(on.get(f.key, getattr(policy, f.setting, False))),
                "action": does.get(f.key) or getattr(policy, f.action),
                "action_setting": None if f.key == "pictures" or f.within else f.action,
                "within": f.within or None,
                "numbers": {name: getattr(policy, name) for name in f.numbers},
                "place_settings": list(f.place_settings),
                "text": texts[f.key],
                "text_setting": None if f.within else f.text,
                "our_text": filter_actions.our_text(f.rule),
                # Only a server's own list has these.
                "words": list(lists[f.key].words) if f.key in lists else None,
                "letters": f.key in lists and lists[f.key].broad,
            }
            for f in filters
        ],
        # Lists to start from, without the ones that are here already.
        "ready": ready_word_lists.ready_for(one.name for one in lists.values()),
        "choices": [
            {
                "scope": scope,
                "id": str(place),
                "filters": {
                    name.removeprefix(FILTER_PREFIX): on_here
                    for name, on_here in rules.get((scope, place), {}).items()
                    if name.removeprefix(FILTER_PREFIX) in known
                },
                # Those of a deleted list stay saved, for an undo.
                "values": {
                    name: value
                    for name, value in values.get((scope, place), {}).items()
                    if name in settings
                },
            }
            for scope, place in dict.fromkeys([*rules, *values])
        ],
        "skipped": {
            "automod": sorted(str(i) for i in policy.exempt_channel_ids),
            "image_moderation": sorted(str(i) for i in pictures.exempt_channel_ids),
        },
        "skip_roles": {
            "automod": sorted(str(i) for i in policy.exempt_role_ids),
            "image_moderation": sorted(str(i) for i in pictures.exempt_role_ids),
        },
        "skip_staff": await resolve_value(guild.id, "automod", "skip_staff", False),
        "tell_member": await resolve_value(guild.id, "automod", "tell_member", True),
        "words": sorted(await db.get_prohibited_words(guild.id)),
        "strict": await db.get_wordfilter_strict(guild.id),
        "picture_kinds": {
            name: getattr(pictures, name)
            for name in (
                "sexual_enabled",
                "violence_enabled",
                "hate_enabled",
                "harassment_enabled",
                "threshold_percent",
            )
        },
        "staff_log": staff_log,
    }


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

    unknown = choices.keys() - {f.key for f in await filters_named(guild.id, choices)}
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
            keys = [f.key for f in FILTERS if f.feature == feature and not f.within]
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
    "about",
    "action_of",
    "automod_in",
    "choose",
    "decide",
    "filters_named",
    "filters_of",
    "follow",
    "idle_channels",
    "list_works_in",
    "of_list",
    "pictures_work_in",
    "removing_first",
    "server_state",
    "set_values",
    "skips_staff",
    "start_without_staff",
    "without_counting",
    "with_own_values",
    "words_action_in",
    "words_to_sweep",
    "words_work_in",
]
