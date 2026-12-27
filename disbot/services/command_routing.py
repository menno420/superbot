"""Command routing — per-channel feature on/off (decision + mutation owner).

:func:`switched_off` is the one decision: it walks ``channel → category →
guild → default-true``, so absence of any policy row leaves a feature on.
Everything that honours the choice asks it: both command gates
(``cogs.bootstrap_access_cog``), governance visibility (help, hub buttons,
permanent buttons) and the message pipeline. Rows are cached per guild;
:func:`set_policy` and :func:`set_place` drop that cache.

This module is also the **canonical mutation owner** for routing rows:
:func:`set_policy` reads the old row, performs the write, emits the
``audit.action_recorded`` companion with the real previous value, and
returns a typed :class:`RoutingMutationResult`.  Callers (the Final
Review dispatcher's ``set_cog_routing`` arm, any future panel) consume
the result; they must not call :mod:`utils.db.command_routing` writers
directly, and they no longer own mutation IDs or audit emission.
:func:`set_place` is its sibling for several features of one channel or category
at once, and the only one that can remove a choice again.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import discord

from services.audit_events import emit_audit_action
from utils.db import command_routing as db
from utils.feature_cards import feature_name
from utils.guild_config_accessors import TypedAccessor
from utils.subsystem_registry import (
    COMMAND_TO_SUBSYSTEM,
    SUBSYSTEMS,
)

logger = logging.getLogger("bot.services.command_routing")

# Never switched off here: the way back must stay open, and the AI has its own
# per-channel page, which has to stay true.
ALWAYS_ON = frozenset({"help", "settings", "admin", "ai"})

# Hubs that are only a menu over their children. Turning one off means its
# children; economy and moderation are features themselves, so they are not here.
GROUPS = frozenset({"games", "community", "utility"})

# Protection. Nobody switches it off for one channel or category by accident; the
# choice for the whole server is made elsewhere.
PROTECTION = frozenset(
    {"moderation", "automod", "image_moderation", "cleanup", "security", "logging"},
)

# Works for the server as a whole, so there is nothing to choose per channel.
SERVER_WIDE = frozenset(
    {
        "role",
        "welcome",
        "counters",
        "server_management",
        "channel",
        "diagnostic",
        "ux_lab",
    },
)

# Message stages that belong to a feature. Protection (automod, image
# moderation, cleanup) is left out on purpose: it keeps working everywhere.
STAGE_FEATURES = {
    "xp": "xp",
    "uwulock": "uwulock",
    "swearjar": "swearjar",
    "counting": "counting",
    "chain": "chain",
    "four_twenty": "four_twenty",
    "rps_tournament": "rps_tournament",
    "btd6_assistant": "btd6",
}

# Cogs whose name does not start with the key of the feature they belong to.
_COG_FEATURES = {
    "ParagonCog": "btd6",
    "RockPaperScissorsCog": "rps_tournament",
    "StarboardCog": "community",
}

# A row with this in front of its name is a choice about one automatic filter
# (:mod:`services.message_filters`). It lives in the same table and follows the same
# rule, the nearest choice wins, but nothing that asks about features sees it.
FILTER_PREFIX = "filter:"

# (scope_type, scope_id) → feature → on?
RoutingRules = dict[tuple[str, int | None], dict[str, bool]]


@dataclass(frozen=True)
class SwitchedOff:
    """Which feature's choice, at which scope, turns something off."""

    feature: str
    scope: str


@dataclass(frozen=True)
class RoutingMutationResult:
    """Outcome of a routing-policy write.

    ``old_enabled`` is ``None`` when no policy row existed for the scope
    before this write (the scope was riding the default-true chain).
    ``audit_emitted`` carries :func:`emit_audit_action`'s publish-accepted
    flag (best-effort; the DB write is already committed either way).
    """

    mutation_id: str
    guild_id: int
    scope_type: str
    scope_id: int | None
    cog_name: str
    old_enabled: bool | None
    new_enabled: bool
    audit_emitted: bool


@dataclass(frozen=True)
class PlaceMutationResult:
    """What :func:`set_place` changed; ``None`` in ``before`` is "no own choice"."""

    mutation_id: str | None
    before: dict[str, bool | None]
    after: dict[str, bool | None]


