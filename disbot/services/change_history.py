"""Who changed what in a server, and putting one change back.

Every owner of a saved choice already reports its change through
:func:`services.audit_events.emit_audit_action`. For the kinds in :data:`KINDS` that
also leaves a row here (:func:`record`), with the old and the new value as they are
stored. :func:`undo` gives the old value to the same owner again, which asks for the
rights again, checks, saves and reports: an undo is a change like any other.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from services import change_words
from utils.db import change_history as db
from utils.db.change_history import ConflictError, Restore, restore

logger = logging.getLogger("bot.services.change_history")

#: Where a change is made. The control API says "website" for its own requests.
source: ContextVar[str] = ContextVar("change_source", default="discord")
_undoing: ContextVar[int | None] = ContextVar("change_undo_of", default=None)

FILTERS, FEATURES, SETTINGS, AI = "filters", "features", "settings", "ai"
TOPICS = (FILTERS, FEATURES, SETTINGS, AI)
KINDS = frozenset(
    {
        "set_value",
        "upsert_binding",
        "clear_binding",
        "set_place_filters",
        "set_place_filter_values",
        "set_place_features",
        "set_cog_routing",
        "prohibited_word_add",
        "prohibited_word_remove",
        "wordfilter_strict",
        "set_ai_place",
    }
)
PAGE = 30


class UndoError(Exception):
    """The change can not be put back; ``words`` say why."""

    def __init__(self, words: str) -> None:
        super().__init__(words)
        self.words = words


class ChangedSinceError(Exception):
    """Somebody changed the same thing again; ``now`` is what it is and ``seen`` its key."""

    def __init__(self, now: str, seen: str, later: dict[str, Any] | None) -> None:
        super().__init__(now)
        self.now = now
        self.seen = seen
        self.later = later


def topic_of(subsystem: str, kind: str, target: str) -> str:
    """Under which heading of the page a change goes."""
    if subsystem == "ai":
        return AI
    if kind in ("set_place_features", "set_cog_routing"):
        return FEATURES
    if kind == "set_value":
        words = target.startswith("setting:cleanup.words")
        is_filter = subsystem in ("automod", "image_moderation") or words
        return FILTERS if is_filter else SETTINGS
    return SETTINGS if kind.endswith("_binding") else FILTERS


async def record(
    *,
    guild_id: int | None,
    subsystem: str,
    mutation_type: str,
    target: str,
    before: Any,
    after: Any,
    actor_id: int | None,
    actor_type: str,
) -> None:
    """Remember a saved change. Never raises: the change itself is saved already."""
    if (
        guild_id is None
        or mutation_type not in KINDS
        or actor_type == "backfill"
        or before == after
    ):
        return
    pending = restore.get()
    if pending and pending.committed and pending.entry["target"] == target:
        # The owner's transaction already committed this row.
        return
    try:
        await db.add(
            guild_id=guild_id,
            actor_id=actor_id,
            source=source.get(),
            topic=topic_of(subsystem, mutation_type, target),
            subsystem=subsystem,
            kind=mutation_type,
            target=target,
            before=before,
            after=after,
            undo_of=None if pending else _undoing.get(),
        )
    except Exception:  # noqa: BLE001 — see above
        logger.warning("change_history: a change was not remembered", exc_info=True)


# ---------------------------------------------------------------------------
# In words
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Said:
    """A change for a person: what it was about, and each old and new value."""

    title: str
    changes: tuple[tuple[str, str, str], ...] = ()


def _place(target: str) -> tuple[str, int]:
    scope, _, place = target.partition(":")
    return scope, int(place) if place.isdigit() else 0


def _named(guild: Any, text: str) -> str:
    """*text* with names instead of Discord's codes: a web page can not show those."""
    from core.runtime.guild_resources import (
        resolve_channel,
        resolve_member,
        resolve_role,
    )

    def name(found: re.Match[str]) -> str:
        kind, number = found.group(1), int(found.group(2))
        if kind == "#":
            channel = resolve_channel(guild, channel_id=number, kind="any")
            if channel is None:
                return "a deleted channel"
            is_category = str(getattr(channel, "type", "")) == "category"
            return f"📁 {channel.name}" if is_category else f"#{channel.name}"
        if kind == "@&":
            role = resolve_role(guild, role_id=number)
            return f"@{role.name}" if role else "a deleted role"
        member = resolve_member(guild, number)
        return member.display_name if member else "somebody who left"

    return re.sub(r"<(#|@&|@!?)(\d+)>", name, text)


