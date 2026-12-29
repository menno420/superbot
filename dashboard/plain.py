"""The bot's settings in words a server owner uses.

The bot answers with its own names and builder's notes (``warn_threshold``).
``data/plain_settings.json`` says the same in plain words, and this module joins the
two for the control panel: what to call a setting, how to pick a value, which ones
people change most, and what is switched on but can not work yet.

A setting without plain words still shows, with the bot's own name and hint.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PLAIN_FILE = Path(__file__).resolve().parent / "data" / "plain_settings.json"
PLAIN: dict[str, Any] = json.loads(PLAIN_FILE.read_text(encoding="utf-8"))

#: Every feature's name, emoji, stage and search words, the same as in the bot.
_CARD_FILE = json.loads(
    (PLAIN_FILE.parent / "feature_cards.json").read_text(encoding="utf-8")
)
CARDS: dict[str, Any] = _CARD_FILE["cards"]
SECTIONS: dict[str, Any] = _CARD_FILE["sections"]

#: Tools for the people who build the bot, not a choice for a server.
_BOT_MAINTENANCE = frozenset({"diagnostic", "ux_lab"})

#: What a server owner looks for first; everything else follows by name.
_FIRST = ("welcome", "moderation", "automod", "security", "logging", "xp", "role", "ai")

#: The settings people change most, as (feature, setting).
_POPULAR = (
    ("welcome", "enabled"),
    ("welcome", "channel"),
    ("automod", "spam_enabled"),
    ("automod", "invites_enabled"),
    ("moderation", "warn_threshold"),
    ("logging", "messages_enabled"),
    ("proof_channel", "giveaways_enabled"),
    ("ai", "ai_natural_language_enabled"),
)

#: Features with a page of their own next to their settings: the page, and its button.
_OWN_PAGE = {"role": ("role-menus", "Make a menu where members pick their own roles")}

#: These have a page of their own. Everything about them is chosen there and nowhere
#: else on the website; ``None`` is the whole feature.
_FILTER_PAGE: dict[str, frozenset[str] | None] = {
    "automod": None,
    "image_moderation": None,
    "cleanup": frozenset({"words_enabled", "words_action", "words_text"}),
}
#: What the filters page has too, under the name people look for.
_ALSO = {"automod": "blocked words, bad words"}

_LONG_TEXT = ("_message", "_template", "instruction_profile")


def feature_name(key: str) -> str:
    """What the feature is called, or "" for one without a card."""
    return str(CARDS.get(key, {}).get("name", ""))


def on_trial(key: str) -> bool:
    """Whether the feature works but is not proven yet."""
    return CARDS.get(key, {}).get("stage") == "trial"


def limit(key: str, name: str) -> str:
    """What a value has to be, in one sentence, or "" when anything goes.

    The bot itself decides; ``tests/unit/dashboard/test_plain_limits.py`` compares.
    """
    return str(PLAIN.get(key, {}).get("limits", {}).get(name, ""))


def _kind(item: dict[str, Any], names: dict[str, Any]) -> str:
    """Which control fits: switch, choice, channel, role, channels, roles, number…

    ``names`` are plain words for the values. With those and no fixed choice of the
    bot, several can be ticked.
    """
    name = str(item.get("name") or "")
    if item.get("value_type") == "bool":
        return "switch"
    if item.get("allowed_values"):
        return "choice"
    if item.get("input_hint") in ("channel", "role"):
        return str(item["input_hint"])
    if names:
        return "several"
    if name.endswith(("_channels", "_roles")):
        return name.rsplit("_", 1)[1]
    if item.get("value_type") in ("int", "float"):
        return "number"
    if name.endswith(_LONG_TEXT):
        return "long"
    return "text"


def _picks(
    item: dict[str, Any],
    kind: str,
    names: dict[str, Any],
    current: dict[str, Any],
) -> list[dict[str, Any]]:
    """The options somebody can choose from, with the chosen ones marked."""
    value = str(item.get("value") if item.get("value") is not None else "")
    if kind == "choice":
        # Nobody chose, and then the bot does not use the default of the setting but
        # its own choice: say that, not the name of a value that is not used.
        unset = "" in names and (not value or item.get("provenance") == "default")
        picks = [
            {
                "value": v,
                "label": names.get(str(v), v),
                "chosen": not unset and str(v) == value,
            }
            for v in item["allowed_values"]
        ]
        if unset:
            return [
                {"value": "", "label": names[""], "chosen": True, "unset": True},
                *picks,
            ]
        if value and not any(p["chosen"] for p in picks):
            # A background a server had made: a value, but not one of the list.
            picks.append({"value": value, "label": "This server's own", "chosen": True})
        return picks
    chosen = {part.strip() for part in value.split(",") if part.strip()}
    # A counter renames its channel, and the log notes who joins a voice channel.
    voice = str(item.get("name") or "") in (
        "total_channel",
        "humans_channel",
        "bots_channel",
        "ignored_channels",
    )
    if kind in ("channel", "channels"):
        found = [
            {
                "value": c["id"],
                "label": ("🔊 " if c.get("kind") == "voice" else "# ")
                + c["name"]
                + ("" if c.get("posts", True) else " (SuperBot can not post here)"),
            }
            for c in current.get("channels") or []
            if voice or c.get("kind") != "voice"
        ]
    elif kind in ("role", "roles"):
        found = [
            {"value": r["id"], "label": r["name"]} for r in current.get("roles") or []
        ]
    elif kind == "several":
        found = [{"value": v, "label": label} for v, label in names.items()]
    else:
        return []
    known = {p["value"] for p in found}
    gone = [
        {"value": v, "label": f"No longer there ({v})"} for v in sorted(chosen - known)
    ]
    return [{**p, "chosen": p["value"] in chosen} for p in found + gone]


def setting_groups(current: dict[str, Any]) -> list[dict[str, Any]]:
    """Every setting of a server, grouped by feature, ready to show."""
    groups = []
    for key, items in (current.get("settings") or {}).items():
        plain = PLAIN.get(key, {})
        card = CARDS.get(key, {})
        title = (
            f"{card['emoji']} {card['name']}"
            if card
            else key.replace("_", " ").capitalize()
        )
        rows = []
        for item in items:
            name = str(item.get("name") or "")
            label, *rest = plain.get("settings", {}).get(
                name,
                [name.replace("_", " ").capitalize(), item.get("hint") or ""],
            )
            names = rest[1] if len(rest) > 1 else {}
            kind = _kind(item, names)
            rows.append(
                {
                    **item,
                    "id": f"{key}-{name}",
                    "label": label,
                    "help": rest[0] if rest else "",
                    "kind": kind,
                    "limit": limit(key, name),
                    "picks": _picks(item, kind, names, current),
                    "changed": item.get("provenance") not in (None, "", "default"),
                },
            )
        # In the order the plain words tell it: the main switch, then the rest.
        order = {name: n for n, name in enumerate(plain.get("settings", {}))}
        rows.sort(key=lambda r: order.get(r["name"], len(order)))
        groups.append(
            {
                "key": key,
                "title": title,
                "words": f"{plain.get('words', '')} {card.get('words', '')}".strip(),
                "trial": on_trial(key),
                "rows": rows,
            },
        )
    rank = {key: n for n, key in enumerate(_FIRST)}
    groups.sort(
        key=lambda g: (rank.get(g["key"], len(rank)), g["title"].split(" ")[1:])
    )
    return groups


def popular(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Shortcuts to the settings people change most, if this bot has them."""
    rows = {r["id"]: (g, r) for g in groups for r in g["rows"]}
    found = [rows[f"{key}-{name}"] for key, name in _POPULAR if f"{key}-{name}" in rows]
    out = []
    for group, row in found:
        filters = group["key"] in _FILTER_PAGE
        shortcut = {
            "page": "filters" if filters else "",
            "id": group["key"] if filters else row["id"],
            "label": feature_name(group["key"]) if filters else row["label"],
            "emoji": group["title"].split(" ")[0],
        }
        if shortcut not in out:
            out.append(shortcut)
    return out


