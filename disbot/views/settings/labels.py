"""Owner-facing wording for settings values and names.

The 2026-12-21 re-test still saw raw setting paths (``counters.total_channel
(current='')``), Python ``True``/``False`` and quoted reprs on the Settings
pickers and confirmations.  Every editor renders names and values through these
two helpers so an owner reads "Total channel — not set", never the storage form.
"""

from __future__ import annotations

import logging

logger = logging.getLogger("bot.views.settings.labels")

_ABBREVIATIONS = {"ai": "AI", "dm": "DM", "xp": "XP"}


def setting_label(name: str) -> str:
    """``announce_channel`` → ``Announce channel``; ``ai_enabled`` → ``AI enabled``.

    A feature's own switch is stored as just ``enabled``; "Enabled is now on"
    does not say what was switched, so it reads "This feature".
    """
    if name == "enabled":
        return "This feature"
    words = str(name or "").replace("_", " ").replace(".", " ").split()
    text = " ".join(_ABBREVIATIONS.get(word, word) for word in words)
    return text[:1].upper() + text[1:] if text else "Setting"


def plain_value(value: object, hint: str | None = None) -> str:
    """A stored value as an owner reads it.

    ``None``/``""`` → "not set", booleans → "on"/"off", channel/role ids →
    mentions (``hint`` = ``"channel"`` / ``"role"``), anything else as text.
    """
    if value is None or value == "":
        return "not set"
    if isinstance(value, bool):
        return "on" if value else "off"
    if hint in ("channel", "role"):
        try:
            ident = int(str(value))
        except ValueError:
            return str(value)
        return f"<#{ident}>" if hint == "channel" else f"<@&{ident}>"
    return str(value)


def failure_text(exc: Exception) -> str:
    """A change that was refused, in one sentence without programmer words.

    A setting's own check says what is wrong with the value (it is the cause of
    the validation error). Everything else names internals, so it is logged.
    """
    from services.settings_mutation import (
        SettingsCoercionError,
        SettingsValidationError,
        UnauthorizedSettingsMutationError,
    )

    why = str(exc.__cause__ or "")
    if isinstance(exc, SettingsValidationError) and why:
        if not why.startswith("expected"):
            return f"❌ Not saved: {why}."
    if isinstance(exc, (SettingsCoercionError, SettingsValidationError)):
        return "❌ Not saved: that value does not fit this setting."
    if isinstance(exc, UnauthorizedSettingsMutationError):
        return "❌ Not saved: you are not allowed to change this setting."
    logger.warning("setting not saved", exc_info=exc)
    return "❌ Not saved: something went wrong on my side. Try again in a minute."


__all__ = ["failure_text", "plain_value", "setting_label"]
