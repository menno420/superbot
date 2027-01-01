"""What happened in a server, in words a server owner uses.

The bot records every change with its own names (``set_value``,
``setting:automod.caps_enabled``). This module turns such a record into a title, a
colored category and a few lines, for the cards in the staff log.
Something it does not know is still said, with its own name made readable.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from utils.action_words import action_words
from utils.feature_cards import feature_name

#: Made by ``scripts/export_dashboard_data.py`` from the words of the control panel.
NAMES_FILE = (
    Path(__file__).resolve().parents[1] / "data" / "json" / "setting_names.json"
)
_LONGEST = 300


@dataclass(frozen=True)
class Category:
    """A kind of line in the staff log. The color says it before the words do."""

    name: str
    emoji: str
    color: int


REMOVED = Category("Removed messages", "🗑️", 0xE67E22)
PUNISHED = Category("Warnings and punishments", "🔨", 0xE74C3C)
LIFTED = Category("Lifted", "✅", 0x2ECC71)
LOOK = Category("For staff to look at", "🚩", 0xF1C40F)
SETTINGS = Category("Settings", "⚙️", 0x3498DB)
ROLES = Category("Roles and channels", "👥", 0x9B59B6)
MEMBERS = Category("Members and games", "🎲", 0x1ABC9C)
OTHER = Category("Other", "•", 0x607D8B)
CATEGORIES = (REMOVED, PUNISHED, LIFTED, LOOK, SETTINGS, ROLES, MEMBERS, OTHER)

_OF_ACTION = {
    **dict.fromkeys(("warn", "timeout", "kick", "ban"), PUNISHED),
    "auto_delete": REMOVED,
    "post_action_cleanup": REMOVED,
    "cleanup_history": REMOVED,
    "flag": LOOK,
    "unban": LIFTED,
    "clearwarnings": LIFTED,
    "clear_warnings": LIFTED,
}
_ROLE_FEATURES = frozenset({"role", "role_automation", "channel", "role_lifecycle"})
_MEMBER_FEATURES = frozenset(
    {
        "ticket",
        "tickets",
        "giveaway",
        "giveaways",
        "event_signup",
        "event_signups",
        "xp",
        "swearjar",
        "uwulock",
        "participation",
        "counting",
        "chain",
    }
)
#: What the record calls a part of the bot that has no feature card of its own.
_PARTS = {
    "cog_routing": "Features per channel",
    "command_access": "Where commands work",
    "governance": "Features and access",
    "role_automation": "Automatic roles",
    "participation": "Personal choices",
    "help_overlay": "Help menu",
    "setup": "Setup",
    "automation": "Planned actions",
    "event_signup": "Event sign-ups",
    "giveaway": "Giveaways",
    "health": "Health check",
}
_TITLES = {
    "prohibited_word_add": "Blocked word added",
    "prohibited_word_remove": "Blocked word taken off the list",
    "wordfilter_strict": "Hidden spellings of blocked words",
    "set_place_filters": "Automatic filters changed",
    "set_place_filter_values": "Automatic filters changed",
    "set_place_features": "Features of a place changed",
    "set_cog_routing": "Feature switched",
    "set_visibility": "Feature switched",
    "upsert_binding": "Channel or role chosen",
    "clear_binding": "Channel or role taken away",
    "set_cleanup_policy": "Cleaning up commands changed",
    "remove_cleanup_policy": "Cleaning up commands changed",
    "set_role_exemption": "Role exception changed",
    "set_time_threshold": "Role after a number of days",
    "clear_time_threshold": "Role after a number of days taken away",
    "set_xp_threshold": "Role at a level",
    "clear_xp_threshold": "Role at a level taken away",
    "assign_role": "Role given",
    "remove_role": "Role taken away",
    "grant_temp_role": "Temporary role given",
    "expire_temp_role": "Temporary role ended",
    "grant_xp": "XP given by hand",
    "set_adventure_ai_limits": "AI limits for adventures changed",
    "set_adventure_channel_mode": "Adventure mode of a channel changed",
    "reset_xp": "Levels put back to zero",
    "import_levels": "Levels brought over",
    "swearjar.reset": "Swear jar emptied",
}
#: Where the AI answers, as the Channels page says it. Anything else follows what is above.
AI_MODES = {
    "always_reply": "Answers by itself",
    "mention_only": "Only when mentioned",
    "disabled": "Stays quiet",
}
#: What a target begins with → how that is said, and how the id after it is shown.
_TARGETS = {
    "channel": ("Where", "<#{}>"),
    "category": ("Where", "<#{}>"),
    "role": ("Role", "<@&{}>"),
    "member": ("Member", "<@{}>"),
    "user": ("Member", "<@{}>"),
}


@dataclass(frozen=True)
class Card:
    """One line of the staff log, ready to show."""

    category: Category
    emoji: str
    title: str
    lines: tuple[tuple[str, str], ...] = ()


@lru_cache(maxsize=1)
def _names() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = json.loads(
        NAMES_FILE.read_text(encoding="utf-8")
    )["settings"]
    return found


def _readable(name: str) -> str:
    return name.replace("_", " ").replace(".", ": ").strip().capitalize()


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _LONGEST else f"{text[: _LONGEST - 1]}…"


def part_name(subsystem: str) -> str:
    """The name of a feature or another part of the bot."""
    return feature_name(subsystem) or _PARTS.get(subsystem) or _readable(subsystem)


def setting_name(subsystem: str, name: str) -> str:
    """What the control panel calls this setting."""
    known = _names().get(subsystem, {}).get(name)
    return str(known["label"]) if known else _readable(name)


def setting_value(subsystem: str, name: str, value: str | None) -> str:
    """A stored value of a setting, the way somebody would say it."""
    if value is None:
        return "Nobody had chosen"
    choices = (_names().get(subsystem, {}).get(name) or {}).get("values", {})
    if value in choices:
        return str(choices[value])
    if value.lower() in ("true", "false"):
        return "On" if value.lower() == "true" else "Off"
    if not value.strip():
        return "Nothing"
    ids = [part.strip() for part in value.split(",") if part.strip()]
    kind = name.rsplit("_", 1)[-1].rstrip("s")
    if kind in ("channel", "role") and all(i.isdigit() for i in ids):
        if ids == ["0"]:
            return "Nothing"
        shape = "<#{}>" if kind == "channel" else "<@&{}>"
        return _clip(" ".join(shape.format(i) for i in ids[:12]))
    if len(ids) > 1 and all(i in choices for i in ids):
        return _clip(", ".join(str(choices[i]) for i in ids))
    return _clip(value)


def filter_setting(guild: Any, name: str) -> str:
    """What a filter's own setting for one place is called."""
    if name.startswith("list:"):
        from services.word_lists import name_of

        known = name_of(getattr(guild, "id", None), name.removesuffix("_action"))
        return f"{known}: what happens"
    feature = "cleanup" if name.startswith("words_") else "automod"
    return setting_name(feature, name)