def person(guild: Any, actor_id: int | None) -> str:
    """The name of who made a change."""
    me = getattr(guild, "me", None)
    if actor_id is None or actor_id == getattr(me, "id", None):
        return "SuperBot"
    return _named(guild, f"<@{actor_id}>")


def _said_value(row: dict[str, Any], key: str, value: Any, above: str) -> str:
    """One stored value of a change, in words."""
    kind = row["kind"]
    if kind == "set_value":
        feature, _, name = row["target"].removeprefix("setting:").partition(".")
        return change_words.setting_value(feature, name, value)
    if kind.endswith("_binding"):
        return "Nothing" if value is None else f"<#{value}>"
    if kind == "set_ai_place":
        return change_words.AI_MODES.get(str(value), above)
    if kind == "wordfilter_strict":
        return "On" if value else "Off"
    if value is None:
        return above if kind != "set_cog_routing" else "On"
    if kind == "set_place_filters":
        return "Filter" if value else "Allow"
    if kind == "set_place_filter_values":
        feature = "cleanup" if key.startswith("words_") else "automod"
        return change_words.setting_value(feature, key, str(value))
    return "On" if value else "Off"


def _parts(row: dict[str, Any]) -> list[tuple[str, Any, Any]]:
    """Each separate choice in a change as ``(key, before, after)``."""
    before, after = row["before"], row["after"]
    if isinstance(after, dict):
        return [(key, (before or {}).get(key), value) for key, value in after.items()]
    return [("", before, after)]


def _part_name(row: dict[str, Any], key: str) -> str:
    from services.command_routing import FILTER_PREFIX
    from services.message_filters import BY_KEY

    if row["kind"] == "set_place_filters":
        known = BY_KEY.get(key.removeprefix(FILTER_PREFIX))
        return known.name if known else key
    if row["kind"] == "set_place_filter_values":
        feature = "cleanup" if key.startswith("words_") else "automod"
        return change_words.setting_name(feature, key)
    return change_words.part_name(key) if key else ""


def say(row: dict[str, Any], guild: Any) -> Said:
    """A change in words, with names for channels and roles."""
    kind, target = row["kind"], row["target"]
    if kind.startswith("prohibited_word"):
        word = row["after"] if kind.endswith("add") else row["before"]
        done = "added" if kind.endswith("add") else "taken off the list"
        return Said(f"Blocked word {done}: {word}")
    if kind == "wordfilter_strict":
        title = "Hidden spellings of blocked words"
    elif kind == "set_value":
        feature, _, name = target.removeprefix("setting:").partition(".")
        title = (
            f"{change_words.part_name(feature)}: "
            f"{change_words.setting_name(feature, name)}"
        )
    elif kind.endswith("_binding"):
        feature, _, name = target.removeprefix("binding:").partition(".")
        title = (
            f"{change_words.part_name(feature)}: "
            f"{change_words.setting_name(feature, name)}"
        )
    elif kind == "set_cog_routing":
        scope, place, feature = (target.split(":", 2) + ["", ""])[:3]
        where = "for the whole server" if scope == "guild" else f"in <#{place}>"
        title = f"{change_words.part_name(feature)} {where}"
    else:
        what = {
            "set_place_features": "Features",
            "set_ai_place": "AI answers",
        }.get(kind, "Automatic filters")
        title = f"{what} in <#{_place(target)[1]}>"
    above = change_words.above_words(target, guild)
    return Said(
        _named(guild, title),
        tuple(
            (
                _part_name(row, key),
                _named(guild, _said_value(row, key, before, above)),
                _named(guild, _said_value(row, key, after, above)),
            )
            for key, before, after in _parts(row)
        ),
    )


# ---------------------------------------------------------------------------
# Putting one back
# ---------------------------------------------------------------------------