def _enabled_label(enabled: bool | None) -> str | None:
    if enabled is None:
        return None
    return "enabled" if enabled else "disabled"


def _feature_key(cog_name: str) -> str:
    """What a row is about: a feature, or one cog of a feature split over several.

    The setup page writes feature keys, the website writes cog class names.
    """
    if cog_name in SUBSYSTEMS:
        return cog_name
    from core.runtime.command_surface_ledger import cog_name_to_subsystem

    return cog_name_to_subsystem(cog_name) or cog_name


def _feature_of(cog_name: str) -> str | None:
    """The feature a feature key or cog class name belongs to."""
    if cog_name in SUBSYSTEMS:
        return cog_name
    from core.runtime.command_surface_ledger import cog_feature_key

    return _COG_FEATURES.get(cog_name) or cog_feature_key(cog_name)


def stays_on(cog_name: str) -> bool:
    """Whether turning ``cog_name`` off would do nothing."""
    feature = _feature_of(cog_name)
    return feature is None or feature in ALWAYS_ON


def is_protection(cog_name: str) -> bool:
    """Whether ``cog_name`` belongs to what keeps a server safe."""
    return cog_name.startswith(FILTER_PREFIX) or _feature_of(cog_name) in PROTECTION


def place_features() -> list[str]:
    """Every feature that can be chosen for one channel or category."""
    fixed = ALWAYS_ON | PROTECTION | SERVER_WIDE
    return [
        key
        for key, meta in SUBSYSTEMS.items()
        if key not in fixed and meta.get("visibility_mode", "normal") != "internal"
    ]


def _written_at(row: dict[str, Any]) -> float:
    when = row.get("updated_at")
    return when.timestamp() if when is not None else 0.0


def _is_filter(row: Mapping[str, Any]) -> bool:
    return str(row["cog_name"]).startswith(FILTER_PREFIX)


def _load_rules(
    guild_id: int, *, filters: bool = False
) -> Callable[[], Awaitable[RoutingRules]]:
    async def _load() -> RoutingRules:
        rules: RoutingRules = {}
        # Oldest first: where both names of a feature have a row, the last one counts.
        for row in sorted(await db.list_for_guild(guild_id), key=_written_at):
            if _is_filter(row) is not filters:
                continue
            at = (str(row["scope_type"]), row["scope_id"])
            rules.setdefault(at, {})[_feature_key(str(row["cog_name"]))] = bool(
                row["enabled"],
            )
        return rules

    return _load


_rules: TypedAccessor[RoutingRules] = TypedAccessor("command_routing", _load_rules)
_filter_rules: TypedAccessor[RoutingRules] = TypedAccessor(
    "command_routing_filters",
    lambda guild_id: _load_rules(guild_id, filters=True),
)


def _forget(guild_id: int) -> None:
    """Drop what is remembered about a server's choices, after a write."""
    # Help, hubs and permanent buttons read the choice through governance.
    from governance.cache import invalidate_guild_cache

    _rules.invalidate(guild_id)
    _filter_rules.invalidate(guild_id)
    invalidate_guild_cache(guild_id)


def nearest(
    rules: RoutingRules,
    names: Sequence[str],
    *,
    channel_id: int | None,
    category_id: int | None,
) -> SwitchedOff | bool | None:
    """The choice closest to a place: ``True``, what turns it off, or ``None``.

    Channel, then category, then server. Within one of them the first of *names* wins.
    """
    for scope, scope_id in (
        ("channel", channel_id),
        ("category", category_id),
        ("guild", None),
    ):
        if scope != "guild" and scope_id is None:
            continue
        here = rules.get((scope, scope_id), {})
        chosen = next((name for name in names if name in here), None)
        if chosen is not None:
            return True if here[chosen] else SwitchedOff(chosen, scope)
    return None