def filter_value(name: str, value: Any) -> str:
    """An action or a number that a filter has in one place."""
    if name.startswith("list:"):
        return setting_value("cleanup", "words_action", str(value))
    feature = "cleanup" if name.startswith("words_") else "automod"
    return setting_value(feature, name, str(value))


def filter_name(guild: Any, key: str) -> str | None:
    """What a filter is called, a server's own word list too."""
    from services.message_filters import BY_KEY

    if key.startswith("list:"):
        from services.word_lists import name_of

        return name_of(getattr(guild, "id", None), key)
    return BY_KEY[key].name if key in BY_KEY else None


def _count(words: Any) -> str:
    return "1 word" if len(words) == 1 else f"{len(words)} words"


def word_list_change(
    before: dict[str, Any] | None, after: dict[str, Any] | None, name: str
) -> tuple[str, list[tuple[str, str, str]]]:
    """A saved change of a word list: a title, and each old and new value.

    A new or deleted list has only a title. Of the words, only those that came or went
    are named: a list can have hundreds.
    """
    if before is None or after is None:
        one, done = (after, "made") if before is None else (before, "deleted")
        count = _count(one["words"]) if one else "no words"
        return f"Word list {done}: {name} ({count})", []
    labels = {
        "name": "Name",
        "enabled": "For the whole server",
        "action": "What happens",
        "member_text": "What the member reads",
    }
    parts = []
    for key, value in after.items():
        was = before.get(key)
        if key == "words":
            old, new = set(was or ()), set(value or ())
            more, less = sorted(new - old), sorted(old - new)
            said = [f"added {', '.join(more)}"] if more else []
            said += [f"taken off {', '.join(less)}"] if less else []
            now = f"{_count(new)}: {'; '.join(said)}" if said else _count(new)
            parts.append(("Words", _count(old), _clip(now)))
        elif key == "enabled":
            on_off = {True: "On", False: "Off"}
            parts.append((labels[key], on_off[bool(was)], on_off[bool(value)]))
        elif key == "action":
            old_does, new_does = (
                setting_value("cleanup", "words_action", v) for v in (was, value)
            )
            parts.append((labels[key], old_does, new_does))
        else:
            empty = "Our own line" if key == "member_text" else "Nothing"
            parts.append(
                (labels.get(key, key), _clip(was or empty), _clip(value or empty))
            )
    return f"Word list changed: {name}", parts