async def _now(guild: Any, row: dict[str, Any]) -> Any:
    """What the changed thing is at this moment, in the shape of ``row["after"]``."""
    from services import command_routing, filter_places

    kind, target = row["kind"], row["target"]
    if kind == "set_value":
        from services.settings_mutation import stored_value

        feature, _, name = target.removeprefix("setting:").partition(".")
        return await stored_value(guild.id, feature, name)
    if kind.endswith("_binding"):
        from core.runtime.bindings import get_binding

        feature, _, name = target.removeprefix("binding:").partition(".")
        found = (await get_binding(guild.id, feature, name)).target_id
        return None if found is None else str(found)
    if kind.startswith("prohibited_word"):
        from utils import db as bot_db

        word = row["after"] if kind.endswith("add") else row["before"]
        there = word in await bot_db.get_prohibited_words(guild.id)
        return word if there else None
    if kind == "wordfilter_strict":
        from utils import db as bot_db

        return await bot_db.get_wordfilter_strict(guild.id)
    if kind == "set_cog_routing":
        scope, place, feature = target.split(":", 2)
        at = (scope, int(place) if place.isdigit() else None)
        rules = await command_routing.get_rules(guild.id)
        # Some callers name a cog; the rules are kept by feature.
        return rules.get(at, {}).get(command_routing.feature_key(feature))
    scope, place_id = _place(target)
    if kind == "set_ai_place":
        from services.ai_policy_mutation import place_mode

        return await place_mode(guild.id, scope, place_id)
    if kind == "set_place_filter_values":
        own: dict[str, Any] = dict(
            (await filter_places.values_of(guild.id)).get((scope, place_id), {})
        )
    elif kind == "set_place_filters":
        own = dict(
            (await command_routing.get_filter_rules(guild.id)).get(
                (scope, place_id), {}
            )
        )
    else:
        own = dict(
            (await command_routing.get_rules(guild.id)).get((scope, place_id), {})
        )
    return {key: own.get(key) for key in row["after"]}


async def _put_back(guild: Any, member: Any, row: dict[str, Any]) -> str:
    """Give the old value to the owner of this kind of change. A warning, or ""."""
    kind, target, before = row["kind"], row["target"], row["before"]
    if kind == "set_value":
        return await _setting_back(guild, member, target, before)
    if kind.endswith("_binding"):
        from services import channel_slots

        feature, _, name = target.removeprefix("binding:").partition(".")
        try:
            await channel_slots.choose(
                guild, feature, name, int(before) if before else None, member
            )
        except channel_slots.ChannelSlotError as refused:
            raise UndoError(refused.words) from refused
        return ""
    if kind.startswith("prohibited_word") or kind == "wordfilter_strict":
        from services import prohibited_words_service as words

        if kind == "wordfilter_strict":
            await words.set_wordfilter_strict(
                guild.id, bool(before), actor_id=member.id
            )
        elif before is None:
            removed = await words.remove_prohibited_word(
                guild.id, row["after"], actor_id=member.id
            )
            if not removed:
                raise UndoError("it is like that already")
        elif not await words.add_prohibited_word(guild.id, before, actor_id=member.id):
            raise UndoError("it is like that already")
        return ""
    from services import command_routing

    if kind == "set_cog_routing":
        scope, place, feature = target.split(":", 2)
        if scope != "guild":
            feature = command_routing.feature_key(feature)
            _keeps_protection({feature: before})
            _still_there(guild, int(place))
            await command_routing.set_place(
                guild_id=guild.id,
                scope_type=scope,
                scope_id=int(place),
                choices={feature: before},
                actor_id=member.id,
            )
            return ""
        await command_routing.set_policy(
            guild_id=guild.id,
            scope_type="guild",
            scope_id=None,
            cog_name=feature,
            # Without a choice for the server a feature is on.
            enabled=before is not False,
            actor_id=member.id,
        )
        return ""
    scope, place_id = _place(target)
    _still_there(guild, place_id)
    if kind == "set_place_filter_values":
        from services import filter_places, message_filters

        try:
            await message_filters.set_values(
                guild, member, scope_type=scope, scope_id=place_id, values=before
            )
        except filter_places.FilterValueError as wrong:
            raise UndoError(wrong.words) from wrong
    else:
        if kind == "set_place_features":
            _keeps_protection(before)
        await command_routing.set_place(
            guild_id=guild.id,
            scope_type=scope,
            scope_id=place_id,
            choices=before,
            actor_id=member.id,
            what=kind.removeprefix("set_place_"),
        )
    return ""


def _keeps_protection(choices: Mapping[str, bool | None]) -> None:
    """The website never switches protection off for one place, so an undo neither."""
    from services.command_routing import is_protection

    for feature, on in choices.items():
        if on is False and is_protection(feature):
            name = change_words.part_name(feature)
            raise UndoError(f"{name} can not be switched off for one place here")


def _still_there(guild: Any, place_id: int) -> None:
    from core.runtime.guild_resources import resolve_channel

    if resolve_channel(guild, channel_id=place_id, kind="any") is None:
        raise UndoError("that channel is no longer there")