def switched_off(
    rules: RoutingRules,
    feature: str,
    *,
    channel_id: int | None,
    category_id: int | None,
    cog: str | None = None,
) -> SwitchedOff | None:
    """What turns ``feature`` off in this place, or ``None`` when it is on.

    The most specific scope wins; within one scope the feature's own choice
    beats its group's (and ``cog``, the one it is asked for, beats both). A feature is also off where one it cannot work without
    is off.
    """
    if not rules or feature in ALWAYS_ON:
        return None
    meta = SUBSYSTEMS.get(feature) or {}
    names = [cog, feature] if cog else [feature]
    if meta.get("parent_hub") in GROUPS:
        names.append(str(meta["parent_hub"]))
    own = nearest(rules, names, channel_id=channel_id, category_id=category_id)
    if isinstance(own, SwitchedOff):
        return own
    for needed in meta.get("dependencies") or ():
        blocked = switched_off(
            rules,
            needed,
            channel_id=channel_id,
            category_id=category_id,
        )
        if blocked is not None:
            return blocked
    return None


async def get_rules(guild_id: int) -> RoutingRules:
    """Every on/off choice of ``guild_id`` (cached). Raises when unreadable."""
    return await _rules.get(guild_id)


async def get_filter_rules(guild_id: int) -> RoutingRules:
    """Every choice about an automatic filter for one place (cached)."""
    return await _filter_rules.get(guild_id)


async def rules_or_empty(guild_id: int) -> RoutingRules:
    """:func:`get_rules` for live paths: an unreadable choice restricts nothing."""
    try:
        return await get_rules(guild_id)
    except Exception as exc:  # noqa: BLE001 — a failed read must not stop every command
        logger.warning(
            "command_routing: choices of guild %s could not be read; "
            "treating every feature as on: %s",
            guild_id,
            exc,
        )
        return {}


async def is_cog_enabled(
    *,
    guild_id: int,
    cog_name: str,
    channel_id: int | None,
    category_id: int | None,
) -> bool:
    """Return whether ``cog_name`` (a feature or a cog) is on in the given place."""
    rules = await get_rules(guild_id)
    return (
        switched_off(
            rules,
            _feature_of(cog_name) or cog_name,
            channel_id=channel_id,
            category_id=category_id,
            cog=_feature_key(cog_name),
        )
        is None
    )


def place_of(channel: Any) -> tuple[int | None, int | None]:
    """``(channel_id, category_id)`` of a channel; a thread counts as its parent."""
    if isinstance(channel, discord.Thread):
        return channel.parent_id, getattr(channel.parent, "category_id", None)
    return getattr(channel, "id", None), getattr(channel, "category_id", None)


def _cog_of_command(command: Any) -> str | None:
    cog = getattr(command, "cog", None) or getattr(command, "binding", None)
    return type(cog).__name__ if cog is not None else None


def feature_of_command(command: Any) -> str | None:
    """The feature a prefix or slash command belongs to, or ``None``.

    Subcommands belong where their first word does; a command the registry does
    not list belongs to its cog's feature.
    """
    words = str(getattr(command, "qualified_name", "") or "").split()
    if words and words[0] in COMMAND_TO_SUBSYSTEM:
        return str(COMMAND_TO_SUBSYSTEM[words[0]])
    name = _cog_of_command(command)
    return _feature_of(name) if name else None


async def command_refusal(
    command: Any,
    channel: Any,
    member: Any,
    *,
    everywhere: bool = False,
) -> str | None:
    """Why ``command`` may not run in ``channel``, in words; ``None`` when it may.

    ``everywhere``: only a choice for the whole server counts
    (:mod:`services.command_reach`).
    """
    feature = feature_of_command(command)
    if feature is None:
        return None
    return await feature_refusal(
        feature,
        channel,
        member,
        cog=_cog_of_command(command),
        everywhere=everywhere,
    )


async def feature_refusal(
    feature: str,
    channel: Any,
    member: Any,
    *,
    cog: str | None = None,
    everywhere: bool = False,
) -> str | None:
    """Why ``feature`` may not be used in ``channel``, in words; ``None`` when it may."""
    guild = getattr(channel, "guild", None)
    if guild is None:
        return None
    rules = await rules_or_empty(guild.id)
    channel_id, category_id = (None, None) if everywhere else place_of(channel)
    off = switched_off(
        rules,
        feature,
        channel_id=channel_id,
        category_id=category_id,
        cog=cog,
    )
    if off is None:
        return None
    label = feature_name(off.feature if off.feature in SUBSYSTEMS else feature)
    # Generic policy text cannot certify a route or its response audience.
    nowhere = off.scope == "guild"
    where = "in this server" if nowhere else "in this channel"
    text = f"🔇 **{label}** is turned off {where}."
    perms = getattr(member, "guild_permissions", None)
    if getattr(perms, "administrator", False):
        text += " You can change this with `!setupadvanced` → **Features per channel**."
    return text


