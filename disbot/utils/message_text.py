"""The words and files in a message, for whoever has to judge them.

A forward has an empty ``content`` and no ``attachments``: Discord puts what was
forwarded in ``message_snapshots``. Everything that protects a server reads it here, so that
forwarding a message is no way around a filter (BUG-0045).
"""

from __future__ import annotations

from typing import Any


def with_forwarded(message: Any, typed: str | None) -> str:
    """*typed* and the words of what *message* forwards."""
    snapshots = getattr(message, "message_snapshots", None)
    if not snapshots:
        return typed or ""
    parts = [typed, *(one.content for one in snapshots)]
    return "\n".join(part for part in parts if part)


def all_text(message: Any) -> str:
    """The words a member sees in *message*: typed and forwarded."""
    return with_forwarded(message, getattr(message, "content", ""))


def all_attachments(message: Any) -> list[Any]:
    """The files a member sees in *message*: its own and forwarded."""
    files = list(getattr(message, "attachments", None) or ())
    for one in getattr(message, "message_snapshots", None) or ():
        files.extend(one.attachments)
    return files


__all__ = ["all_attachments", "all_text", "with_forwarded"]