def attention(
    current: dict[str, Any],
    *,
    all_of_it: bool = False,
) -> list[dict[str, str]]:
    """What is switched on but can not work, or can not be read. One line each.

    ``all_of_it`` also names a feature nobody has touched yet: next to its own switch
    that is the truth, in a list of things to do it is noise.
    """
    settings = current.get("settings") or {}
    value = {
        (key, item.get("name")): item.get("value")
        for key, items in settings.items()
        for item in items
    }

    # On by default and still without a channel is a feature nobody has touched yet.
    untouched = {
        key
        for key, items in settings.items()
        for item in items
        if item.get("name") == "enabled" and item.get("provenance") == "default"
        if not all_of_it
    }

    def on(key: str, *names: str) -> bool:
        return key not in untouched and all(value.get((key, name)) for name in names)

    out: list[dict[str, str]] = []

    def say(key: str, name: str, text: str) -> None:
        if (key, name) in value:
            out.append({"id": f"{key}-{name}", "text": text})

    if not value.get(("welcome", "channel")) and (
        on("welcome", "enabled", "join_enabled")
        or on("welcome", "enabled", "leave_enabled")
    ):
        say(
            "welcome",
            "channel",
            "Welcome is on, but has no channel. Nobody is greeted there.",
        )
    if on("security", "enabled") and not value.get(("security", "alert_channel")):
        say(
            "security",
            "alert_channel",
            "Raid protection is on, but staff are not warned: choose a channel.",
        )
    if value.get(("moderation", "public_log_actions")) not in (None, "", "none") and (
        not value.get(("moderation", "public_log_channel"))
    ):
        say(
            "moderation",
            "public_log_channel",
            "Punishments are shown to everyone, but no channel is chosen.",
        )
    if on("logging", "enabled") and not (
        value.get(("logging", "mod_channel"))
        or value.get(("logging", "auto_create_channels"))
    ):
        say(
            "logging",
            "mod_channel",
            "The log is on, but has no channel for staff.",
        )
    if (
        on("logging", "enabled")
        and any(
            value.get(("logging", f"{what}_enabled"))
            for what in ("messages", "members", "roles", "moderation", "voice")
        )
        and not any(
            value.get(("logging", name))
            for name in (
                "events_channel",
                "message_channel",
                "member_channel",
                "role_channel",
                "auto_create_channels",
            )
        )
    ):
        say(
            "logging",
            "events_channel",
            "The log should keep what happens in the server, but has no channel for it.",
        )
    if on("counters", "enabled") and not any(
        value.get(("counters", f"{who}_channel")) for who in ("total", "humans", "bots")
    ):
        say(
            "counters",
            "total_channel",
            "Member counts are on, but no channel is chosen.",
        )
    # A permission can be lost after the channel was chosen. A counter only renames
    # its channel, so that one does not have to be written in.
    closed = {
        str(c["id"]): c["name"]
        for c in current.get("channels") or []
        if not c.get("posts", True)
    }
    greets = on("welcome", "enabled", "join_enabled") or on(
        "welcome", "enabled", "leave_enabled"
    )
    shows = value.get(("moderation", "public_log_actions")) not in (None, "", "none")
    for key, name, used, what in (
        ("welcome", "channel", greets, "nobody is greeted"),
        (
            "security",
            "alert_channel",
            on("security", "enabled"),
            "staff are not warned",
        ),
        ("moderation", "public_log_channel", shows, "punishments are not shown"),
    ):
        channel = closed.get(str(value.get((key, name)) or ""))
        if used and channel:
            say(
                key,
                name,
                f"SuperBot can not post in #{channel}, so {what}. "
                "Allow it there in Discord, or choose another channel.",
            )
    for group in setting_groups(current):
        for row in group["rows"]:
            if row.get("unavailable"):
                out.append(
                    {
                        "id": row["id"],
                        "text": f"{row['label']} is unavailable. Reload before editing.",
                    }
                )
            elif not row.get("valid", True):
                out.append(
                    {
                        "id": row["id"],
                        "text": f"{row['label']}: the saved value can not be used, "
                        "so the usual one is used instead.",
                    },
                )
    return out