def _public_text_channel(guild: Any, room: Any) -> bool:
    """A temporary prefix reply is visible to more than the requester."""
    if not isinstance(room, discord.TextChannel) or room.guild is not guild:
        return False
    if room.type is not discord.ChannelType.text or room.is_nsfw():
        return False
    if room.category_id is not None and (
        not isinstance(room.category, discord.CategoryChannel)
        or room.category.guild is not guild
        or room.category.id != room.category_id
        or room.category.is_nsfw()
    ):
        return False
    public = room.permissions_for(guild.default_role)
    if not public.view_channel or not public.send_messages:
        return False
    # Skip exceptions to audience-wide visibility, even for privileged requesters.
    return not any(
        overwrite.view_channel is False for overwrite in room.overwrites.values()
    )


async def fishing_destination(
    ctx: Any, *, visited: frozenset[int] = frozenset()
) -> int | None:
    """One explicit, independently admitted public destination for a refused cast."""
    from core.runtime import guild_resources
    from core.runtime.command_access import AccessMode
    from governance import GovernanceContext, get_visible_subsystems
    from services import fishing_workflow
    from services.action_access import resolve_action_access
    from utils.guild_config_accessors import get_command_access_policy

    guild, origin, member = ctx.guild, ctx.channel, ctx.author
    if (
        guild is None
        or member.guild is not guild
        or guild_resources.resolve_member(guild, member.id) is not member
        or origin.guild is not guild
        or guild_resources.resolve_channel(guild, channel_id=origin.id) is not origin
        or ctx.bot.get_guild(guild.id) is not guild
        or ctx.bot.get_command("fish") is not ctx.command
        or feature_of_command(ctx.command) != "fishing"
    ):
        return None
    rules = await get_rules(guild.id)
    cog = _cog_of_command(ctx.command)
    if switched_off(rules, "fishing", channel_id=None, category_id=None, cog=cog):
        return None
    policy = await get_command_access_policy(guild.id)

    selected = policy.mode == AccessMode.SELECTED_CHANNELS.value
    if policy.mode not in (
        None,
        AccessMode.ALL_CHANNELS.value,
        AccessMode.SELECTED_CHANNELS.value,
    ):
        return None
    explicit = {
        key
        for (kind, key), choices in rules.items()
        if kind == "channel"
        and key
        and any(choices.get(name) is True for name in ("fishing", "games", cog) if name)
    }
    admitted = set(policy.allowed_channels) if selected else set()
    ids = ((admitted if selected else explicit) - visited) - {origin.id}
    if not ids:
        return None
    server = GovernanceContext(
        guild_id=guild.id, member=member, role_ids={r.id for r in member.roles}
    )
    if "fishing" not in await get_visible_subsystems(server):
        return None
    ready = False
    for channel_id in sorted(ids, key=lambda i: (i not in explicit, i))[:24]:
        room = guild_resources.resolve_channel(guild, channel_id=channel_id)
        if (
            room is None
            or room.id != channel_id
            or not _public_text_channel(guild, room)
        ):
            continue
        if not ready:
            ready = await fishing_workflow.can_start_cast(member.id, guild.id)
            if not ready:
                return None
        result = await resolve_action_access(ctx.bot, member, room, "fish")
        if result.available is not True:
            continue
        # Avoid recommending a once-explicit choice after a mid-request edit.
        if rules != await get_rules(
            guild.id
        ) or policy != await get_command_access_policy(guild.id):
            return None
        # A channel can disappear or become private while the reads above await.
        if (
            guild_resources.resolve_channel(guild, channel_id=channel_id) is room
            and guild_resources.resolve_member(guild, member.id) is member
            and ctx.bot.get_command("fish") is ctx.command
            and ctx.command.enabled
            and _public_text_channel(guild, room)
            and (member.id, guild.id) not in fishing_workflow.active_casts
        ):
            return channel_id
    return None


