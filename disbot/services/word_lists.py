"""Named lists of blocked words: "Swearing", "Spoilers", as many as a server needs.

"Blocked words" (:mod:`services.prohibited_words_service`) is the list every server has.
These come next to it. Each one is a filter of its own, with the key ``list:<id>``: it has
a switch for the server, a choice per channel or category, an action and a line for the
member, and :mod:`services.message_filters` decides about it as about any other filter.

This module owns the lists: it checks, saves in one go, and reports every save as one
change that can be put back. Whether hidden spellings count is one choice for all words.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from services.audit_events import emit_audit_action
from services.automod_config import ACTIONS, MAX_TEXT_LENGTH
from utils.db import word_lists as db
from utils.guild_config_accessors import TypedAccessor
from utils.text_obfuscation import STEM_MARKER, deobfuscate, matcher_for

logger = logging.getLogger("bot.services.word_lists")

PREFIX = "list:"
#: With the other filters this still fits in one menu in Discord (25 choices).
MAX_LISTS = 10
MAX_WORDS = 500
MAX_WORD_LENGTH = 100
MAX_NAME_LENGTH = 40

#: Not what somebody wrote as letters: links, mentions, emojis of a server.
_NOT_LETTERS = re.compile(r"https?://\S+|<[^<>\s]{2,}>", re.IGNORECASE)
_LETTERS_NEED_A_CHANNEL = (
    "this list has a single letter. For the whole server that would remove nearly "
    "every message, so choose the channels where the list works"
)


class WordListError(ValueError):
    """A list that can not be saved like this; ``words`` are for the person."""

    def __init__(self, words: str) -> None:
        super().__init__(words)
        self.words = words


@dataclass(frozen=True)
class WordList:
    """One list as it is saved."""

    id: int
    name: str
    words: tuple[str, ...]
    enabled: bool
    action: str
    member_text: str

    @property
    def key(self) -> str:
        """How the filters call it."""
        return f"{PREFIX}{self.id}"

    @property
    def broad(self) -> bool:
        """Whether an entry catches so much that it may not count for a whole server."""
        return any(is_broad(word) for word in self.words)

    def catches(self, text: str, *, strict: bool) -> bool:
        """Whether *text* has one of the words. A single letter counts anywhere."""
        letters = {word for word in self.words if len(word) == 1}
        if letters and letters & set(_NOT_LETTERS.sub(" ", text).casefold()):
            return True
        words = tuple(word for word in self.words if len(word) > 1)
        return bool(words) and matcher_for(words).find(text, strict=strict) is not None


def _stem(word: str) -> str:
    """What is left of *word* to look for, the way strict matching reads it.

    So a wide star is a star, and a letter with something invisible is one letter.
    """
    return deobfuscate(word).strip(f"{STEM_MARKER} ")


def is_broad(word: str) -> bool:
    """Whether *word* is a single letter, with or without a star."""
    return len(_stem(word)) < 2


def _of_row(row: dict[str, Any]) -> WordList:
    return WordList(
        id=int(row["id"]),
        name=str(row["name"]),
        words=tuple(row["words"]),
        enabled=bool(row["enabled"]),
        action=str(row["action"]),
        member_text=str(row["member_text"]),
    )


def _load(guild_id: int) -> Callable[[], Awaitable[tuple[WordList, ...]]]:
    async def load() -> tuple[WordList, ...]:
        found = tuple(_of_row(row) for row in await db.list_for_guild(guild_id))
        _names.update({(guild_id, one.key): one.name for one in found})
        return found

    return load


_lists: TypedAccessor[tuple[WordList, ...]] = TypedAccessor("word_lists", _load)
#: The last known name of every list, also after it is gone: the history still tells
#: about it, and what makes the texts there can not wait for the database.
_names: dict[tuple[int, str], str] = {}


async def lists_of(guild_id: int) -> tuple[WordList, ...]:
    """Every list of a server (cached), the oldest first."""
    return await _lists.get(guild_id)


async def for_messages(guild_id: int) -> tuple[WordList, ...]:
    """:func:`lists_of` for live messages: unreadable is no lists, never an error."""
    try:
        return await lists_of(guild_id)
    except Exception:  # noqa: BLE001 — the other filters still have to look
        logger.warning("word_lists: lists of guild %s unreadable", guild_id)
        return ()


async def get(guild_id: int, list_id: int) -> WordList | None:
    return next((one for one in await lists_of(guild_id) if one.id == list_id), None)


def name_of(guild_id: int | None, key: str) -> str:
    """What the list with this filter key is called, for a text about a change."""
    return _names.get((guild_id or 0, key), "A deleted word list")


# ---------------------------------------------------------------------------
# Checking
# ---------------------------------------------------------------------------


def split(typed: str) -> list[str]:
    """The words in a text field: one per line, or with commas between them."""
    return [word for word in re.split(r"[\n,;]", typed) if word.strip()]


def checked_words(words: Iterable[Any]) -> list[str]:
    """*words* as they are saved: small letters, each once, in order of the alphabet."""
    found = set()
    for given in words:
        if not isinstance(given, str):
            raise WordListError("a word has to be text")
        word = " ".join(given.lower().split())
        if not word:
            continue
        if not _stem(word):
            raise WordListError("a * alone would remove every message")
        if len(word) > MAX_WORD_LENGTH:
            raise WordListError(f"a word has at most {MAX_WORD_LENGTH} letters")
        found.add(word)
    if len(found) > MAX_WORDS:
        raise WordListError(f"a list has at most {MAX_WORDS} words")
    return sorted(found)


def _checked_name(name: Any) -> str:
    text = " ".join(str(name or "").split())
    if not text:
        raise WordListError("give the list a name")
    if len(text) > MAX_NAME_LENGTH:
        raise WordListError(f"a name has at most {MAX_NAME_LENGTH} letters")
    if text.casefold() == "blocked words":
        raise WordListError("there is a list with that name already")
    return text


def _checked_text(text: Any) -> str:
    line = " ".join(str(text or "").split())
    if len(line) > MAX_TEXT_LENGTH:
        raise WordListError(f"the text has at most {MAX_TEXT_LENGTH} letters")
    return line


def _checked(values: dict[str, Any]) -> dict[str, Any]:
    """The given fields of a list, each checked."""
    checks: dict[str, Callable[[Any], Any]] = {
        "name": _checked_name,
        "words": checked_words,
        "member_text": _checked_text,
    }
    done = {}
    for name, value in values.items():
        if name == "action" and value not in ACTIONS:
            raise WordListError("choose one of the actions")
        if name == "enabled" and not isinstance(value, bool):
            raise WordListError("a list is on or off")
        if name not in db.FIELDS:
            raise WordListError("a list does not have that")
        done[name] = checks[name](value) if name in checks else value
    return done


def _fits(values: dict[str, Any]) -> None:
    if values["enabled"] and any(is_broad(word) for word in values["words"]):
        raise WordListError(_LETTERS_NEED_A_CHANNEL)


# ---------------------------------------------------------------------------
# Saving. The caller has checked that the actor is an administrator.
# ---------------------------------------------------------------------------


async def _report(
    guild_id: int, list_id: int, before: Any, after: Any, actor_id: int | None
) -> None:
    from services.change_words import word_list_change

    _lists.invalidate(guild_id)
    key = f"{PREFIX}{list_id}"
    name = (after or {}).get("name") or (before or {}).get("name")
    if name:
        _names[guild_id, key] = name
    said = word_list_change(before, after, name_of(guild_id, key))
    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="cleanup",
        mutation_type="set_word_list",
        target=f"word_{key}",
        scope="guild",
        guild_id=guild_id,
        prev_value=None,
        new_value="\n".join(
            [said[0], *(f"{what}: {was} → {now}" for what, was, now in said[1])]
        ),
        record=(before, after),
        actor_id=actor_id,
        actor_type="user",
        occurred_at=datetime.now(tz=timezone.utc),
    )


def _state(values: dict[str, Any]) -> dict[str, Any]:
    return {name: values[name] for name in db.FIELDS}


async def create(
    guild_id: int,
    values: dict[str, Any],
    *,
    actor_id: int | None,
    list_id: int | None = None,
) -> int:
    """Save a new list; its id. It starts off, and only removes, unless *values* say so.

    With *list_id* it is a deleted list that comes back, together with the choices its
    channels had.
    """
    new = {"words": [], "enabled": False, "action": "remove", "member_text": ""}
    new.update(_checked({"name": None, **values}))
    _fits(new)
    if len(await db.list_for_guild(guild_id)) >= MAX_LISTS:
        raise WordListError(f"a server has at most {MAX_LISTS} lists")
    try:
        saved = await db.add(guild_id, new, list_id=list_id)
    except db.NameTakenError as exc:
        raise WordListError("there is a list with that name already") from exc
    await _report(guild_id, saved, None, _state(new), actor_id)
    return saved


async def change(
    guild_id: int,
    list_id: int,
    values: dict[str, Any],
    *,
    actor_id: int | None,
    add: Iterable[Any] = (),
    remove: Iterable[Any] = (),
) -> bool:
    """Save other values for a list, or put words on it or take them off, in one go.

    Whether anything is different now.
    """
    new, more = _checked(values), checked_words(add)
    less = {" ".join(str(word).lower().split()) for word in remove}

    def edit(now: dict[str, Any]) -> dict[str, Any]:
        after = dict(new)
        if more or less:
            words = {*after.get("words", now["words"]), *more} - less
            after["words"] = checked_words(words)
        _fits({**now, **after})
        return after

    try:
        saved = await db.change(guild_id, list_id, edit)
    except db.NameTakenError as exc:
        raise WordListError("there is a list with that name already") from exc
    if saved is None:
        _lists.invalidate(guild_id)
        raise WordListError("that list is no longer there")
    before, after = saved
    if after:
        await _report(guild_id, list_id, before, after, actor_id)
    return bool(after)


async def delete(guild_id: int, list_id: int, *, actor_id: int | None) -> None:
    """Delete a list. The history can put it back, with what its channels had chosen."""
    row = await db.delete(guild_id, list_id)
    if row is None:
        _lists.invalidate(guild_id)
        raise WordListError("that list is no longer there")
    await _report(guild_id, list_id, _state(row), None, actor_id)


async def state_of(guild_id: int, list_id: int) -> dict[str, Any] | None:
    """A list as the history stores it, straight from the database."""
    for row in await db.list_for_guild(guild_id):
        if row["id"] == list_id:
            return _state(row)
    return None


def forget_guild(guild_id: int) -> None:
    """Drop what is remembered about a server the bot left."""
    _lists.invalidate(guild_id)
    for known in [at for at in _names if at[0] == guild_id]:
        del _names[known]


__all__ = [
    "MAX_LISTS",
    "MAX_NAME_LENGTH",
    "MAX_WORDS",
    "MAX_WORD_LENGTH",
    "PREFIX",
    "WordList",
    "WordListError",
    "change",
    "checked_words",
    "create",
    "delete",
    "for_messages",
    "forget_guild",
    "get",
    "is_broad",
    "lists_of",
    "name_of",
    "split",
    "state_of",
]