#: The first setup, one step at a time, as ``!setup`` does it in Discord. ``needs`` is what
#: a step can not do without: one chosen channel or role, or at least one switch.
#: ``suggest`` is ticked beforehand while a step was never saved; ``turn_on`` is switched
#: on last, so a step that stops halfway never leaves something on without its channel.
_SETUP: tuple[dict[str, Any], ...] = (
    {
        "key": "welcome",
        "title": "👋 Greet new members",
        "about": "A friendly message when somebody joins.",
        "fields": ("welcome-channel", "welcome-join_message", "welcome-card_enabled"),
        "needs": ("welcome-channel",),
        "missing": "Choose a channel first, or skip this step.",
        "suggest": (),
        "turn_on": ("welcome-join_enabled", "welcome-enabled"),
    },
    {
        "key": "staff",
        "title": "🔨 Your staff",
        "about": "Who may warn members, give a timeout and remove people.",
        "fields": (
            "moderation-moderator_role",
            "moderation-dm_on_action",
            "moderation-warn_threshold",
            "moderation-warn_escalation_action",
        ),
        "needs": ("moderation-moderator_role",),
        "missing": "Choose a role first, or skip this step.",
        "suggest": ("moderation-dm_on_action",),
        "turn_on": (),
    },
    {
        "key": "spam",
        "title": "🧹 Stop spam",
        "about": "The bot removes these messages by itself and warns the sender.",
        "fields": (
            "automod-spam_enabled",
            "automod-invites_enabled",
            "automod-mentions_enabled",
            "automod-caps_enabled",
        ),
        "needs": (
            "automod-spam_enabled",
            "automod-invites_enabled",
            "automod-mentions_enabled",
            "automod-caps_enabled",
        ),
        "missing": "Tick at least one, or skip this step.",
        "suggest": (
            "automod-spam_enabled",
            "automod-invites_enabled",
            "automod-mentions_enabled",
            "automod-caps_enabled",
        ),
        "turn_on": ("automod-enabled",),
    },
    {
        "key": "log",
        "title": "🗒️ Keep a log for staff",
        "about": "So your staff can look back at what happened. Members should not see it.",
        "fields": (
            "logging-mod_channel",
            "logging-events_channel",
            "logging-members_enabled",
            "logging-roles_enabled",
            "logging-moderation_enabled",
            "logging-messages_enabled",
        ),
        "needs": ("logging-mod_channel",),
        "missing": "Choose a channel for staff first, or skip this step.",
        # The bot never falls back from the one to the other by itself.
        "same_as": {"logging-events_channel": "logging-mod_channel"},
        "suggest": (
            "logging-members_enabled",
            "logging-roles_enabled",
            "logging-moderation_enabled",
        ),
        "turn_on": ("logging-enabled",),
    },
)