async def with_fishing_destination(ctx: Any, feedback: str) -> str:
    """Enrich an existing denial only. No sending, retrying or invoking commands."""
    if (
        not feedback
        or getattr(getattr(ctx, "command", None), "qualified_name", None) != "fish"
    ):
        return feedback
    try:
        channel_id = await fishing_destination(ctx)
    except Exception:
        logger.debug("Fishing destination unavailable", exc_info=True)
        return feedback
    if channel_id is None:
        return feedback
    return f"{feedback} Try <#{channel_id}> for `!fish`."


async def set_policy(
    *,
    guild_id: int,
    scope_type: str,
    scope_id: int | None,
    cog_name: str,
    enabled: bool,
    actor_id: int | None,
    actor_type: str = "user",
) -> RoutingMutationResult:
    """Upsert a routing policy row — the canonical routing write.

    Owns the full mutation: reads the old row (for a real
    ``prev_value`` in the audit trail), performs the upsert, emits the
    ``audit.action_recorded`` companion (best-effort — emission failure
    is logged inside :func:`emit_audit_action` and surfaced via
    ``audit_emitted``, never raised; the committed write stands), and
    returns the typed result.  Every routing write — the Final Review
    dispatcher today, any future operator panel — goes through here so
    no caller can write silently or lose the previous state.
    """
    old_row = await db.get_one(guild_id, scope_type, scope_id, cog_name)
    old_enabled = bool(old_row["enabled"]) if old_row is not None else None

    await db.set_one(
        guild_id=guild_id,
        scope_type=scope_type,
        scope_id=scope_id,
        cog_name=cog_name,
        enabled=enabled,
        actor_id=actor_id,
    )
    _forget(guild_id)

    mutation_id = str(uuid.uuid4())
    audit_emitted = await emit_audit_action(
        mutation_id=mutation_id,
        subsystem="cog_routing",
        mutation_type="set_cog_routing",
        target=(
            f"{scope_type}:{scope_id if scope_id is not None else 'guild'}:{cog_name}"
        ),
        scope=scope_type,
        guild_id=guild_id,
        prev_value=_enabled_label(old_enabled),
        new_value=_enabled_label(enabled),
        record=(old_enabled, enabled),
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=datetime.now(tz=timezone.utc),
    )
    return RoutingMutationResult(
        mutation_id=mutation_id,
        guild_id=guild_id,
        scope_type=scope_type,
        scope_id=scope_id,
        cog_name=cog_name,
        old_enabled=old_enabled,
        new_enabled=enabled,
        audit_emitted=audit_emitted,
    )


def _choices_in_words(choices: Mapping[str, bool | None]) -> str:
    said = {True: "on", False: "off", None: "no choice"}
    text = ", ".join(
        f"{key.removeprefix(FILTER_PREFIX)} {said[on]}"
        for key, on in sorted(choices.items())
    )
    return text if len(text) <= 900 else f"{text[:899]}…"


async def set_place(
    *,
    guild_id: int,
    scope_type: str,
    scope_id: int,
    choices: Mapping[str, bool | None],
    actor_id: int | None,
    actor_type: str = "user",
    what: str = "features",
) -> PlaceMutationResult:
    """Choose several features for one channel or category in one go.

    ``None`` removes the choice, so the place follows its category or the server
    again. Only what differs is written, in one transaction and with one audit
    line. ``before`` in the result is what puts it back.
    """
    if scope_type not in ("category", "channel"):
        raise ValueError(f"a place is a category or a channel, not {scope_type!r}")
    # A feature can have two rows here, under its key and under its cog's name.
    rows = [
        (str(row["cog_name"]), bool(row["enabled"]))
        for row in sorted(await db.list_for_guild(guild_id), key=_written_at)
        if row["scope_type"] == scope_type and row["scope_id"] == scope_id
    ]
    now = {_feature_key(name): on for name, on in rows}
    after = {key: on for key, on in choices.items() if now.get(key) is not on}
    before = {key: now.get(key) for key in after}
    if not after:
        return PlaceMutationResult(None, before, after)
    await db.replace_in_scope(
        guild_id=guild_id,
        scope_type=scope_type,
        scope_id=scope_id,
        remove=[name for name, _on in rows if _feature_key(name) in after],
        choices={key: on for key, on in after.items() if on is not None},
        actor_id=actor_id,
    )
    _forget(guild_id)

    mutation_id = str(uuid.uuid4())
    await emit_audit_action(
        mutation_id=mutation_id,
        subsystem="cog_routing",
        mutation_type=f"set_place_{what}",
        target=f"{scope_type}:{scope_id}",
        scope=scope_type,
        guild_id=guild_id,
        prev_value=_choices_in_words(before),
        new_value=_choices_in_words(after),
        record=(before, after),
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=datetime.now(tz=timezone.utc),
    )
    return PlaceMutationResult(mutation_id, before, after)


