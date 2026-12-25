"""The bot's settings in words a server owner uses.

The bot answers with its own names and builder's notes (``warn_threshold``).
``data/plain_settings.json`` says the same in plain words, and this module joins the
two for the control panel: what to call a setting, how to pick a value, which ones
people change most, and what is switched on but can not work yet.

A setting without plain words still shows, with the bot's own name and hint.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PLAIN_FILE = Path(__file__).resolve().parent / "data" / "plain_settings.json"
PLAIN: dict[str, Any] = json.loads(PLAIN_FILE.read_text(encoding="utf-8"))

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

_LONG_TEXT = ("_message", "_template", "instruction_profile")


def feature_name(key: str) -> str:
    """A feature's plain name without its emoji, or "" when it has no settings."""
    return str(PLAIN.get(key, {}).get("title", "")).partition(" ")[2]


def _kind(item: dict[str, Any]) -> str:
    """Which control fits: switch, choice, channel, role, channels, roles, number…"""
    name = str(item.get("name") or "")
    if item.get("value_type") == "bool":
        return "switch"
    if item.get("allowed_values"):
        return "choice"
    if item.get("input_hint") in ("channel", "role"):
        return str(item["input_hint"])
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
        picks = [
            {"value": v, "label": names.get(str(v), v), "chosen": str(v) == value}
            for v in item["allowed_values"]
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
                "label": ("🔊 " if c.get("kind") == "voice" else "# ") + c["name"],
            }
            for c in current.get("channels") or []
            if voice or c.get("kind") != "voice"
        ]
    elif kind in ("role", "roles"):
        found = [
            {"value": r["id"], "label": r["name"]} for r in current.get("roles") or []
        ]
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
        title = plain.get("title") or key.replace("_", " ").capitalize()
        rows = []
        for item in items:
            name = str(item.get("name") or "")
            label, *rest = plain.get("settings", {}).get(
                name,
                [name.replace("_", " ").capitalize(), item.get("hint") or ""],
            )
            kind = _kind(item)
            rows.append(
                {
                    **item,
                    "id": f"{key}-{name}",
                    "label": label,
                    "help": rest[0] if rest else "",
                    "kind": kind,
                    "picks": _picks(
                        item,
                        kind,
                        rest[1] if len(rest) > 1 else {},
                        current,
                    ),
                    "changed": item.get("provenance") not in (None, "", "default"),
                },
            )
        # In the order the plain words tell it: the main switch, then the rest.
        order = {name: n for n, name in enumerate(plain.get("settings", {}))}
        rows.sort(key=lambda r: order.get(r["name"], len(order)))
        main = next((r for r in rows if r["name"] in ("enabled", "ai_enabled")), None)
        groups.append(
            {
                "key": key,
                "title": title,
                "words": plain.get("words", ""),
                "rows": rows,
                "on": bool(main["value"]) if main else None,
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
    return [
        {"id": row["id"], "label": row["label"], "emoji": group["title"].split(" ")[0]}
        for group, row in found
    ]


def attention(current: dict[str, Any]) -> list[dict[str, str]]:
    """What is switched on but can not work, or can not be read. One line each."""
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
            "Raid protection is on, but staff is not warned: choose a channel.",
        )
    if value.get(("moderation", "public_log_actions")) not in (None, "", "none") and (
        not value.get(("moderation", "public_log_channel"))
    ):
        say(
            "moderation",
            "public_log_channel",
            "Punishments are shown to everyone, but no channel is chosen.",
        )
    if on("counters", "enabled") and not any(
        value.get(("counters", f"{who}_channel")) for who in ("total", "humans", "bots")
    ):
        say(
            "counters",
            "total_channel",
            "Member counts are on, but no channel is chosen.",
        )
    for group in setting_groups(current):
        for row in group["rows"]:
            if not row.get("valid", True):
                out.append(
                    {
                        "id": row["id"],
                        "text": f"{row['label']}: the saved value can not be used, "
                        "so the usual one is used instead.",
                    },
                )
    return out