def setup_steps(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The first setup with this server's own values; a step it can not do is left out."""
    rows = {r["id"]: {**r, "group": g["key"]} for g in groups for r in g["rows"]}
    steps = []
    for step in _SETUP:
        if any(i not in rows for i in (*step["needs"], *step["turn_on"])):
            continue
        done = any(rows[i]["value"] for i in step["needs"]) and all(
            rows[i]["value"] for i in step["turn_on"]
        )
        steps.append(
            {
                **step,
                "done": done,
                "fields": [
                    {**rows[i], "suggested": not done and i in step["suggest"]}
                    for i in step["fields"]
                    if i in rows
                ],
                "turn_on": [rows[i] for i in step["turn_on"]],
            },
        )
    return steps


def _what_is_missing(text: str) -> str:
    """The line of :func:`attention` without "X is on, but", which the row says itself."""
    short = re.sub(r"^[^.:]*? (?:is|are) on, but ", "", text)
    if short.startswith("has "):
        short = f"it {short}"
    return short[0].upper() + short[1:]


def features(
    catalogue: list[dict[str, Any]],
    current: dict[str, Any],
    groups: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Every feature once, by section: its one switch, what is missing, its settings.

    The bot says which setting is a feature's switch (``switches``). Without one, its
    commands are what goes on and off.
    """
    routing = current.get("routing") or {}
    off = dict(routing.get("off") or {})
    fixed, menus, runs = (
        set(routing.get(k) or ())
        for k in ("always_on", "groups", "runs_without_commands")
    )
    switches = dict(routing.get("switches") or {})
    by_key = {g["key"]: g for g in groups}
    missing: dict[str, dict[str, str]] = {}
    for item in attention(current, all_of_it=True):
        missing.setdefault(
            item["id"].split("-")[0],
            {"id": item["id"], "text": _what_is_missing(item["text"])},
        )
    known = {
        e["key"]: e
        for e in catalogue
        if e.get("visibility_mode", "normal") != "internal"
        and e["key"] not in fixed | _BOT_MAINTENANCE
    }

    def name_of(key: str) -> str:
        entry = known.get(key, {})
        return feature_name(key) or entry.get("display_name") or key.replace("_", " ")

    found = []
    for key in [*known, *(k for k in by_key if k not in known)]:
        group = by_key.get(key, {})
        rows = list(group.get("rows", []))
        own = next((r for r in rows if r["name"] == switches.get(key)), None)
        by = off.get(key)  # the feature whose choice keeps the commands of this one off
        works = by is None or (own is not None and key in runs)
        on = works and (own is None or bool(own["value"]))
        fix = missing.get(key) if on else None
        if on and by is not None:
            fix = {"id": "", "text": "It works, but its commands are off."}
        note = ""
        if by is not None and by != key and not on:
            note = f"Off because {name_of(by)} is off."
        elif key == "cleanup" and by is not None:
            note = "Words on the blocked list are still removed."
        moved = _FILTER_PAGE.get(key, frozenset())
        finds = ""
        words = f"{group.get('words', '')} {CARDS.get(key, {}).get('words', '')}"
        if key in _FILTER_PAGE:
            # Not in this list any more, but still found by searching for it.
            moved_rows = [r for r in rows if moved is None or r["name"] in moved]
            finds = " ".join([*(r["label"] for r in moved_rows), _ALSO.get(key, "")])
            rows = [r for r in rows if moved is not None and r["name"] not in moved]
        found.append(
            {
                "key": key,
                "page": "filters"
                if key in _FILTER_PAGE
                else _OWN_PAGE.get(key, ("", ""))[0],
                "page_label": _OWN_PAGE.get(
                    key, ("", "Choose what is filtered, and where")
                )[1],
                "name": name_of(key),
                "emoji": CARDS.get(key, {}).get("emoji")
                or known.get(key, {}).get("emoji")
                or "",
                "section": CARDS.get(key, {}).get("section") or "server",
                "words": words,
                "finds": finds,
                "trial": on_trial(key),
                "is_menu": key in menus,
                # Nothing to switch here: it always works, or has no commands of its own.
                "switch": own is not None or key in known,
                "switch_id": own["id"] if own else f"feature-{key}",
                "on": on,
                # Only a menu's choice can be overruled for one feature.
                "locked": by is not None and by not in menus | {key},
                "fix": fix,
                "note": note,
                "rows": [r for r in rows if r is not own],
            },
        )
    rank = {key: n for n, key in enumerate(_FIRST)}
    found.sort(
        key=lambda f: (
            not f["is_menu"],
            rank.get(f["key"], len(rank)),
            f["name"].lower(),
        ),
    )
    sections = [
        {**about, "key": key, "features": [f for f in found if f["section"] == key]}
        for key, about in SECTIONS.items()
    ]
    return [s for s in sections if s["features"]]
