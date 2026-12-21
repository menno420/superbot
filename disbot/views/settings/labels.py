"""Owner-facing wording for settings values and names.

The 2026-12-21 re-test still saw raw setting paths (``counters.total_channel
(current='')``), Python ``True``/``False`` and quoted reprs on the Settings
pickers and confirmations.  Every editor renders names and values through these
two helpers so an owner reads "Total channel — not set", never the storage form.
"""

from __future__ import annotations


def setting_label(name: str) -> str:
    """``announce_channel`` → ``Announce channel``."""
    text = str(name or "").replace("_", " ").strip()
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


__all__ = ["plain_value", "setting_label"]
