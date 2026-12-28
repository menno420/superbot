"""Audited writes for the prohibited-word filter + strict-matching toggle.

Single audited seam for the ``prohibited_words`` and ``wordfilter_config``
mutations that the cleanup cog exposes (``!word add/remove``, the add/remove
modals, and the strict-matching toggle). These writes previously went straight
to :mod:`utils.db` from the cog / a view with **zero** ``emit_audit_action``
call (Stage-2 walk bug #6), which also meant a view (``_WordMenuView``) was
writing the DB directly. Routing them through this service satisfies the
mutation-seam + audit contract and removes the view→DB write.

Reads stay in :mod:`utils.db`; the cleanup cog caches the strict flag itself.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from services.audit_events import emit_audit_action
from utils import db
from utils.text_obfuscation import STEM_MARKER, normalized_entry

# Goes up with every change, so that a cache of the list knows it is old.
_versions: dict[int, int] = {}


def version(guild_id: int) -> int:
    """Which state of the list a server has; another number means it changed."""
    return _versions.get(guild_id, 0)


def _changed(guild_id: int) -> None:
    _versions[guild_id] = version(guild_id) + 1


class WordTooBroadError(ValueError):
    """The entry would match (nearly) every message, so it is refused."""

    def __init__(self) -> None:
        super().__init__(
            "That would remove nearly every message. "
            "Type a word, with at least two letters before a `*`.",
        )


def _too_broad(word: str) -> bool:
    stem = word.strip(f"{STEM_MARKER} ")
    if len(stem) < (2 if STEM_MARKER in word else 1):
        return True
    # Strict matching reads the entry without its disguise: "a\uff0a" is "a*" there.
    clean, open_ended = normalized_entry(word)
    return open_ended and len(clean.strip()) < 2


async def add_prohibited_word(
    guild_id: int,
    word: str,
    *,
    actor_id: int | None,
    actor_type: str = "admin",
) -> bool:
    """Add *word* to the guild's prohibited list; audit the add.

    Returns ``True`` if the word was newly added (``False`` if it already
    existed — no audit is emitted for a no-op). Raises
    :class:`WordTooBroadError` for ``*`` and other entries that match everything.
    """
    if _too_broad(word):
        raise WordTooBroadError
    added = await db.add_prohibited_word(guild_id, word)
    if added:
        _changed(guild_id)
        await emit_audit_action(
            mutation_id=str(uuid.uuid4()),
            subsystem="cleanup",
            mutation_type="prohibited_word_add",
            target=f"word:{word}",
            scope="guild",
            guild_id=guild_id,
            prev_value=None,
            new_value=word,
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=datetime.now(tz=timezone.utc),
        )
    return added


async def remove_prohibited_word(
    guild_id: int,
    word: str,
    *,
    actor_id: int | None,
    actor_type: str = "admin",
) -> bool:
    """Remove *word* from the guild's prohibited list; audit the removal.

    Returns ``True`` if a row was removed (``False`` if the word was not present
    — no audit is emitted for a no-op).
    """
    removed = await db.remove_prohibited_word(guild_id, word)
    if removed:
        _changed(guild_id)
        await emit_audit_action(
            mutation_id=str(uuid.uuid4()),
            subsystem="cleanup",
            mutation_type="prohibited_word_remove",
            target=f"word:{word}",
            scope="guild",
            guild_id=guild_id,
            prev_value=word,
            new_value=None,
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=datetime.now(tz=timezone.utc),
        )
    return removed


async def set_wordfilter_strict(
    guild_id: int,
    strict: bool,
    *,
    actor_id: int | None,
    actor_type: str = "admin",
) -> None:
    """Set the guild's obfuscation-resistant (strict) matching flag; audit it."""
    before = await db.get_wordfilter_strict(guild_id)
    await db.set_wordfilter_strict(guild_id, strict)
    _changed(guild_id)
    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="cleanup",
        mutation_type="wordfilter_strict",
        target=f"guild:{guild_id}",
        scope="guild",
        guild_id=guild_id,
        prev_value=str(before),
        new_value=str(strict),
        record=(before, strict),
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=datetime.now(tz=timezone.utc),
    )
