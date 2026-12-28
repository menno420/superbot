"""What a message replies to, and remembering the bot's own fixed answers.

Only answers the model wrote were kept in the channel's chat memory. A fixed answer
was sent and forgotten, so a member who replied to it ("make all of those even out")
was asked what they meant (2026-12-23). The memory also starts empty after every
restart; the message someone replies to is the one piece Discord still hands us.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from services import ai_conversation_service

_MAX_CHARS = 1500


@dataclass(frozen=True)
class RepliedTo:
    """The message a member replies to."""

    text: str
    is_own: bool
    display_name: str | None = None


def replied_to(message: Any, *, bot_user_id: int | None) -> RepliedTo | None:
    """The message ``message`` answers, when Discord sent it along."""
    resolved = getattr(getattr(message, "reference", None), "resolved", None)
    text = getattr(resolved, "content", None)
    if not isinstance(text, str) or not text.strip():
        return None
    author = getattr(resolved, "author", None)
    is_own = bot_user_id is not None and getattr(author, "id", None) == bot_user_id
    name = getattr(author, "display_name", None)
    return RepliedTo(
        text=text.strip()[:_MAX_CHARS],
        is_own=is_own,
        display_name=name if isinstance(name, str) and not is_own else None,
    )


def remember_own_reply(
    guild_id: int,
    channel_id: int,
    user_id: int,
    text: str,
    *,
    avatar_grant: ai_conversation_service.AvatarGrant | None = None,
) -> None:
    """Keep a fixed answer in the chat memory, like an answer of the model."""
    ai_conversation_service.append(
        guild_id,
        channel_id,
        user_id=user_id,
        role="assistant",
        text=text,
        avatar_grant=avatar_grant,
    )


def restore(guild_id: int, channel_id: int, user_id: int, target: RepliedTo) -> None:
    """Put the bot's own replied-to message back when the memory lost it."""
    if not target.is_own:
        return
    for turn in ai_conversation_service.recent_turns(guild_id, channel_id):
        if turn.role == "assistant" and (
            target.text in turn.text or turn.text in target.text
        ):
            return
    remember_own_reply(guild_id, channel_id, user_id, target.text)


__all__ = ["RepliedTo", "remember_own_reply", "replied_to", "restore"]