async def _setting_back(guild: Any, member: Any, target: str, before: Any) -> str:
    from services.settings_mutation import SettingsMutationPipeline, save_warning

    feature, _, name = target.removeprefix("setting:").partition(".")
    if name.endswith("_channel") and str(before or "").isdigit() and int(before):
        _still_there(guild, int(before))
    pipeline = SettingsMutationPipeline()
    if before is None:
        result = await pipeline.clear_value(guild, feature, name, member)
    else:
        result = await pipeline.set_value(guild, feature, name, before, member)
    return save_warning(result)


def can_undo(row: dict[str, Any]) -> bool:
    """Whether the page offers to put this kind of change back."""
    if row["kind"] not in KINDS or row["kind"] == "set_ai_place":
        return False
    if not row["kind"].endswith("_binding"):
        return True
    from services.channel_slots import SLOTS

    feature, _, name = row["target"].removeprefix("binding:").partition(".")
    return (feature, name) in SLOTS


async def _snapshot(conn: Any, guild_id: int, row: dict[str, Any]) -> Any:
    """Compare persisted values, never a cached or inherited choice."""
    from services import command_routing, filter_places

    kind, target = row["kind"], row["target"]
    if kind == "set_value":
        from services.settings_mutation import SettingsMutationPipeline

        feature, _, name = target.removeprefix("setting:").partition(".")
        spec = SettingsMutationPipeline()._resolve_spec(feature, name)
        return await db.setting(conn, guild_id, spec.settings_key)
    if kind.endswith("_binding"):
        feature, _, name = target.removeprefix("binding:").partition(".")
        return await db.binding(conn, guild_id, feature, name)
    scope, place, *feature_names = target.split(":")
    values = kind == "set_place_filter_values"
    rows = await db.place(
        conn, guild_id, scope, int(place) if place.isdigit() else None, values=values
    )
    if values:
        own = {
            r["name"]: filter_places.checked(r["name"], r["value"])
            for r in rows
            if r["name"] in row["after"]
        }
    else:
        own = {command_routing.feature_key(r["cog_name"]): r["enabled"] for r in rows}
    if kind == "set_cog_routing":
        return own.get(command_routing.feature_key(feature_names[0]))
    return {key: own.get(key) for key in row["after"]}


def _restore(
    guild: Any,
    member: Any,
    row: dict[str, Any],
    now: Any,
    authorize: Callable[[], bool] | None,
) -> Restore | None:
    kind, target, old = row["kind"], row["target"], row["before"]
    if kind.startswith("prohibited_word") or kind == "wordfilter_strict":
        return None
    if kind == "set_value":
        owner = "setting"
    elif kind.endswith("_binding"):
        owner = "binding"
        kind = "upsert_binding" if old else "clear_binding"
    elif kind == "set_place_filter_values":
        owner = "values"
    else:
        owner = "routing"
        if kind == "set_cog_routing" and target.startswith("guild:"):
            old = old is not False

    async def check(conn: Any, written: bool) -> None:
        actual = await _snapshot(conn, guild.id, row)
        if authorize is not None and not authorize():
            raise UndoError("you no longer have permission to undo this change")
        if not _same(row, actual, old if written else now):
            raise ConflictError

    return Restore(
        guild.id,
        owner,
        dict(
            guild_id=guild.id,
            actor_id=member.id,
            source=source.get(),
            topic=row["topic"],
            subsystem=row["subsystem"],
            kind=kind,
            target=target,
            before=now,
            after=old,
            undo_of=row["id"],
        ),
        check,
    )


async def _conflict(guild: Any, row: dict[str, Any], now: Any) -> ChangedSinceError:
    said = say({**row, "after": now}, guild)
    words = "; ".join(
        f"{name}: {value}" if name else value for name, _, value in said.changes
    )
    if row["kind"].startswith("prohibited_word"):
        words = "on the list" if now else "not on the list"
    key = json.dumps([guild.id, row["id"], now], sort_keys=True)
    return ChangedSinceError(words, key, await _changed_by(guild.id, row, now))


