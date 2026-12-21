"""The text posted when an uwulock ends."""

from __future__ import annotations

from datetime import datetime

import discord

from services.uwulock_service import UwuLock
from utils.speech_styles import get_style


def format_duration(seconds: float) -> str:
    """``613`` → ``"10 minutes 13 seconds"`` (largest two units)."""
    total = max(0, int(round(seconds)))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    parts: list[str] = []
    for value, unit in ((hours, "hour"), (minutes, "minute"), (secs, "second")):
        if value:
            parts.append(f"{value} {unit}{'' if value == 1 else 's'}")
    return " ".join(parts[:2]) or "0 seconds"


def recap_text(
    lock: UwuLock,
    *,
    ended_by: discord.abc.User | None,
    now: datetime,
    quote_line: bool = True,
    switched_off: bool = False,
) -> str:
    """The end-of-lock recap.

    ``switched_off``: the lock ended because uwulock was turned off.

    ``quote_line`` must be ``False`` when the recap is posted anywhere but the
    lock's own channel: the top line was written there, and quoting it in
    another channel could expose a private channel's text.
    """
    lasted = format_duration((now - lock.locked_at).total_seconds())
    style = get_style(lock.style)
    lead = "🔌 Uwulock was switched off." if switched_off else "⏰ Time's up."
    if lock.is_server:
        return _server_recap_text(
            lock,
            lead=lead,
            style_locked=style.locked,
            style_label=style.label,
            ended_by=ended_by,
            lasted=lasted,
            quote_line=quote_line,
        )
    member = f"<@{lock.user_id}>"
    if ended_by is None:
        head = f"{lead} {member} was {style.locked} for **{lasted}**"
    else:
        lock_name = "uwulock" if style.key == "uwu" else f"{style.label.lower()} lock"
        head = f"🔓 {ended_by.mention} lifted {member}'s {lock_name} after **{lasted}**"
    if lock.message_count == 0:
        return f"{head} and didn't send a single message."
    plural = "" if lock.message_count == 1 else "s"
    text = f"{head} and sent **{lock.message_count}** message{plural}."
    if lock.top_line and quote_line:
        quoted = "\n".join(f"> {line}" for line in lock.top_line.splitlines()[:6])
        text += f"\n-# Most unhinged line:\n{quoted}"
    return text


def _server_recap_text(
    lock: UwuLock,
    *,
    lead: str,
    style_locked: str,
    style_label: str,
    ended_by: discord.abc.User | None,
    lasted: str,
    quote_line: bool,
) -> str:
    """The recap for a whole-server lock (posted with no pings at all)."""
    if ended_by is None:
        head = f"{lead} The whole server was {style_locked} for **{lasted}**"
    else:
        head = (
            f"🔓 {ended_by.mention} lifted the server-wide "
            f"{style_label.lower()} lock after **{lasted}**"
        )
    if lock.message_count == 0:
        return f"{head}, and nobody said a word."
    plural = "" if lock.message_count == 1 else "s"
    text = f"{head}: **{lock.message_count}** message{plural} rewritten."
    if lock.top_line and quote_line:
        quoted = "\n".join(f"> {line}" for line in lock.top_line.splitlines()[:6])
        text += f"\n-# Most unhinged line in this channel:\n{quoted}"
    return text


__all__ = ["format_duration", "recap_text"]
