"""The words in a message, for whoever has to judge them.

A forward has an empty ``content``: Discord puts what was forwarded in
``message_snapshots``. Everything that protects a server reads the words here, so that
forwarding a message is no way around a filter (BUG-0045).
"""

from __future__ import annotations

from typing import Any


def forwarded_text(message: Any) -> str:
    """The words of what *message* forwards, or ""."""
    snapshots = getattr(message, "message_snapshots", None)
    if not snapshots:
        return ""
    return "\n".join(one.content for one in snapshots if one.content)


def with_forwarded(message: Any, typed: str | None) -> str:
    """*typed* and the words of what *message* forwards."""
    typed = typed or ""
    forwarded = forwarded_text(message)
    if not forwarded:
        return typed
    return f"{typed}\n{forwarded}" if typed else forwarded


def all_text(message: Any) -> str:
    """The words a member sees in *message*: typed and forwarded."""
    return with_forwarded(message, getattr(message, "content", ""))


__all__ = ["all_text", "forwarded_text", "with_forwarded"]
