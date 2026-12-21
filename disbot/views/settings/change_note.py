"""What a settings change does to things that are already running.

A setting may declare ``SettingSpec.change_note``; the toggle and reset editors
add its text to their confirmation ("2 giveaways are still running…"), so
switching a feature off never reads as if it also stopped what it didn't stop.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("bot.views.settings.change_note")


async def change_note(
    guild_id: int,
    subsystem: str,
    setting_name: str,
    new_value: Any,
) -> str:
    """The note for this change, on its own line, or ``""``.

    Ask *before* saving: a change can end the very things the note counts.
    Best-effort — a note never blocks the change.
    """
    from core.runtime.subsystem_schema import get_schema

    schema = get_schema(subsystem)
    for spec in schema.settings if schema is not None else ():
        if spec.name != setting_name or spec.change_note is None:
            continue
        try:
            note = await spec.change_note(guild_id, new_value)
        except Exception:  # noqa: BLE001 — informational only
            logger.exception("change note failed for %s.%s", subsystem, setting_name)
            return ""
        return f"\n{note}" if note else ""
    return ""


__all__ = ["change_note"]
