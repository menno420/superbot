"""A server's own quizzes: the write boundary, and what may be played where.

Every call names the server, so one server never sees another's quiz. Only an
approved quiz can be played, only in the channels staff chose; an edit sends it
back to staff. No scores are kept (see :mod:`services.quiz_service`).
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from contextlib import suppress
from datetime import datetime, timezone
from typing import Any

from services.audit_events import emit_audit_action
from services.quiz import community
from services.quiz.community import APPROVED, REFUSED, Item, Quiz
from services.quiz.questions import Question
from utils.db import community_quizzes as db
from utils.db import pool


class CommunityError(ValueError):
    """A request that cannot be carried out; the message is user-facing."""


_GONE = "That quiz is gone."


def _quiz(row: dict[str, Any], items: tuple[Item, ...] = ()) -> Quiz:
    quiz = Quiz(
        id=int(row["id"]),
        guild_id=int(row["guild_id"]),
        author_id=int(row["author_id"]),
        title=str(row["title"]),
        status=str(row["status"]),
        revision=int(row["revision"]),
        items=items,
        count=len(items) if items else int(row.get("count") or 0),
    )
    community.remember(quiz)
    return quiz


async def of_server(guild_id: int) -> list[Quiz]:
    return [_quiz(row) for row in await db.of_guild(guild_id)]


async def approved(guild_id: int) -> list[Quiz]:
    return [quiz for quiz in await of_server(guild_id) if quiz.status == APPROVED]


async def get(guild_id: int, quiz_id: int) -> Quiz:
    """One quiz of this server with its questions (raises CommunityError)."""
    rows = await db.rows(guild_id, quiz_id)
    if not rows:
        raise CommunityError(_GONE)
    items = tuple(
        Item(
            int(r["item_id"]),
            str(r["prompt"]),
            str(r["answer"]),
            tuple(r["wrong"]),
        )
        for r in rows
        if r["item_id"] is not None
    )
    return _quiz(rows[0], items)


async def playable(
    guild_id: int,
    key: str,
    *,
    channels: Collection[int],
    channel: object,
) -> tuple[Question, ...]:
    """The questions of an approved quiz, for this server and channel."""
    if not community.allowed_in(channels, channel):
        raise CommunityError(
            "Community quizzes are not played in this channel. "
            + (
                "Try " + " ".join(f"<#{c}>" for c in channels) + "."
                if channels
                else "Staff turn them on in `/quizadmin`."
            ),
        )
    quiz = await _approved_quiz(guild_id, key)
    return tuple(community.question(quiz.id, item) for item in quiz.items)


async def check_approved(guild_id: int, key: str) -> None:
    """Refuse a quiz that staff have not approved as it is now."""
    await _approved_quiz(guild_id, key)


async def _approved_quiz(guild_id: int, key: str) -> Quiz:
    quiz_id = community.id_of(key)
    if quiz_id is None:
        raise CommunityError(_GONE)
    quiz = await get(guild_id, quiz_id)
    if quiz.status != APPROVED:
        raise CommunityError("That quiz is not approved by staff right now.")
    return quiz


# ------------------------------------------------------------------ the maker


def _title(text: str) -> str:
    title = " ".join(text.split())
    if not title or len(title) > community.MAX_TITLE_LEN:
        raise CommunityError(f"A title has 1 to {community.MAX_TITLE_LEN} characters.")
    return title


def _question(prompt: str, answer: str, wrong: tuple[str, ...]) -> tuple[Any, ...]:
    prompt, answer = prompt.strip(), answer.strip()
    wrong = tuple(option.strip() for option in wrong)
    reason = community.why_not(prompt, answer, wrong)
    if reason is not None:
        raise CommunityError(f"That question can't be used: {reason}.")
    return prompt, answer, wrong


async def create(guild_id: int, author_id: int, title: str) -> int:
    quiz_id = await db.add(guild_id, author_id, _title(title), community.MAX_QUIZZES)
    if quiz_id is None:
        raise CommunityError(
            f"This server keeps {community.MAX_QUIZZES} quizzes already. "
            "Delete one of yours, or ask staff to remove one.",
        )
    return quiz_id


async def _reopen(guild_id: int, quiz_id: int, author_id: int, conn: Any) -> None:
    if not await db.reopen(guild_id, quiz_id, author_id, conn=conn):
        raise CommunityError(
            "Only its maker can change a quiz, and only while it exists."
        )


async def rename(guild_id: int, quiz_id: int, author_id: int, title: str) -> None:
    title = _title(title)
    async with pool.transaction() as conn:
        await _reopen(guild_id, quiz_id, author_id, conn)
        await db.set_title(quiz_id, title, conn=conn)


async def add_question(
    guild_id: int,
    quiz_id: int,
    author_id: int,
    prompt: str,
    answer: str,
    wrong: tuple[str, ...],
) -> None:
    values = _question(prompt, answer, wrong)
    async with pool.transaction() as conn:
        await _reopen(guild_id, quiz_id, author_id, conn)
        if not await db.add_item(quiz_id, *values, community.MAX_QUESTIONS, conn=conn):
            raise CommunityError(
                f"A quiz has {community.MAX_QUESTIONS} questions at most.",
            )


async def edit_question(
    guild_id: int,
    quiz_id: int,
    author_id: int,
    item_id: int,
    prompt: str,
    answer: str,
    wrong: tuple[str, ...],
) -> None:
    values = _question(prompt, answer, wrong)
    async with pool.transaction() as conn:
        await _reopen(guild_id, quiz_id, author_id, conn)
        if not await db.set_item(quiz_id, item_id, *values, conn=conn):
            raise CommunityError("That question is gone.")


async def remove_question(
    guild_id: int,
    quiz_id: int,
    author_id: int,
    item_id: int,
) -> None:
    async with pool.transaction() as conn:
        await _reopen(guild_id, quiz_id, author_id, conn)
        if not await db.remove_item(quiz_id, item_id, conn=conn):
            raise CommunityError("That question is gone.")


async def submit(guild_id: int, quiz_id: int, author_id: int) -> None:
    if not await db.submit(guild_id, quiz_id, author_id, community.MIN_QUESTIONS):
        raise CommunityError(
            f"A quiz needs {community.MIN_QUESTIONS} questions before it goes to "
            "staff, and can only be sent once.",
        )


# -------------------------------------------------------------- staff and data


async def decide(
    guild_id: int,
    quiz_id: int,
    revision: int,
    *,
    approve: bool,
    staff_id: int,
) -> None:
    """Approve or refuse what staff read (the caller checks the rights)."""
    status = APPROVED if approve else REFUSED
    if not await db.decide(guild_id, quiz_id, revision, status, staff_id):
        raise CommunityError(
            "This quiz was changed or decided in the meantime. Open it again.",
        )
    await _audit(guild_id, quiz_id, status, staff_id)


async def delete_own(guild_id: int, quiz_id: int, author_id: int) -> None:
    if not await db.delete(guild_id, quiz_id, author_id):
        raise CommunityError(_GONE)
    await _audit(guild_id, quiz_id, "deleted", author_id)


async def remove(guild_id: int, quiz_id: int, staff_id: int) -> None:
    """Staff take a quiz away (the caller checks the rights)."""
    if not await db.delete(guild_id, quiz_id, None):
        raise CommunityError(_GONE)
    await _audit(guild_id, quiz_id, "removed", staff_id)


async def forget_member(guild_id: int, user_id: int) -> int:
    """A member's quizzes do not outlive their stay."""
    return await db.delete_member(guild_id, user_id)


async def _audit(guild_id: int, quiz_id: int, status: str, staff_id: int) -> None:
    with suppress(Exception):  # the change itself is saved
        await emit_audit_action(
            mutation_id=uuid.uuid4().hex,
            subsystem="quiz",
            mutation_type="community_quiz_decision",
            target=community.key_of(quiz_id),
            scope="guild",
            guild_id=guild_id,
            prev_value=None,
            new_value=status,
            actor_id=staff_id,
            actor_type="user",
            occurred_at=datetime.now(tz=timezone.utc),
        )
