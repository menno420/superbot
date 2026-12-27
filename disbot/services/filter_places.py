"""What an automatic filter does, and from which number, in one channel or category.

The server's settings count everywhere. A channel or category can have its own action and
numbers; the nearest one wins, as with everything per channel:

    channel → category → server

This module owns those rows. Whether a filter works in a place at all is another choice
(:mod:`services.message_filters`), which also says which settings a place can have.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timezone
from typing import Any

from services.audit_events import emit_audit_action
from services.automod_config import ACTIONS, LIMITS
from utils.db import filter_places as db
from utils.guild_config_accessors import TypedAccessor

logger = logging.getLogger("bot.services.filter_places")

Value = str | int
#: ``(scope_type, scope_id)`` → setting → its own value there.
PlaceValues = dict[tuple[str, int], dict[str, Value]]


class FilterValueError(ValueError):
    """A value that can not be saved; ``words`` are for the person choosing."""

    def __init__(self, words: str) -> None:
        super().__init__(words)
        self.words = words


def checked(name: str, value: Any) -> Value:
    """*value* as the setting stores it; ``FilterValueError`` says in words what is wrong."""
    if name.endswith("_action"):
        if value not in ACTIONS:
            raise FilterValueError("choose one of the actions")
        return str(value)
    if name not in LIMITS:
        raise FilterValueError("there is no such setting for one place")
    low, high = LIMITS[name]
    text = str(value).strip()
    if isinstance(value, bool) or not (text.isascii() and text.isdigit()):
        raise FilterValueError(f"it has to be a number from {low} to {high}")
    if not low <= int(text) <= high:
        raise FilterValueError(f"it has to be a number from {low} to {high}")
    return int(text)


def _load(guild_id: int) -> Callable[[], Awaitable[PlaceValues]]:
    async def load() -> PlaceValues:
        found: PlaceValues = {}
        for row in await db.list_for_guild(guild_id):
            try:
                value = checked(row["name"], row["value"])
            except ValueError:
                # Written under older limits: the server's value counts then.
                logger.warning("filter_places: %s ignored", row["name"])
                continue
            at = (str(row["scope_type"]), int(row["scope_id"]))
            found.setdefault(at, {})[row["name"]] = value
        return found

    return load


_values: TypedAccessor[PlaceValues] = TypedAccessor("filter_place_values", _load)


async def values_of(guild_id: int) -> PlaceValues:
    """Every own value of a server's channels and categories (cached)."""
    return await _values.get(guild_id)


async def values_or_none(guild_id: int) -> PlaceValues:
    """:func:`values_of` for live messages: unreadable means the server's values."""
    try:
        return await values_of(guild_id)
    except Exception:  # noqa: BLE001 — a filter must not stop for its exceptions
        logger.warning("filter_places: values of guild %s unreadable", guild_id)
        return {}


def nearest(
    values: PlaceValues,
    name: str,
    *,
    channel_id: int | None,
    category_id: int | None,
) -> tuple[Value, str] | None:
    """The own value closest to a place and whose it is, or ``None`` for the server's."""
    for scope, scope_id in (("channel", channel_id), ("category", category_id)):
        if scope_id is None:
            continue
        value = values.get((scope, scope_id), {}).get(name)
        if value is not None:
            return value, scope
    return None


async def write(
    *,
    guild_id: int,
    scope_type: str,
    scope_id: int,
    values: Mapping[str, Any],
    actor_id: int | None,
) -> dict[str, Value | None]:
    """Save own values for one place; ``None`` is "same as above". What puts it back.

    The caller has checked that the actor is an administrator, and which names the place
    may have. Raises :class:`FilterValueError` before anything is written.
    """
    if scope_type not in ("channel", "category"):
        raise FilterValueError("a place is a channel or a category")
    new = {
        name: None if value is None else checked(name, value)
        for name, value in values.items()
    }
    own = {
        row["name"]: checked(row["name"], row["value"])
        for row in await db.list_for_guild(guild_id)
        if row["scope_type"] == scope_type
        and row["scope_id"] == scope_id
        and row["name"] in new
    }
    before = {name: own.get(name) for name in new}
    changed = {name: value for name, value in new.items() if value != before[name]}
    if not changed:
        return before
    await db.write(
        guild_id=guild_id,
        scope_type=scope_type,
        scope_id=scope_id,
        values={n: None if v is None else str(v) for n, v in changed.items()},
        actor_id=actor_id,
    )
    _values.invalidate(guild_id)
    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="cog_routing",
        mutation_type="set_place_filter_values",
        target=f"{scope_type}:{scope_id}",
        scope=scope_type,
        guild_id=guild_id,
        prev_value=json.dumps({name: before[name] for name in changed}),
        new_value=json.dumps(changed),
        record=({name: before[name] for name in changed}, changed),
        actor_id=actor_id,
        actor_type="user",
        occurred_at=datetime.now(tz=timezone.utc),
    )
    return before


async def forget(guild_id: int, scope_ids: list[int]) -> int:
    """Drop the values of channels and categories that were deleted in Discord."""
    dropped = await db.delete_places(guild_id, scope_ids)
    if dropped:
        _values.invalidate(guild_id)
    return dropped


async def places() -> list[dict[str, Any]]:
    """Every channel and category with a value of its own, in all servers."""
    return await db.list_places()


__all__ = [
    "FilterValueError",
    "PlaceValues",
    "Value",
    "checked",
    "forget",
    "nearest",
    "places",
    "values_of",
    "values_or_none",
    "write",
]
