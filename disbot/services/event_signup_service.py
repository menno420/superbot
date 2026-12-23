"""Event sign-ups — the write boundary for ``event_signups`` / ``event_signup_answers``.

A sign-up is a staff-posted message with answer buttons. This service owns its
rows: :func:`create` (validated, capped per guild), :func:`answer` /
:func:`take_back`, and :func:`close` (open → closed, exactly once). Opening and
closing are audited; answers are not (one row per click would drown the audit
log). Discord work stays in ``cogs/event_signup_cog.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from services.event_signup_config import (
    MAX_DETAILS_LEN,
    MAX_LABEL_LEN,
    MAX_OPEN_PER_GUILD,
    MAX_OPEN_SECONDS,
    MAX_OPTIONS,
    MAX_TITLE_LEN,
    MIN_OPEN_SECONDS,
    MIN_OPTIONS,
    SUBSYSTEM,
    Goal,
    SignupOption,
)
from utils.db import event_signups as db

logger = logging.getLogger("bot.services.event_signup")

STATUS_OPEN = "open"


class SignupError(ValueError):
    """A sign-up request that cannot be carried out; the message is user-facing."""


@dataclass(frozen=True)
class Signup:
    """One sign-up row."""

    id: int
    guild_id: int
    channel_id: int
    message_id: int | None
    host_id: int
    title: str
    details: str
    options: tuple[SignupOption, ...]
    goal: Goal | None
    closes_at: datetime | None
    status: str

    @property
    def is_open(self) -> bool:
        return self.status == STATUS_OPEN

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Signup:
        goal = None
        if row.get("goal_total"):
            goal = Goal(
                total=int(row["goal_total"]),
                each=int(row["goal_each"]),
                team_size=int(row["team_size"]),
            )
        return cls(
            id=int(row["id"]),
            guild_id=int(row["guild_id"]),
            channel_id=int(row["channel_id"]),
            message_id=int(row["message_id"]) if row.get("message_id") else None,
            host_id=int(row["host_id"]),
            title=str(row["title"]),
            details=str(row["details"]),
            options=tuple(
                SignupOption(
                    label=str(o["label"]),
                    emoji=o.get("emoji"),
                    share=int(o.get("share") or 0),
                )
                for o in row["options"]
            ),
            goal=goal,
            closes_at=row["closes_at"],
            status=str(row["status"]),
        )


@dataclass(frozen=True)
class Answer:
    """One member's answer: the position of the option they chose."""

    user_id: int
    option_index: int


def parse_options(text: str) -> tuple[SignupOption, ...]:
    """Answers typed by staff: one per line, or separated by ``|``."""
    labels = [
        " ".join(part.split())
        for line in text.splitlines()
        for part in line.split("|")
        if part.strip()
    ]
    if not MIN_OPTIONS <= len(labels) <= MAX_OPTIONS:
        raise SignupError(
            f"Give {MIN_OPTIONS} to {MAX_OPTIONS} answers. You gave {len(labels)}.",
        )
    if any(len(label) > MAX_LABEL_LEN for label in labels):
        raise SignupError(f"An answer can be at most {MAX_LABEL_LEN} characters.")
    if len({label.casefold() for label in labels}) != len(labels):
        raise SignupError("Two of the answers are the same.")
    return tuple(SignupOption(label) for label in labels)


