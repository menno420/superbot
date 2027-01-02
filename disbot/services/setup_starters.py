"""Starter values the setup wizard offers: server types, XP speeds, spam filters."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ServerType:
    key: str
    label: str
    emoji: str
    blurb: str
    settings: tuple[tuple[str, str, object], ...]
    xp_rate: str | None = None


XP_NAMES = ("xp_min", "xp_max", "xp_cooldown")

#: key -> (label, xp_min, xp_max, cooldown seconds)
XP_RATES: dict[str, tuple[str, int, int, int]] = {
    "relaxed": ("Relaxed: slower leveling", 10, 15, 120),
    "standard": ("Standard: balanced", 15, 25, 60),
    "active": ("Active: faster leveling", 20, 40, 30),
}

#: (setting name, label)
SPAM_FILTERS: tuple[tuple[str, str], ...] = (
    ("spam_enabled", "Spam"),
    ("invites_enabled", "Invite links"),
    ("caps_enabled", "Caps"),
    ("mentions_enabled", "Mass pings"),
)


#: (logging setting name, label) — what the activity log can record.
LOG_ACTIVITY: tuple[tuple[str, str], ...] = (
    ("members_enabled", "Members joining & leaving"),
    ("roles_enabled", "Role changes"),
    ("moderation_enabled", "Bans, kicks & timeouts by anyone"),
    ("channels_enabled", "Channel changes"),
    ("server_enabled", "Server changes"),
    ("messages_enabled", "Message edits & deletions"),
)


def _automod(*names: str) -> tuple[tuple[str, str, object], ...]:
    return tuple(("automod", name, True) for name in ("enabled", *names))


_TELL = (("moderation", "dm_on_action", True),)

SERVER_TYPES: tuple[ServerType, ...] = (
    ServerType(
        "community",
        "Community or content creator",
        "💬",
        "balanced spam protection, members told why, steady XP",
        _automod("spam_enabled", "invites_enabled", "mentions_enabled") + _TELL,
        "standard",
    ),
    ServerType(
        "gaming",
        "Gaming",
        "🎮",
        "spam and mass-ping protection, faster XP",
        _automod("spam_enabled", "mentions_enabled") + _TELL,
        "active",
    ),
    ServerType(
        "support",
        "Support / Help desk",
        "🛟",
        "strict protection on everything, members told why, relaxed XP",
        _automod(*(name for name, _ in SPAM_FILTERS)) + _TELL,
        "relaxed",
    ),
    ServerType(
        "exploring",
        "Just exploring",
        "🧭",
        "just basic spam protection",
        _automod("spam_enabled"),
    ),
)


def server_type(key: str) -> ServerType | None:
    return next((item for item in SERVER_TYPES if item.key == key), None)


def starter_changes(
    preset: ServerType, chosen: set[tuple[str, str]]
) -> list[tuple[str, str, object]]:
    """What a starter set adds: only settings this server never chose itself."""
    changes = [row for row in preset.settings if (row[0], row[1]) not in chosen]
    # The three XP numbers belong together: one own number keeps all three.
    if preset.xp_rate and not any(("xp", name) in chosen for name in XP_NAMES):
        values = XP_RATES[preset.xp_rate][1:]
        changes += [
            ("xp", name, value) for name, value in zip(XP_NAMES, values, strict=True)
        ]
    return changes