def moderation_card(action: str) -> Card:
    """The title and category of something done to a member or a message."""
    emoji, title = action_words(action)
    root = action.partition(":")[0]
    return Card(_OF_ACTION.get(root, OTHER), emoji, title)


def _place_choices(
    what: str, text: str | None, above: str, guild: Any
) -> dict[str, str]:
    """``invites on, caps no choice`` → what each of them is called and says."""
    on, off = ("Filter", "Allow") if what == "filters" else ("On", "Off")
    said = {"on": on, "off": off, "no choice": above}
    found = {}
    for part in (text or "").split(", "):
        for ending, words in said.items():
            if part.endswith(f" {ending}"):
                key = part[: -len(ending) - 1]
                known = filter_name(guild, key) if what == "filters" else None
                found[known or part_name(key)] = words
                break
    return found


def above_words(target: str, guild: Any) -> str:
    """What a channel or category follows when it has no choice of its own."""
    from core.runtime.guild_resources import resolve_channel

    scope, _, place = target.partition(":")
    if scope != "channel" or not place.isdigit() or not guild:
        return "Same as server"
    channel = resolve_channel(guild, channel_id=int(place), kind="any")
    has_category = getattr(channel, "category_id", None)
    return "Same as category" if has_category else "Same as server"


def _own_value_lines(
    target: str, before: str | None, now: str | None, guild: Any
) -> tuple[tuple[str, str], ...]:
    """The action and numbers of a filter in one place; stored as JSON."""
    was, is_now = json.loads(before or "{}"), json.loads(now or "{}")
    above = above_words(target, guild)

    def said(name: str, value: Any) -> str:
        return above if value is None else filter_value(name, value)

    return (
        ("Where", f"<#{target.partition(':')[2]}>"),
        *(
            (
                filter_setting(guild, name),
                f"{said(name, was.get(name))} → {said(name, value)}",
            )
            for name, value in is_now.items()
        ),
    )


def _place_lines(
    what: str, target: str, before: str | None, now: str | None, guild: Any
) -> tuple[tuple[str, str], ...]:
    place, above = target.partition(":")[2], above_words(target, guild)
    was = _place_choices(what, before, above, guild)
    is_now = _place_choices(what, now, above, guild)
    return (
        ("Where", f"<#{place}>"),
        *((name, f"{was.get(name, above)} → {new}") for name, new in is_now.items()),
    )


def _target_line(target: str) -> tuple[str, str] | None:
    """What a change was about, when that says something to a person."""
    kind, _, rest = target.partition(":")
    if kind == "guild" or not rest:
        return None
    if kind in _TARGETS and rest.isdigit():
        label, shape = _TARGETS[kind]
        return label, shape.format(rest)
    return _readable(kind), _clip(rest)


def _switch_words(value: str | None) -> str:
    said = {"enabled": "On", "disabled": "Off", "True": "On", "False": "Off"}
    return "Nobody had chosen" if value is None else said.get(value, _clip(value))


def _resource(value: str | None, guild: Any) -> str:
    if value is None:
        return "Nothing"
    if not value.isdigit():
        return _clip(value)
    from core.runtime.guild_resources import resolve_role

    role = resolve_role(guild, role_id=int(value)) if guild else None
    return f"<@&{value}>" if role is not None else f"<#{value}>"