async def undo(
    guild: Any,
    member: Any,
    change_id: int,
    *,
    seen: str | None = None,
    authorize: Callable[[], bool] | None = None,
) -> tuple[Said, str]:
    """Put one change back. What it was, and a warning when only part was saved.

    The caller has checked that *member* is an administrator; the owner of the choice
    checks what it always checks. Raises :class:`ChangedSinceError` when it was changed
    again, unless *seen* is the key of what it is now: then the person knows.
    """
    row = await db.get(guild.id, change_id)
    if row is None:
        raise UndoError("that change is no longer in the history")
    if not can_undo(row):
        raise UndoError("this one can only be changed in Discord")
    now = await _now(guild, row)
    if _same(row, now, row["before"]):
        raise UndoError("it is like that already")
    key = json.dumps([guild.id, row["id"], now], sort_keys=True)
    if (seen is not None and seen != key) or (
        seen is None and not _same(row, now, row["after"])
    ):
        raise await _conflict(guild, row, now)
    if authorize is not None and not authorize():
        raise UndoError("you no longer have permission to undo this change")
    pending = _restore(guild, member, row, now, authorize)
    said = say({**row, "before": now, "after": row["before"]}, guild)
    token = _undoing.set(row["id"])
    active = restore.set(pending)
    try:
        warning = await _put_back(guild, member, row)
    except ConflictError as exc:
        # The writer rolled back. Read the winner outside the old snapshot.
        current = await db.read_current(lambda conn: _snapshot(conn, guild.id, row))
        if _same(row, current, row["before"]):
            raise UndoError("it is like that already") from exc
        raise await _conflict(guild, row, current) from exc
    finally:
        restore.reset(active)
        _undoing.reset(token)
    return said, warning


def _subject(kind: str) -> str:
    """Kinds that change the same thing: adding and removing, choosing and clearing."""
    if kind.endswith("_binding"):
        return "binding"
    return "word" if kind.startswith("prohibited_word") else kind


async def _changed_by(
    guild_id: int, row: dict[str, Any], now: Any
) -> dict[str, Any] | None:
    """The change that made the thing of *row* what it is now, if the history has it."""
    after = row["after"]
    keys = None
    if isinstance(after, dict):
        keys = [key for key, value in after.items() if now.get(key) != value]
    kinds = sorted(k for k in KINDS if _subject(k) == _subject(row["kind"]))
    return await db.last_for(guild_id, row["target"], row["id"], kinds=kinds, keys=keys)


def _same(row: dict[str, Any], one: Any, other: Any) -> bool:
    if row["kind"] == "set_value":
        # An emptied text or list is stored as "" and reads as "nobody had chosen".
        return bool((one or None) == (other or None))
    if row["kind"] == "set_cog_routing" and row["target"].startswith("guild:"):
        return (one is not False) == (other is not False)
    if row["kind"] == "set_ai_place":
        return (one or "inherit") == (other or "inherit")
    return bool(one == other)


async def entries(
    guild: Any,
    *,
    topic: str | None = None,
    actor_id: int | None = None,
    older_than: int | None = None,
) -> dict[str, Any]:
    """One page of the history, ready to show."""
    rows = await db.page(
        guild.id,
        topic=topic if topic in TOPICS else None,
        actor_id=actor_id,
        older_than=older_than,
        limit=PAGE + 1,
    )
    shown = []
    for row in rows[:PAGE]:
        try:
            said = say(row, guild)
        except Exception:  # noqa: BLE001 — one odd row must not take the page away
            logger.warning(
                "change_history: change %s can not be shown", row["id"], exc_info=True
            )
            continue
        shown.append(
            {
                "id": str(row["id"]),
                "topic": row["topic"],
                "title": said.title,
                "changes": [
                    {"name": name, "before": before, "after": after}
                    for name, before, after in said.changes
                ],
                "who": person(guild, row["actor_id"]),
                "at": row["at"].isoformat(),
                "source": row["source"],
                "is_undo": row["undo_of"] is not None,
                "can_undo": can_undo(row),
                "place_ai": row["kind"] == "set_ai_place",
                "undone": (
                    {
                        "who": person(guild, row["undone_by"]),
                        "at": row["undone_at"].isoformat(),
                    }
                    if row.get("undone")
                    else None
                ),
            }
        )
    who = {str(i): person(guild, i) for i in await db.people(guild.id)}
    return {
        "entries": shown,
        "more": str(rows[PAGE - 1]["id"]) if len(rows) > PAGE else None,
        "people": [
            {"id": i, "name": name}
            for i, name in sorted(who.items(), key=lambda p: p[1].lower())
        ],
    }


__all__ = [
    "KINDS",
    "TOPICS",
    "ChangedSinceError",
    "UndoError",
    "entries",
    "person",
    "record",
    "say",
    "source",
    "topic_of",
    "undo",
]