async def forget_places(guild_id: int, scope_ids: Sequence[int]) -> int:
    """Drop the choices of channels and categories that were deleted in Discord."""
    from services import filter_places

    dropped = await db.delete_places(guild_id, list(scope_ids))
    dropped += await filter_places.forget(guild_id, list(scope_ids))
    if dropped:
        _forget(guild_id)
        logger.info(
            "command_routing: dropped %d choice(s) of deleted channels in guild %s",
            dropped,
            guild_id,
        )
    return dropped


async def forget_deleted_places(bot: Any) -> int:
    """:func:`forget_places` for what was deleted while the bot was away.

    A server the bot can not see right now is left alone: "not there" has to mean that
    the channel is gone, not that Discord has not told us yet.
    """
    from services import filter_places

    gone: dict[int, set[int]] = {}
    for row in [*await db.list_places(), *await filter_places.places()]:
        guild = bot.get_guild(row["guild_id"])
        if guild is None or guild.unavailable or not guild.channels:
            continue
        if guild.get_channel(row["scope_id"]) is None:
            gone.setdefault(guild.id, set()).add(row["scope_id"])
    return sum([await forget_places(guild, sorted(ids)) for guild, ids in gone.items()])


async def list_for_guild(guild_id: int) -> list[dict[str, Any]]:
    """Return every routing row about a feature for ``guild_id``, ordered by scope."""
    return [row for row in await db.list_for_guild(guild_id) if not _is_filter(row)]


async def off_for_server(guild_id: int) -> dict[str, str]:
    """Every feature that is off for the whole server → the feature whose choice did it."""
    rules = await get_rules(guild_id)
    off = {
        key: switched_off(rules, key, channel_id=None, category_id=None)
        for key in SUBSYSTEMS
    }
    return {key: why.feature for key, why in off.items() if why is not None}


def parts_with_a_choice(rules: RoutingRules) -> dict[str, str]:
    """Single cogs of a split feature with a choice of their own → that feature.

    Within one place such a choice beats the feature's (see :func:`switched_off`).
    """
    parts = {key for chosen in rules.values() for key in chosen} - SUBSYSTEMS.keys()
    found = {part: _feature_of(part) for part in sorted(parts)}
    return {part: key for part, key in found.items() if key and not stays_on(part)}


async def parts_off_for_server(guild_id: int) -> list[str]:
    """Single cogs of a split feature that are off for the server by their own choice.

    Such a choice beats the feature's, so the feature's switch can not undo it.
    """
    chosen = (await get_rules(guild_id)).get(("guild", None), {})
    return sorted(key for key, on in chosen.items() if not on and key not in SUBSYSTEMS)


__all__ = [
    "ALWAYS_ON",
    "FILTER_PREFIX",
    "GROUPS",
    "PROTECTION",
    "SERVER_WIDE",
    "STAGE_FEATURES",
    "PlaceMutationResult",
    "RoutingMutationResult",
    "SwitchedOff",
    "command_refusal",
    "feature_refusal",
    "feature_of_command",
    "forget_deleted_places",
    "forget_places",
    "get_filter_rules",
    "get_rules",
    "is_cog_enabled",
    "is_protection",
    "list_for_guild",
    "nearest",
    "parts_with_a_choice",
    "place_features",
    "place_of",
    "rules_or_empty",
    "set_place",
    "set_policy",
    "stays_on",
    "switched_off",
]