def change_card(
    *,
    subsystem: str,
    mutation_type: str,
    target: str,
    prev_value: str | None,
    new_value: str | None,
    guild: Any = None,
) -> Card:
    """A recorded change (``audit.action_recorded``) in words."""
    if subsystem == "moderation" and not target.startswith("setting:"):
        return moderation_card(mutation_type)
    category = SETTINGS
    if subsystem in _ROLE_FEATURES or subsystem.endswith("_lifecycle"):
        category = ROLES
    elif subsystem in _MEMBER_FEATURES:
        category = MEMBERS

    if target.startswith("setting:"):
        feature, _, name = target.removeprefix("setting:").partition(".")
        return Card(
            SETTINGS,
            "⚙️",
            f"{part_name(feature)}: a setting changed",
            (
                ("What", setting_name(feature, name)),
                ("Before", setting_value(feature, name, prev_value)),
                ("Now", setting_value(feature, name, new_value)),
            ),
        )
    if mutation_type == "set_ai_place":
        above = above_words(target, guild)
        return Card(
            SETTINGS,
            "🤖",
            "Where the AI answers changed",
            (
                ("Where", f"<#{target.partition(':')[2]}>"),
                ("Before", AI_MODES.get(str(prev_value), above)),
                ("Now", AI_MODES.get(str(new_value), above)),
            ),
        )
    if mutation_type == "set_word_list":
        title, *said = (new_value or "Word list changed").split("\n")
        parts = (line.partition(": ") for line in said)
        return Card(
            SETTINGS, "🚫", title, tuple((what, words) for what, _, words in parts)
        )
    if mutation_type == "set_place_filter_values":
        return Card(
            SETTINGS,
            "🛡️",
            _TITLES[mutation_type],
            _own_value_lines(target, prev_value, new_value, guild),
        )
    if mutation_type.startswith("set_place_"):
        what = mutation_type.removeprefix("set_place_")
        return Card(
            SETTINGS,
            "🛡️" if what == "filters" else "⚙️",
            _TITLES.get(mutation_type, "A place changed"),
            _place_lines(what, target, prev_value, new_value, guild),
        )
    if mutation_type in ("set_cog_routing", "set_visibility") and ":" in target:
        scope, _, rest = target.partition(":")
        splitter = ":" if mutation_type == "set_cog_routing" else "."
        place, _, feature = rest.partition(splitter)
        where = f"<#{place}>" if place.isdigit() else "The whole server"
        if scope == "role":
            where = f"<@&{place}>"
        return Card(
            SETTINGS,
            "⚙️",
            f"{part_name(feature or subsystem)} switched",
            (
                ("Where", where),
                ("Before", _switch_words(prev_value)),
                ("Now", _switch_words(new_value)),
            ),
        )
    if target.startswith("binding:"):
        feature, _, name = target.removeprefix("binding:").partition(".")
        return Card(
            SETTINGS,
            "⚙️",
            f"{part_name(feature)}: {_TITLES.get(mutation_type, 'changed').lower()}",
            (
                ("What", setting_name(feature, name)),
                ("Before", _resource(prev_value, guild)),
                ("Now", _resource((new_value or "").split(":")[-1] or None, guild)),
            ),
        )

    title = _TITLES.get(mutation_type)
    if title is None:
        title = f"{part_name(subsystem)}: {_readable(mutation_type).lower()}"
    about = (
        None if mutation_type.startswith("prohibited_word") else _target_line(target)
    )
    lines = [about] if about else []
    if prev_value is not None:
        lines.append(("Before", _switch_words(prev_value)))
    if new_value is not None or prev_value is not None:
        now = "Nothing" if new_value is None else _switch_words(new_value)
        lines.append(("Now", now))
    if mutation_type.startswith("prohibited_word"):
        lines = [("Word", _clip(new_value or prev_value or ""))]
    return Card(category, category.emoji, title, tuple(lines))


__all__ = [
    "AI_MODES",
    "CATEGORIES",
    "Card",
    "Category",
    "above_words",
    "change_card",
    "moderation_card",
    "filter_name",
    "filter_setting",
    "filter_value",
    "part_name",
    "setting_name",
    "setting_value",
    "word_list_change",
]