async def create(
    *,
    guild_id: int,
    channel_id: int,
    host_id: int,
    title: str,
    options: Sequence[SignupOption],
    details: str = "",
    goal: Goal | None = None,
    open_seconds: int | None = None,
) -> Signup:
    """Create an open sign-up (the caller posts its message next)."""
    title = " ".join(title.split())
    details = details.strip()
    if not title:
        raise SignupError("Say what the event is.")
    if len(title) > MAX_TITLE_LEN:
        raise SignupError(f"The title can be at most {MAX_TITLE_LEN} characters.")
    if len(details) > MAX_DETAILS_LEN:
        raise SignupError(f"The details can be at most {MAX_DETAILS_LEN} characters.")
    if not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
        raise SignupError(f"Give {MIN_OPTIONS} to {MAX_OPTIONS} answers.")
    if (
        open_seconds is not None
        and not MIN_OPEN_SECONDS <= open_seconds <= MAX_OPEN_SECONDS
    ):
        raise SignupError("A sign-up stays open for 1 minute to 60 days.")
    if len(await db.open_for_guild(guild_id)) >= MAX_OPEN_PER_GUILD:
        raise SignupError(
            f"This server already has {MAX_OPEN_PER_GUILD} open sign-ups. "
            "Close one first.",
        )
    row = await db.create(
        guild_id=guild_id,
        channel_id=channel_id,
        host_id=host_id,
        title=title,
        details=details,
        options=[asdict(option) for option in options],
        goal_total=goal.total if goal else None,
        goal_each=goal.each if goal else None,
        team_size=goal.team_size if goal else None,
        closes_at=(
            datetime.now(tz=timezone.utc) + timedelta(seconds=open_seconds)
            if open_seconds is not None
            else None
        ),
    )
    return Signup.from_row(row)


async def attach_message(signup: Signup, message_id: int) -> None:
    """Record the posted message, so its buttons can find the sign-up."""
    await db.set_message(signup.id, message_id)
    await _audit(signup, "event_signup.open", signup.title, signup.host_id)


async def discard(signup_id: int) -> None:
    """Drop a sign-up whose message could not be posted."""
    await db.delete_unposted(signup_id)


async def get(signup_id: int) -> Signup | None:
    row = await db.get(signup_id)
    return Signup.from_row(row) if row else None


async def get_by_message(message_id: int) -> Signup | None:
    row = await db.get_by_message(message_id)
    return Signup.from_row(row) if row else None


async def open_for_guild(guild_id: int) -> list[Signup]:
    return [Signup.from_row(r) for r in await db.open_for_guild(guild_id)]


async def all_open() -> list[Signup]:
    return [Signup.from_row(r) for r in await db.all_open()]


async def answers(signup_id: int) -> list[Answer]:
    return [
        Answer(int(r["user_id"]), int(r["option_index"]))
        for r in await db.answers(signup_id)
    ]


async def current_answer(signup_id: int, user_id: int) -> int | None:
    return await db.get_answer(signup_id, user_id)


async def answer(signup: Signup, user_id: int, option_index: int) -> bool:
    """Give or change an answer; ``False`` when the sign-up is closed.

    Closed is checked in the same statement as the write, so an answer cannot
    slip in after the final result.
    """
    if not 0 <= option_index < len(signup.options):
        raise SignupError("That answer does not exist.")
    return await db.set_answer(signup.id, user_id, option_index)


async def take_back(signup_id: int, user_id: int) -> bool:
    """Remove a member's answer; ``False`` when closed or never given."""
    return await db.remove_answer(signup_id, user_id)


async def close(signup_id: int, *, actor_id: int | None) -> Signup | None:
    """Close an open sign-up; ``None`` when it was already closed."""
    row = await db.close(signup_id)
    if row is None:
        return None
    signup = Signup.from_row(row)
    await _audit(signup, "event_signup.close", signup.status, actor_id)
    return signup


async def _audit(
    signup: Signup,
    mutation_type: str,
    new_value: str,
    actor_id: int | None,
) -> None:
    from services.audit_events import emit_audit_action

    try:
        await emit_audit_action(
            mutation_id=str(uuid4()),
            subsystem=SUBSYSTEM,
            mutation_type=mutation_type,
            target=f"event_signup:{signup.id}",
            scope="guild",
            guild_id=signup.guild_id,
            prev_value=None,
            new_value=new_value,
            actor_id=actor_id,
            actor_type="user" if actor_id is not None else "system",
            occurred_at=datetime.now(tz=timezone.utc),
        )
    except Exception:  # noqa: BLE001 — the DB change is authoritative
        logger.warning(
            "event_signup: audit emit failed for %s", mutation_type, exc_info=True
        )
